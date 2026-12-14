from __future__ import annotations

import asyncio
import json
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.config import settings
from app.services.stt_service import (
    DEFAULT_RMS_SPEECH_THRESHOLD,
    DEFAULT_SAMPLE_RATE,
    LocalWhisperSTTService,
    STTAdmissionBusyError,
    STTAdmissionLock,
    STTUnavailableError,
    compute_pcm16_rms,
    stt_admission,
    stt_service,
)

router = APIRouter(prefix="/api/stt", tags=["stt"])

STT_SAMPLE_RATE = DEFAULT_SAMPLE_RATE
STT_BYTES_PER_SAMPLE = 2
STT_BYTES_PER_SECOND = STT_SAMPLE_RATE * STT_BYTES_PER_SAMPLE  # 32,000 bytes/sec
STT_MAX_FRAME_BYTES = 65536
STT_MAX_UTTERANCE_SECONDS = 14.0
STT_MAX_UTTERANCE_BYTES = int(STT_MAX_UTTERANCE_SECONDS * STT_BYTES_PER_SECOND)
STT_PARTIAL_INTERVAL_BYTES = STT_BYTES_PER_SECOND  # ~1.0s of captured speech
STT_SILENCE_FINALIZE_SECONDS = 1.1
STT_PRE_ROLL_MAX_BYTES = 8000  # ~0.25s pre-speech context
STT_RMS_SPEECH_THRESHOLD = DEFAULT_RMS_SPEECH_THRESHOLD


class STTStatusResponse(BaseModel):
    available: bool
    status: Literal["unloaded", "loading", "ready", "unavailable"]
    model: str
    busy: bool
    message: str


def get_stt_service() -> LocalWhisperSTTService:
    return stt_service


def get_stt_admission_lock() -> STTAdmissionLock:
    return stt_admission


def _is_local_origin(origin: str | None) -> bool:
    if not origin or not origin.strip():
        return True
    try:
        parsed = urlparse(origin.strip())
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and parsed.hostname in {"localhost", "127.0.0.1"}


@router.get("/status", response_model=STTStatusResponse)
def get_stt_status(
    service: LocalWhisperSTTService = Depends(get_stt_service),
) -> STTStatusResponse:
    return STTStatusResponse(**service.get_status())


@router.websocket("/stream")
async def stream_stt_audio(
    websocket: WebSocket,
    service: LocalWhisperSTTService = Depends(get_stt_service),
    admission: STTAdmissionLock = Depends(get_stt_admission_lock),
) -> None:
    if not _is_local_origin(websocket.headers.get("origin")):
        await websocket.close(code=1008)
        return

    if not settings.stt_enabled:
        await websocket.accept()
        await websocket.send_json(
            {
                "type": "error",
                "code": "stt_disabled",
                "message": "Local speech-to-text is disabled in configuration.",
            }
        )
        await websocket.close(code=1000)
        return

    try:
        lease = admission.acquire_lease()
    except STTAdmissionBusyError:
        await websocket.accept()
        await websocket.send_json(
            {
                "type": "error",
                "code": "stt_busy",
                "message": "Voice input is already active in another panel.",
            }
        )
        await websocket.close(code=1000)
        return

    pre_roll = bytearray()
    segment_buffer = bytearray()
    speech_detected = False
    silence_duration_s = 0.0
    speech_bytes_since_partial = 0
    segment_generation = 0
    inflight_partial_task: asyncio.Task[None] | None = None
    send_lock = asyncio.Lock()
    ws_closed = False

    async def send_json_safe(payload: dict[str, object]) -> None:
        async with send_lock:
            if not ws_closed:
                await websocket.send_json(payload)

    async def _run_partial(pcm_snapshot: bytes, gen: int) -> None:
        try:
            text = await asyncio.to_thread(service.transcribe_pcm16, pcm_snapshot, STT_SAMPLE_RATE)
        except Exception:
            return
        if text and gen == segment_generation and not ws_closed:
            try:
                await send_json_safe({"type": "partial", "text": text})
            except Exception:
                pass

    async def _finalize_segment() -> None:
        nonlocal speech_detected
        nonlocal silence_duration_s
        nonlocal speech_bytes_since_partial
        nonlocal segment_generation
        nonlocal inflight_partial_task

        if not segment_buffer or not speech_detected:
            segment_buffer.clear()
            pre_roll.clear()
            speech_detected = False
            silence_duration_s = 0.0
            speech_bytes_since_partial = 0
            return

        pcm_snapshot = bytes(segment_buffer)
        segment_buffer.clear()
        pre_roll.clear()
        speech_detected = False
        silence_duration_s = 0.0
        speech_bytes_since_partial = 0
        segment_generation += 1

        if inflight_partial_task is not None:
            if not inflight_partial_task.done():
                try:
                    await inflight_partial_task
                except Exception:
                    pass
            inflight_partial_task = None

        try:
            final_text = await asyncio.to_thread(
                service.transcribe_pcm16, pcm_snapshot, STT_SAMPLE_RATE
            )
        except STTUnavailableError as exc:
            await send_json_safe(
                {"type": "error", "code": "stt_unavailable", "message": str(exc)}
            )
            return
        except Exception:
            await send_json_safe(
                {
                    "type": "error",
                    "code": "transcription_failed",
                    "message": "Local speech transcription failed.",
                }
            )
            return

        if final_text and not ws_closed:
            await send_json_safe({"type": "final", "text": final_text})

    async def _ingest_audio_chunk(chunk: bytes) -> None:
        nonlocal speech_detected
        nonlocal silence_duration_s
        nonlocal speech_bytes_since_partial
        nonlocal inflight_partial_task

        remaining = chunk
        while remaining:
            usable_len = len(remaining) - (len(remaining) % 2)
            if usable_len <= 0:
                return
            remaining = remaining[:usable_len]

            rms = compute_pcm16_rms(remaining)
            is_speech = rms >= STT_RMS_SPEECH_THRESHOLD

            if not speech_detected:
                if not is_speech:
                    pre_roll.extend(remaining)
                    if len(pre_roll) > STT_PRE_ROLL_MAX_BYTES:
                        del pre_roll[: len(pre_roll) - STT_PRE_ROLL_MAX_BYTES]
                    return
                speech_detected = True
                silence_duration_s = 0.0
                if pre_roll:
                    take_pre = min(len(pre_roll), STT_MAX_UTTERANCE_BYTES)
                    segment_buffer.extend(pre_roll[-take_pre:])
                    pre_roll.clear()

            available_space = STT_MAX_UTTERANCE_BYTES - len(segment_buffer)
            if available_space <= 0:
                await _finalize_segment()
                continue

            slice_len = min(len(remaining), available_space)
            # Align slice_len to 2-byte sample boundary
            slice_len -= slice_len % 2
            if slice_len <= 0:
                await _finalize_segment()
                continue

            part = remaining[:slice_len]
            remaining = remaining[slice_len:]

            segment_buffer.extend(part)
            part_rms = compute_pcm16_rms(part) if remaining else rms
            part_is_speech = part_rms >= STT_RMS_SPEECH_THRESHOLD
            part_duration_s = len(part) / STT_BYTES_PER_SECOND

            if part_is_speech:
                silence_duration_s = 0.0
                speech_bytes_since_partial += len(part)
            else:
                silence_duration_s += part_duration_s

            if len(segment_buffer) >= STT_MAX_UTTERANCE_BYTES:
                await _finalize_segment()
                continue

            if silence_duration_s >= STT_SILENCE_FINALIZE_SECONDS:
                await _finalize_segment()
                continue

            if part_is_speech and speech_bytes_since_partial >= STT_PARTIAL_INTERVAL_BYTES:
                if inflight_partial_task is None or inflight_partial_task.done():
                    speech_bytes_since_partial = 0
                    snapshot = bytes(segment_buffer)
                    gen = segment_generation
                    inflight_partial_task = asyncio.create_task(_run_partial(snapshot, gen))

    try:
        await websocket.accept()
        status_before = service.get_status()
        if status_before["status"] != "ready":
            await send_json_safe(
                {"type": "loading", "message": "Loading local speech model..."}
            )
        try:
            await asyncio.to_thread(service.ensure_loaded)
        except STTUnavailableError as exc:
            await send_json_safe(
                {"type": "error", "code": "stt_unavailable", "message": str(exc)}
            )
            await websocket.close(code=1000)
            return

        await send_json_safe({"type": "ready"})

        while True:
            message = await websocket.receive()
            msg_type = message.get("type")
            if msg_type == "websocket.disconnect":
                break

            raw_bytes = message.get("bytes")
            if raw_bytes is not None:
                if len(raw_bytes) > STT_MAX_FRAME_BYTES:
                    await send_json_safe(
                        {
                            "type": "error",
                            "code": "frame_too_large",
                            "message": "Audio frame exceeded maximum allowed size.",
                        }
                    )
                    await websocket.close(code=1009)
                    break
                if len(raw_bytes) > 0:
                    await _ingest_audio_chunk(raw_bytes)
                continue

            raw_text = message.get("text")
            if raw_text is not None:
                try:
                    control = json.loads(raw_text)
                except json.JSONDecodeError:
                    continue
                if isinstance(control, dict) and control.get("type") == "stop":
                    await _finalize_segment()
                    ws_closed = True
                    await websocket.close(code=1000)
                    break

    except WebSocketDisconnect:
        pass
    finally:
        ws_closed = True
        if inflight_partial_task is not None and not inflight_partial_task.done():
            inflight_partial_task.cancel()
            try:
                await inflight_partial_task
            except (asyncio.CancelledError, Exception):
                pass
        segment_buffer.clear()
        pre_roll.clear()
        lease.release()
