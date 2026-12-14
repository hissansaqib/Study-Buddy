import array
import asyncio
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.request

from starlette.datastructures import Headers
import uvicorn
import websockets

from app.api.stt import (
    get_stt_admission_lock,
    get_stt_service,
    get_stt_status,
    stream_stt_audio,
)
from app.config import settings
from app.main import create_app
from app.services.ai_admission import ai_admission
from app.services.stt_service import (
    LocalWhisperSTTService,
    STTAdmissionLock,
    STTUnavailableError,
    compute_pcm16_rms,
)


@dataclass
class _FakeSegment:
    text: str


class _FakeWhisperModel:
    def __init__(self, transcript: str = "hello study buddy", delay_s: float = 0.0) -> None:
        self.transcript = transcript
        self.delay_s = delay_s
        self._lock = threading.Lock()
        self.active_calls = 0
        self.max_active_calls = 0
        self.call_count = 0
        self.last_kwargs: dict | None = None

    def transcribe(self, audio, language: str = "en", beam_size: int = 1, vad_filter: bool = False):
        self.last_kwargs = {
            "language": language,
            "beam_size": beam_size,
            "vad_filter": vad_filter,
            "samples": len(audio),
        }
        with self._lock:
            self.active_calls += 1
            self.max_active_calls = max(self.max_active_calls, self.active_calls)
            self.call_count += 1
        try:
            if self.delay_s > 0:
                time.sleep(self.delay_s)
            return [_FakeSegment(text=self.transcript)], None
        finally:
            with self._lock:
                self.active_calls -= 1


class _FakeWebSocket:
    """In-memory Starlette-compatible WebSocket for deterministic async protocol tests."""

    def __init__(self, headers: dict[str, str] | None = None) -> None:
        self.headers = Headers(headers or {})
        self.accepted = False
        self.closed_code: int | None = None
        self._incoming: asyncio.Queue[dict] = asyncio.Queue()
        self._outgoing: asyncio.Queue[dict] = asyncio.Queue()

    async def accept(self) -> None:
        self.accepted = True

    async def close(self, code: int = 1000) -> None:
        self.closed_code = code
        await self._outgoing.put({"_closed": code})

    async def send_json(self, data: dict) -> None:
        await self._outgoing.put(data)

    async def receive(self) -> dict:
        return await self._incoming.get()

    async def push_bytes(self, payload: bytes) -> None:
        await self._incoming.put({"type": "websocket.receive", "bytes": payload})

    async def push_json(self, payload: dict) -> None:
        await self._incoming.put({"type": "websocket.receive", "text": json.dumps(payload)})

    async def push_disconnect(self) -> None:
        await self._incoming.put({"type": "websocket.disconnect"})

    async def next_sent(self, timeout: float = 2.0) -> dict:
        return await asyncio.wait_for(self._outgoing.get(), timeout=timeout)


def _make_pcm16_bytes(duration_s: float, amplitude: int, sample_rate: int = 16000) -> bytes:
    n_samples = int(round(duration_s * sample_rate))
    samples = array.array(
        "h",
        ((amplitude if i % 2 == 0 else -amplitude) for i in range(n_samples)),
    )
    return samples.tobytes()


class _CaptureLogHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(self.format(record))


class STTServiceAndApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.models_dir = Path(self.tmp_dir.name) / "whisper"
        self.factory_calls = 0
        self.fake_model = _FakeWhisperModel()
        self.admission = STTAdmissionLock(max_active=1)

        def _factory(_model_size: str, _models_dir: Path):
            self.factory_calls += 1
            return self.fake_model

        self.service = LocalWhisperSTTService(
            model_size="base.en",
            models_dir=self.models_dir,
            model_factory=_factory,
            admission_lock=self.admission,
        )

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_routes_registered_once_in_app(self) -> None:
        app = create_app()
        http_paths = [getattr(r, "path", None) for r in app.routes]
        self.assertEqual(http_paths.count("/api/stt/status"), 1)
        self.assertEqual(http_paths.count("/api/stt/stream"), 1)

    def test_rms_energy_silence_vs_speech(self) -> None:
        silence = _make_pcm16_bytes(0.25, amplitude=0)
        speech = _make_pcm16_bytes(0.25, amplitude=8000)
        self.assertEqual(compute_pcm16_rms(b""), 0.0)
        self.assertEqual(compute_pcm16_rms(silence), 0.0)
        self.assertGreater(compute_pcm16_rms(speech), 0.2)

    def test_status_lazy_load_ready_unavailable_and_disabled(self) -> None:
        # 1. Unloaded on startup (factory not invoked yet)
        res = get_stt_status(service=self.service)
        self.assertTrue(res.available)
        self.assertEqual(res.status, "unloaded")
        self.assertEqual(res.model, "base.en")
        self.assertFalse(res.busy)
        self.assertEqual(self.factory_calls, 0)

        # 2. Transcribe triggers lazy load once
        transcript = self.service.transcribe_pcm16(_make_pcm16_bytes(0.25, 8000))
        self.assertEqual(transcript, "hello study buddy")
        self.assertEqual(self.factory_calls, 1)
        self.assertIsNotNone(self.fake_model.last_kwargs)
        self.assertEqual(self.fake_model.last_kwargs["language"], "en")
        self.assertEqual(self.fake_model.last_kwargs["beam_size"], 1)
        self.assertFalse(self.fake_model.last_kwargs["vad_filter"])

        res_ready = get_stt_status(service=self.service)
        self.assertEqual(res_ready.status, "ready")
        self.assertTrue(res_ready.available)

        # 3. Missing offline model produces clear actionable message
        def _failing_factory(_model_size: str, _models_dir: Path):
            raise OSError("Offline cache miss")

        offline_service = LocalWhisperSTTService(
            model_size="base.en",
            models_dir=self.models_dir,
            model_factory=_failing_factory,
            admission_lock=self.admission,
        )
        with self.assertRaises(STTUnavailableError) as ctx:
            offline_service.ensure_loaded()
        self.assertIn("base.en", str(ctx.exception))
        self.assertIn("not cached yet", str(ctx.exception))
        self.assertIn(str(self.models_dir), str(ctx.exception))
        offline_status = get_stt_status(service=offline_service)
        self.assertFalse(offline_status.available)
        self.assertEqual(offline_status.status, "unavailable")

        # 4. Disabled via settings
        with patch.object(settings, "stt_enabled", False):
            disabled_res = get_stt_status(service=self.service)
            self.assertFalse(disabled_res.available)
            self.assertEqual(disabled_res.status, "unavailable")

    def test_ws_origin_validation(self) -> None:
        async def _run() -> None:
            bad_ws = _FakeWebSocket(headers={"Origin": "https://evil.example"})
            await stream_stt_audio(bad_ws, service=self.service, admission=self.admission)
            self.assertFalse(bad_ws.accepted)
            self.assertEqual(bad_ws.closed_code, 1008)

            good_ws = _FakeWebSocket(headers={"Origin": "http://127.0.0.1:5173"})
            task = asyncio.create_task(
                stream_stt_audio(good_ws, service=self.service, admission=self.admission)
            )
            msg1 = await good_ws.next_sent()
            msg2 = await good_ws.next_sent()
            self.assertEqual(msg1["type"], "loading")
            self.assertEqual(msg2["type"], "ready")
            await good_ws.push_json({"type": "stop"})
            await asyncio.wait_for(task, timeout=2.0)
            self.assertEqual(good_ws.closed_code, 1000)

        asyncio.run(_run())

    def test_ws_admission_busy_release_and_ollama_isolation(self) -> None:
        async def _run() -> None:
            ai_admission.try_acquire()
            try:
                ws1 = _FakeWebSocket(headers={"Origin": "http://localhost:5173"})
                t1 = asyncio.create_task(
                    stream_stt_audio(ws1, service=self.service, admission=self.admission)
                )
                self.assertEqual((await ws1.next_sent())["type"], "loading")
                self.assertEqual((await ws1.next_sent())["type"], "ready")
                self.assertTrue(self.admission.busy)
                self.assertTrue(get_stt_status(service=self.service).busy)

                # Second concurrent session rejected cleanly
                ws2 = _FakeWebSocket(headers={"Origin": "http://localhost:5173"})
                await stream_stt_audio(ws2, service=self.service, admission=self.admission)
                err = await ws2.next_sent()
                self.assertEqual(err["type"], "error")
                self.assertEqual(err["code"], "stt_busy")

                # Disconnect first session and confirm lock released
                await ws1.push_disconnect()
                await asyncio.wait_for(t1, timeout=2.0)
                self.assertFalse(self.admission.busy)

                ws3 = _FakeWebSocket(headers={"Origin": "http://localhost:5173"})
                t3 = asyncio.create_task(
                    stream_stt_audio(ws3, service=self.service, admission=self.admission)
                )
                self.assertEqual((await ws3.next_sent())["type"], "ready")
                await ws3.push_json({"type": "stop"})
                await asyncio.wait_for(t3, timeout=2.0)
                self.assertFalse(self.admission.busy)
            finally:
                ai_admission.release()

        asyncio.run(_run())

    def test_ws_partial_and_final_on_silence_14s_ceiling_and_stop(self) -> None:
        speech_chunk = _make_pcm16_bytes(0.25, amplitude=10000)
        silence_chunk = _make_pcm16_bytes(0.25, amplitude=0)
        one_sec_speech = _make_pcm16_bytes(1.0, amplitude=10000)

        async def _run() -> None:
            ws = _FakeWebSocket(headers={"Origin": "http://127.0.0.1:5173"})
            task = asyncio.create_task(
                stream_stt_audio(ws, service=self.service, admission=self.admission)
            )
            self.assertEqual((await ws.next_sent())["type"], "loading")
            self.assertEqual((await ws.next_sent())["type"], "ready")

            # 1. Partial after ~1.0s of speech, then final after ~1.1s of silence
            for _ in range(4):
                await ws.push_bytes(speech_chunk)
            partial_msg = await ws.next_sent()
            self.assertEqual(partial_msg["type"], "partial")
            self.assertEqual(partial_msg["text"], "hello study buddy")

            for _ in range(5):  # 1.25s silence >= 1.1s
                await ws.push_bytes(silence_chunk)
            final_silence = await ws.next_sent()
            self.assertEqual(final_silence["type"], "final")
            self.assertEqual(final_silence["text"], "hello study buddy")

            # 2. Hard 14s ceiling forces finalization without silence or stop
            for _ in range(14):
                await ws.push_bytes(one_sec_speech)
                await asyncio.sleep(0)
            events: list[dict] = []
            for _ in range(20):
                evt = await ws.next_sent()
                events.append(evt)
                if evt.get("type") == "final":
                    break
            self.assertTrue(any(e.get("type") == "final" for e in events))

            # 3. Stop control frame finalizes active speech
            await ws.push_bytes(speech_chunk)
            await ws.push_bytes(speech_chunk)
            await ws.push_json({"type": "stop"})
            final_stop = await ws.next_sent()
            self.assertEqual(final_stop["type"], "final")
            self.assertEqual(final_stop["text"], "hello study buddy")
            await asyncio.wait_for(task, timeout=2.0)

        asyncio.run(_run())

    def test_ws_single_in_flight_coalescing_no_overlap(self) -> None:
        slow_model = _FakeWhisperModel(transcript="coalesced output", delay_s=0.08)
        slow_service = LocalWhisperSTTService(
            model_size="base.en",
            models_dir=self.models_dir,
            model_factory=lambda _m, _d: slow_model,
            admission_lock=self.admission,
        )
        one_sec_speech = _make_pcm16_bytes(1.0, amplitude=10000)

        async def _run() -> None:
            ws = _FakeWebSocket(headers={"Origin": "http://127.0.0.1:5173"})
            task = asyncio.create_task(
                stream_stt_audio(ws, service=slow_service, admission=self.admission)
            )
            self.assertEqual((await ws.next_sent())["type"], "loading")
            self.assertEqual((await ws.next_sent())["type"], "ready")

            # Push 4s of speech rapidly without waiting for Whisper to finish
            for _ in range(4):
                await ws.push_bytes(one_sec_speech)
                await asyncio.sleep(0.01)
            await ws.push_json({"type": "stop"})
            await asyncio.wait_for(task, timeout=3.0)

            sent: list[dict] = []
            while not ws._outgoing.empty():
                sent.append(await ws.next_sent())

            self.assertEqual(slow_model.max_active_calls, 1)
            self.assertLess(slow_model.call_count, 5)
            self.assertTrue(
                any(e.get("type") == "final" and e.get("text") == "coalesced output" for e in sent)
            )

        asyncio.run(_run())

    def test_ws_oversized_frame_and_offline_unavailable_error(self) -> None:
        async def _run() -> None:
            ws = _FakeWebSocket(headers={"Origin": "http://127.0.0.1:5173"})
            task = asyncio.create_task(
                stream_stt_audio(ws, service=self.service, admission=self.admission)
            )
            self.assertEqual((await ws.next_sent())["type"], "loading")
            self.assertEqual((await ws.next_sent())["type"], "ready")
            await ws.push_bytes(b"\x00" * 70000)
            err = await ws.next_sent()
            self.assertEqual(err["type"], "error")
            self.assertEqual(err["code"], "frame_too_large")
            await asyncio.wait_for(task, timeout=2.0)
            self.assertEqual(ws.closed_code, 1009)

            def _missing(_m: str, _d: Path):
                raise FileNotFoundError("not cached")

            offline_service = LocalWhisperSTTService(
                model_size="base.en",
                models_dir=self.models_dir,
                model_factory=_missing,
                admission_lock=self.admission,
            )
            ws_off = _FakeWebSocket(headers={"Origin": "http://127.0.0.1:5173"})
            await stream_stt_audio(ws_off, service=offline_service, admission=self.admission)
            self.assertEqual((await ws_off.next_sent())["type"], "loading")
            err_off = await ws_off.next_sent()
            self.assertEqual(err_off["type"], "error")
            self.assertEqual(err_off["code"], "stt_unavailable")
            self.assertIn("not cached yet", err_off["message"])

        asyncio.run(_run())

    def test_zero_audio_or_transcript_logging(self) -> None:
        secret_phrase = "SECRET_SPOKEN_PHRASE_XYZ_987"
        self.fake_model.transcript = secret_phrase
        handler = _CaptureLogHandler()
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        try:
            async def _run() -> None:
                ws = _FakeWebSocket(headers={"Origin": "http://127.0.0.1:5173"})
                task = asyncio.create_task(
                    stream_stt_audio(ws, service=self.service, admission=self.admission)
                )
                await ws.next_sent()
                await ws.next_sent()
                await ws.push_bytes(_make_pcm16_bytes(1.0, amplitude=10000))
                await ws.push_json({"type": "stop"})
                await asyncio.wait_for(task, timeout=2.0)

            asyncio.run(_run())
        finally:
            root_logger.removeHandler(handler)

        joined_logs = "\n".join(handler.records)
        self.assertNotIn(secret_phrase, joined_logs)

    def test_uvicorn_real_http_and_websocket_handshake(self) -> None:
        app = create_app()
        app.dependency_overrides[get_stt_service] = lambda: self.service
        app.dependency_overrides[get_stt_admission_lock] = lambda: self.admission

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()

        try:
            for _ in range(40):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stt/status", timeout=1) as resp:
                        self.assertEqual(resp.status, 200)
                        data = json.loads(resp.read().decode("utf-8"))
                        self.assertEqual(data["status"], "unloaded")
                        break
                except Exception:
                    time.sleep(0.05)
            else:
                self.fail("Timed out waiting for uvicorn STT server startup")

            async def _ws_client() -> None:
                async with websockets.connect(
                    f"ws://127.0.0.1:{port}/api/stt/stream",
                    origin="http://127.0.0.1:5173",
                ) as ws:
                    msg1 = json.loads(await ws.recv())
                    msg2 = json.loads(await ws.recv())
                    self.assertEqual(msg1["type"], "loading")
                    self.assertEqual(msg2["type"], "ready")
                    await ws.send(_make_pcm16_bytes(0.5, amplitude=10000))
                    await ws.send(json.dumps({"type": "stop"}))
                    final_msg = json.loads(await ws.recv())
                    self.assertEqual(final_msg["type"], "final")
                    self.assertEqual(final_msg["text"], "hello study buddy")

                # Non-local origin must be rejected over real WebSocket handshake
                with self.assertRaises(Exception):
                    async with websockets.connect(
                        f"ws://127.0.0.1:{port}/api/stt/stream",
                        origin="https://evil.example",
                    ):
                        pass

            asyncio.run(_ws_client())
        finally:
            server.should_exit = True
            thread.join(timeout=5.0)
            app.dependency_overrides.clear()

    def test_live_whisper_smoke_if_cached_or_downloadable(self) -> None:
        live_service = LocalWhisperSTTService(
            model_size=settings.stt_model_size,
            models_dir=settings.resolved_stt_models_dir,
        )
        try:
            live_service.ensure_loaded()
        except STTUnavailableError as exc:
            self.skipTest(f"Live Whisper model '{settings.stt_model_size}' unavailable: {exc}")

        silent_pcm = _make_pcm16_bytes(1.0, amplitude=0)
        result = live_service.transcribe_pcm16(silent_pcm, sample_rate=16000)
        self.assertIsInstance(result, str)


if __name__ == "__main__":
    unittest.main()
