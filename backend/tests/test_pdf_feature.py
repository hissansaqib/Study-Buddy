from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

from alembic import command
from alembic.config import Config
from fastapi import BackgroundTasks, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.api.pdfs import (
    download_pdf_file,
    get_pdf_document,
    list_pdf_documents,
    remove_pdf_document,
    summarize_pdf_document,
    upload_pdf_document,
)
from app.api.temp_chat import temp_chat_reply_stream
from app.api.tutor import (
    get_conversations,
    post_check_prerequisites,
    post_conversation,
    post_conversation_message,
    post_conversation_message_stream,
    remove_conversation,
)
from app.config import settings
from app.db.session import create_sqlite_engine, transaction_scope
from app.models.ai_tutor import (
    ConversationTag,
    GeneratedLecture,
    TopicConversation,
    TopicConversationSummary,
    TopicMessage,
)
from app.models.curriculum import Concept, ProgrammingLanguage
from app.models.learning_event import LearningEvent
from app.models.learning_profile import ConceptMasteryRecord, SubtopicMasteryRecord
from app.models.pdf_document import PdfChunk, PdfDocument
from app.models.student import Student
from app.repositories.student_repo import create_local_student
from app.schemas.temp_chat import TempChatReplyRequest
from app.schemas.tutor import (
    ChatMessageCreateRequest,
    ConversationCreateRequest,
    PrerequisiteCheckRequest,
)
from app.services.ai_admission import ai_admission
from app.services.backup_service import create_backup
from app.services.curriculum_seed import seed_representative_curriculum
from app.services.llm_provider import (
    LLMAvailabilityStatus,
    LLMChatRequest,
    LLMRequest,
    LLMResponse,
)
from app.services.pdf_service import (
    PDF_EXCERPTS_MAX_CHARS,
    PDF_SUMMARY_MAX_CHARS,
    ingest_pdf_stream,
    recover_interrupted_pdf_summaries,
    retrieve_pdf_chunks_for_query,
    run_pdf_summarization,
)
from app.services.restore_service import restore_backup
from app.storage_paths import StoragePaths, resolve_storage_paths
from scripts.reset_learning_data import reset_learning_data


def _escape_pdf_literal(text_str: str) -> bytes:
    safe = text_str.encode("latin-1", errors="replace").decode("latin-1")
    safe = safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return safe.encode("latin-1")


def _build_pdf_bytes(
    page_texts: list[str],
    *,
    password: str | None = None,
) -> bytes:
    """Create a valid PDF in memory with real extractable text per page."""
    writer = PdfWriter()
    font_dict = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font_dict)

    for page_text in page_texts:
        page = writer.add_blank_page(width=612, height=792)
        if page_text:
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
            )
            # Split long strings into PDF text lines so Tj operators stay clean
            lines = [page_text[i : i + 90] for i in range(0, len(page_text), 90)]
            ops = [b"BT /F1 11 Tf 40 740 Td 14 TL"]
            for idx, ln in enumerate(lines):
                lit = _escape_pdf_literal(ln)
                if idx == 0:
                    ops.append(b"(" + lit + b") Tj")
                else:
                    ops.append(b"T* (" + lit + b") Tj")
            ops.append(b"ET")
            stream = DecodedStreamObject()
            stream.set_data(b"\n".join(ops))
            page[NameObject("/Contents")] = writer._add_object(stream)

    if password is not None:
        writer.encrypt(password)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _collect_sse_events(streaming_response) -> list[dict]:
    async def _drain() -> list[str]:
        parts: list[str] = []
        async for item in streaming_response.body_iterator:
            parts.append(item.decode("utf-8") if isinstance(item, (bytes, bytearray)) else str(item))
        return parts

    raw_chunks = asyncio.run(_drain())
    events: list[dict] = []
    for raw in "".join(raw_chunks).split("\n\n"):
        line = raw.strip()
        if line.startswith("data: "):
            events.append(json.loads(line[len("data: ") :]))
    return events


class _FakePdfLLMProvider:
    provider_name = "ollama"
    default_model = "qwen2.5-coder:3b"

    def __init__(self, *, reply_chunks: list[str] | None = None, on_chat=None) -> None:
        self.reply_chunks = reply_chunks or ["Grounded ", "answer [Page 1]."]
        self.chat_requests: list[LLMChatRequest] = []
        self.generate_requests: list[LLMRequest] = []
        self.on_chat = on_chat

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus("ready", True, True, "ready")

    def is_available(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.generate_requests.append(request)
        return LLMResponse(
            json.dumps(
                {
                    "task_family": "conversation_response",
                    "validation_status": "valid",
                    "provenance": {
                        "task_family": "conversation_response",
                        "template_id": "pdf_tutor_chat_reply",
                        "template_version": 1,
                        "model": self.default_model,
                        "provider": self.provider_name,
                        "generated_at": "2026-12-14T00:00:00Z",
                    },
                    "summary_text": "Non-streaming grounded reply [Page 1].",
                    "structured_items": ["Cited Page 1"],
                }
            ),
            self.default_model,
            self.provider_name,
            "stop",
        )

    def chat(self, request: LLMChatRequest) -> LLMResponse:
        self.chat_requests.append(request)
        if self.on_chat is not None:
            self.on_chat(request)
        return LLMResponse(
            "## Overview\nPointers and memory layout.\n\n## Key Concepts\n- Addresses\n\n## Important Definitions / Syntax / Formulas\n- `int* p = &x;`",
            self.default_model,
            self.provider_name,
            "stop",
        )

    def chat_stream(self, request: LLMChatRequest):
        self.chat_requests.append(request)
        for ch in self.reply_chunks:
            yield ch


class PdfFeatureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp_dir.name)
        self.paths: StoragePaths = resolve_storage_paths({"LOCALAPPDATA": str(self.root)})
        self.paths.db_path.parent.mkdir(parents=True, exist_ok=True)

        backend_dir = Path(__file__).resolve().parents[1]
        self.alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        self.alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        self.alembic_cfg.set_main_option("sqlalchemy.url", self.paths.database_url)
        command.upgrade(self.alembic_cfg, "head")

        self.engine = create_sqlite_engine(self.paths.database_url)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with self.Session() as db:
            self.student_id = create_local_student(db, "PDF Learner").id
            seed_representative_curriculum(db)

        self._storage_patch = patch(
            "app.config.Settings.storage_paths",
            new_callable=lambda: property(lambda _s: self.paths),
        )
        self._storage_patch.start()

    def tearDown(self) -> None:
        self._storage_patch.stop()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_valid_upload_overlapping_chunks_fts5_retrieval_and_file_serving(self) -> None:
        page1 = "Page one introduces Python variables and memory binding. " * 26  # ~1400 chars
        page2 = "Page two explains C++ std::vector<int> pointers and dereferencing carefully. " * 18  # ~1380 chars
        page3 = "Page three covers Java Garbage Collection and JVM heap generations. " * 14
        pdf_bytes = _build_pdf_bytes([page1, page2, page3])
        expected_sha = hashlib.sha256(pdf_bytes).hexdigest()

        with self.Session() as db:
            upload = UploadFile(filename="C:\\fake\\notes;\"cpp\".pdf", file=io.BytesIO(pdf_bytes))
            bg = BackgroundTasks()
            res = asyncio.run(upload_pdf_document(background_tasks=bg, file=upload, title="Pointers & Memory Notes", db=db))

            self.assertEqual(res.title, "Pointers & Memory Notes")
            self.assertEqual(res.original_filename, 'notes;"cpp".pdf')
            self.assertEqual(res.file_size_bytes, len(pdf_bytes))
            self.assertEqual(res.sha256_hex, expected_sha)
            self.assertEqual(res.page_count, 3)
            self.assertGreater(res.extracted_text_chars, 2500)
            self.assertEqual(res.summary_status, "pending")
            self.assertIsNotNone(res.conversation_id)
            self.assertEqual(len(bg.tasks), 1)

            # Verify managed file stored safely on disk under pdfs_dir and no raw host path in JSON
            managed_file = self.paths.pdfs_dir / f"{res.id}.pdf"
            self.assertTrue(managed_file.is_file())
            self.assertEqual(managed_file.read_bytes(), pdf_bytes)
            raw_json = res.model_dump_json()
            self.assertNotIn(str(self.paths.pdfs_dir), raw_json)
            self.assertNotIn(f"{res.id}.pdf", raw_json)

            # Verify overlapping chunks and accurate page_start / page_end
            chunks = list(
                db.execute(
                    select(PdfChunk)
                    .where(PdfChunk.pdf_document_id == res.id)
                    .order_by(PdfChunk.chunk_index.asc())
                ).scalars()
            )
            self.assertGreaterEqual(len(chunks), 3)
            self.assertEqual(chunks[0].page_start, 1)
            self.assertTrue(all(1 <= c.page_start <= c.page_end <= 3 for c in chunks))
            # Check consecutive chunk overlap (~180 chars)
            tail_first = chunks[0].content[-100:]
            self.assertIn(tail_first[:40], chunks[1].content)

            # Verify FTS5 retrieval with punctuation/special characters + page N boost + broad fallback
            special_hits = retrieve_pdf_chunks_for_query(
                db,
                pdf_document_id=res.id,
                query_text='Explain std::vector<int> & "dereferencing" (C++), please!',
            )
            self.assertTrue(any("dereferencing" in c.content for c in special_hits))

            page3_hits = retrieve_pdf_chunks_for_query(
                db,
                pdf_document_id=res.id,
                query_text="Explain page 3",
            )
            self.assertTrue(page3_hits)
            self.assertTrue(any(c.page_start <= 3 <= c.page_end for c in page3_hits[:2]))

            broad_hits = retrieve_pdf_chunks_for_query(
                db,
                pdf_document_id=res.id,
                query_text="explain this document step by step",
            )
            self.assertTrue(broad_hits)
            self.assertEqual(broad_hits[0].chunk_index, 0)

            # Verify linked TopicConversation exposed with pdf_document_id
            convs = get_conversations(db=db)
            self.assertEqual(len(convs), 1)
            self.assertEqual(convs[0].id, res.conversation_id)
            self.assertEqual(convs[0].pdf_document_id, res.id)

            # Verify listing, detail, and FileResponse serving
            listed = list_pdf_documents(q="Pointers", db=db)
            self.assertEqual(len(listed.items), 1)
            self.assertEqual(listed.quota.used_bytes, len(pdf_bytes))
            detail = get_pdf_document(res.id, db=db)
            self.assertEqual(detail.id, res.id)

            file_resp = download_pdf_file(res.id, db=db)
            self.assertIsInstance(file_resp, FileResponse)
            self.assertEqual(file_resp.media_type, "application/pdf")
            self.assertEqual(file_resp.headers.get("Cache-Control"), "private, no-store")
            self.assertIn("inline; filename=", file_resp.headers.get("Content-Disposition", ""))
            self.assertNotIn('"', file_resp.headers["Content-Disposition"].split('filename="')[1][:-1])

    def test_02_upload_validation_quotas_and_zero_orphan_files(self) -> None:
        valid_pdf = _build_pdf_bytes(["Short valid page text for quota test."])
        empty_text_pdf = _build_pdf_bytes([""])
        encrypted_pdf = _build_pdf_bytes(["Secret page"], password="pw123")
        three_page_pdf = _build_pdf_bytes(["P1 text", "P2 text", "P3 text"])

        with self.Session() as db:
            # 1. Oversized per-file (> pdf_max_bytes) -> 413
            with patch.object(settings, "pdf_max_bytes", len(valid_pdf) - 10):
                with self.assertRaises(HTTPException) as ctx:
                    asyncio.run(
                        upload_pdf_document(
                            background_tasks=BackgroundTasks(),
                            file=UploadFile(filename="big.pdf", file=io.BytesIO(valid_pdf)),
                            db=db,
                        )
                    )
                self.assertEqual(ctx.exception.status_code, 413)

            # 2. Exceeded total quota -> 413
            with patch.object(settings, "pdf_total_quota_bytes", len(valid_pdf) + 50):
                first = asyncio.run(
                    upload_pdf_document(
                        background_tasks=BackgroundTasks(),
                        file=UploadFile(filename="first.pdf", file=io.BytesIO(valid_pdf)),
                        db=db,
                    )
                )
                with self.assertRaises(HTTPException) as q_ctx:
                    asyncio.run(
                        upload_pdf_document(
                            background_tasks=BackgroundTasks(),
                            file=UploadFile(filename="second.pdf", file=io.BytesIO(valid_pdf)),
                            db=db,
                        )
                    )
                self.assertEqual(q_ctx.exception.status_code, 413)
                # Clean up first for orphan check below
                remove_pdf_document(first.id, db=db)

            # 3. Invalid magic bytes -> 422
            with self.assertRaises(HTTPException) as m_ctx:
                asyncio.run(
                    upload_pdf_document(
                        background_tasks=BackgroundTasks(),
                        file=UploadFile(filename="fake.pdf", file=io.BytesIO(b"NOT_A_PDF_BYTES")),
                        db=db,
                    )
                )
            self.assertEqual(m_ctx.exception.status_code, 422)

            # 4. Corrupt PDF -> 422
            with self.assertRaises(HTTPException) as c_ctx:
                asyncio.run(
                    upload_pdf_document(
                        background_tasks=BackgroundTasks(),
                        file=UploadFile(filename="corrupt.pdf", file=io.BytesIO(b"%PDF-1.7\n%%corrupt-body")),
                        db=db,
                    )
                )
            self.assertEqual(c_ctx.exception.status_code, 422)

            # 5. Encrypted PDF -> 422
            with self.assertRaises(HTTPException) as e_ctx:
                asyncio.run(
                    upload_pdf_document(
                        background_tasks=BackgroundTasks(),
                        file=UploadFile(filename="enc.pdf", file=io.BytesIO(encrypted_pdf)),
                        db=db,
                    )
                )
            self.assertEqual(e_ctx.exception.status_code, 422)

            # 6. Empty extractable text PDF -> 422
            with self.assertRaises(HTTPException) as t_ctx:
                asyncio.run(
                    upload_pdf_document(
                        background_tasks=BackgroundTasks(),
                        file=UploadFile(filename="scan.pdf", file=io.BytesIO(empty_text_pdf)),
                        db=db,
                    )
                )
            self.assertEqual(t_ctx.exception.status_code, 422)

            # 7. Exceeded page limit -> 422
            with patch.object(settings, "pdf_max_pages", 2):
                with self.assertRaises(HTTPException) as p_ctx:
                    asyncio.run(
                        upload_pdf_document(
                            background_tasks=BackgroundTasks(),
                            file=UploadFile(filename="many.pdf", file=io.BytesIO(three_page_pdf)),
                            db=db,
                        )
                    )
                self.assertEqual(p_ctx.exception.status_code, 422)

            # 8. Simulated DB commit failure rolls back and deletes managed file on disk
            with patch("app.services.pdf_service.transaction_scope", side_effect=RuntimeError("db boom")):
                with self.assertRaises(RuntimeError):
                    ingest_pdf_stream(
                        db,
                        student_id=self.student_id,
                        file_stream=io.BytesIO(valid_pdf),
                        original_filename="rollback.pdf",
                        paths=self.paths,
                    )

        # Verify zero orphan or temp files remain in pdfs_dir
        leftover = list(self.paths.pdfs_dir.iterdir()) if self.paths.pdfs_dir.exists() else []
        self.assertEqual(leftover, [])

    def test_03_startup_lifespan_recovery_transitions_stuck_summaries_and_never_creates_missing_db(self) -> None:
        # 1. Missing DB is never auto-created
        missing_db = self.root / "nonexistent" / "missing.db"
        self.assertEqual(recover_interrupted_pdf_summaries(missing_db), 0)
        self.assertFalse(missing_db.exists())

        # 2. DB with pending/processing/ready/failed rows transitions only pending/processing -> interrupted
        pdf_bytes = _build_pdf_bytes(["Sample page content for recovery test."])
        with self.Session() as db:
            p_pending, _ = ingest_pdf_stream(
                db, student_id=self.student_id, file_stream=io.BytesIO(pdf_bytes), original_filename="pending.pdf", paths=self.paths
            )
            p_proc, _ = ingest_pdf_stream(
                db, student_id=self.student_id, file_stream=io.BytesIO(pdf_bytes), original_filename="proc.pdf", paths=self.paths
            )
            p_ready, _ = ingest_pdf_stream(
                db, student_id=self.student_id, file_stream=io.BytesIO(pdf_bytes), original_filename="ready.pdf", paths=self.paths
            )
            p_pending_id = p_pending.id
            p_proc_id = p_proc.id
            p_ready_id = p_ready.id
            with transaction_scope(db):
                p_proc.summary_status = "processing"
                p_ready.summary_status = "ready"
                p_ready.ai_summary = "## Overview\nDone."

        changed = recover_interrupted_pdf_summaries(self.paths.db_path)
        self.assertEqual(changed, 2)

        with self.Session() as db:
            r_pending = db.get(PdfDocument, p_pending_id)
            r_proc = db.get(PdfDocument, p_proc_id)
            r_ready = db.get(PdfDocument, p_ready_id)
            self.assertEqual(r_pending.summary_status, "interrupted")
            self.assertIn("restart", r_pending.summary_error)
            self.assertEqual(r_proc.summary_status, "interrupted")
            self.assertEqual(r_ready.summary_status, "ready")
            self.assertEqual(r_ready.ai_summary, "## Overview\nDone.")

    def test_04_cooperative_summarization_zero_db_lock_and_busy_admission(self) -> None:
        # Build a multi-part PDF (> 10,000 chars) to exercise per-segment AdmissionLease + synthesis
        big_pages = [
            f"Page {i} discusses algorithms, recursion, invariants, and complexity bounds. " * 45
            for i in range(1, 6)
        ]
        pdf_bytes = _build_pdf_bytes(big_pages)

        with self.Session() as db:
            pdf_doc, _ = ingest_pdf_stream(
                db,
                student_id=self.student_id,
                file_stream=io.BytesIO(pdf_bytes),
                original_filename="algorithms.pdf",
                paths=self.paths,
            )
            pdf_id = pdf_doc.id

        # During provider.chat(), verify SQLite is NOT locked in a write transaction and admission slot is active
        def _verify_no_db_lock(_req: LLMChatRequest) -> None:
            self.assertEqual(ai_admission.active_count, 1)
            conn = sqlite3.connect(str(self.paths.db_path), timeout=0.2)
            try:
                conn.execute("BEGIN IMMEDIATE;")
                conn.rollback()
            finally:
                conn.close()

        provider = _FakePdfLLMProvider(on_chat=_verify_no_db_lock)
        status_out = run_pdf_summarization(
            pdf_id,
            session_factory=self.Session,
            provider=provider,  # type: ignore[arg-type]
            retry_delay_seconds=0.0,
        )
        self.assertEqual(status_out, "ready")
        self.assertGreaterEqual(len(provider.chat_requests), 2)  # segment(s) + synthesis
        self.assertEqual(ai_admission.active_count, 0)

        with self.Session() as db:
            loaded = db.get(PdfDocument, pdf_id)
            self.assertEqual(loaded.summary_status, "ready")
            self.assertIsNotNone(loaded.ai_summary)
            self.assertLessEqual(len(loaded.ai_summary), PDF_SUMMARY_MAX_CHARS)

            # While processing -> summarize endpoint returns 409
            with transaction_scope(db):
                loaded.summary_status = "processing"
            with self.assertRaises(HTTPException) as conflict_ctx:
                summarize_pdf_document(pdf_id, background_tasks=BackgroundTasks(), db=db)
            self.assertEqual(conflict_ctx.exception.status_code, 409)

        # Busy admission yields and marks interrupted
        with ai_admission.admit():
            busy_status = run_pdf_summarization(
                pdf_id,
                session_factory=self.Session,
                provider=provider,  # type: ignore[arg-type]
                retry_delay_seconds=0.0,
            )
        self.assertEqual(busy_status, "interrupted")
        with self.Session() as db:
            loaded = db.get(PdfDocument, pdf_id)
            self.assertEqual(loaded.summary_status, "interrupted")
            self.assertIn("Retry Summary", loaded.summary_error)

    def test_05_streaming_pdf_chat_pending_and_ready_budgets_and_temp_chat_isolation(self) -> None:
        pdf_bytes = _build_pdf_bytes(
            [
                "Page 1 covers Python lists and slicing syntax.",
                "Page 2 covers binary search invariants and O(log n) bounds.",
            ]
        )
        provider = _FakePdfLLMProvider(reply_chunks=["Step 1 ", "explanation [Page 2]."])

        with self.Session() as db:
            pdf_doc, conv = ingest_pdf_stream(
                db,
                student_id=self.student_id,
                file_stream=io.BytesIO(pdf_bytes),
                original_filename="search_notes.pdf",
                paths=self.paths,
            )
            # 1. Chat works immediately while summary_status == "pending"
            resp_pending = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="Explain binary search from page 2"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            events_pending = _collect_sse_events(resp_pending)
            self.assertEqual([e["type"] for e in events_pending], ["token", "token", "done"])
            sys_prompt_pending = provider.chat_requests[0].messages[0].content
            self.assertIn("binary search invariants", sys_prompt_pending)
            self.assertIn("[Pages 1-2]", sys_prompt_pending)

            # 2. Mark summary ready with oversized text (>1,800) and seed 15 prior messages -> verify 1,800 cap & 12-turn cap
            with transaction_scope(db):
                pdf_doc.summary_status = "ready"
                pdf_doc.ai_summary = "## Overview\n" + ("Summary detail. " * 200)
                base_ts = datetime(2026, 12, 1, tzinfo=timezone.utc)
                for idx in range(15):
                    db.add(
                        TopicMessage(
                            conversation_id=conv.id,
                            role="user" if idx % 2 == 0 else "assistant",
                            content=f"pdf-turn-{idx}",
                            created_at=base_ts + timedelta(seconds=idx),
                        )
                    )

            resp_ready = post_conversation_message_stream(
                conv.id,
                ChatMessageCreateRequest(content="Explain binary search step by step"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            events_ready = _collect_sse_events(resp_ready)
            self.assertEqual(events_ready[-1]["type"], "done")

            last_req = provider.chat_requests[-1]
            # 1 system prompt + last 12 turns = 13 messages (pdf-turn-6..14 + 2 pending-phase msgs + new user msg)
            self.assertEqual(len(last_req.messages), 13)
            self.assertEqual(last_req.messages[1].content, "pdf-turn-6")
            self.assertEqual(last_req.messages[-1].content, "Explain binary search step by step")

            sys_prompt_ready = last_req.messages[0].content
            summary_part = sys_prompt_ready.split("Document Summary:\n")[1].split("\n\nRetrieved PDF Excerpts:")[0]
            excerpts_part = sys_prompt_ready.split("Retrieved PDF Excerpts:\n")[1].split("\n\nGuidelines:")[0]
            self.assertLessEqual(len(summary_part), PDF_SUMMARY_MAX_CHARS)
            self.assertLessEqual(len(excerpts_part), PDF_EXCERPTS_MAX_CHARS)
            self.assertEqual(db.execute(select(func.count()).select_from(ConceptMasteryRecord)).scalar_one(), 0)

            # 3. Non-streaming fallback also works and respects PDF grounding
            non_stream = post_conversation_message(
                conv.id,
                ChatMessageCreateRequest(content="Quick recap"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            self.assertIn("[Page 1]", non_stream.assistant_message.content)

            # 4. Temporary Chat isolation: temp chat system prompt does not contain PDF excerpts
            temp_resp = temp_chat_reply_stream(
                TempChatReplyRequest(message="What is a variable?", history=[], language_slug="python"),
                db=db,
                provider=provider,  # type: ignore[arg-type]
            )
            _collect_sse_events(temp_resp)
            temp_sys = provider.chat_requests[-1].messages[0].content
            self.assertNotIn("binary search invariants", temp_sys)
            self.assertNotIn("search_notes", temp_sys)

    def test_06_delete_guard_transactional_deletion_backup_restore_reset_and_downgrade(self) -> None:
        pdf_bytes = _build_pdf_bytes(["Page 1 test deletion, backup, restore, and reset."])

        with self.Session() as db:
            pdf_doc, conv = ingest_pdf_stream(
                db,
                student_id=self.student_id,
                file_stream=io.BytesIO(pdf_bytes),
                original_filename="lifecycle.pdf",
                paths=self.paths,
            )
            pdf_id = pdf_doc.id
            with transaction_scope(db):
                db.add(TopicMessage(conversation_id=conv.id, role="user", content="hello pdf"))
                db.add(TopicConversationSummary(conversation_id=conv.id, summary_text="sum", provenance_json="{}"))
                db.add(
                    GeneratedLecture(
                        student_id=self.student_id,
                        conversation_id=conv.id,
                        custom_topic_title="Lifecycle Lecture",
                        difficulty_level="beginner",
                        content_json="{}",
                        provenance_json="{}",
                    )
                )

            # 1. Direct DELETE /api/tutor/conversations/{id} returns 409 for PDF-linked conversations
            with self.assertRaises(HTTPException) as conv_del_ctx:
                remove_conversation(conv.id, db=db)
            self.assertEqual(conv_del_ctx.exception.status_code, 409)
            self.assertEqual(conv_del_ctx.exception.detail["code"], "PDF_CONVERSATION_MANAGED_BY_PDF")

        # 2. Backup + Restore preserves managed PDFs with SHA-256 verification
        backup_res = create_backup(self.paths, destination_dir=self.root / "backups")
        backup_zip = self.root / "backups" / backup_res.filename
        self.assertGreaterEqual(backup_res.asset_count, 1)
        with zipfile.ZipFile(backup_zip, "r") as zf:
            self.assertIn(f"assets/pdfs/{pdf_id}.pdf", zf.namelist())

        restored_dir = self.root / "restored_env"
        restored = restore_backup(backup_zip, restored_dir, self.paths)
        restored_pdf = restored.restored_dir / "assets" / "pdfs" / f"{pdf_id}.pdf"
        self.assertTrue(restored_pdf.is_file())
        self.assertEqual(restored_pdf.read_bytes(), pdf_bytes)

        # 3. Fail-closed downgrade guard on 0013 when PDF rows exist
        self.engine.dispose()
        with self.assertRaises(RuntimeError):
            command.downgrade(self.alembic_cfg, "0012_java_language_support")
        command.upgrade(self.alembic_cfg, "head")
        self.engine = create_sqlite_engine(self.paths.database_url)

        # 4. Explicit transactional deletion removes linked conv/messages/summaries/chunks/FTS/disk file & unlinks lecture
        with self.Session() as db:
            del_res = remove_pdf_document(pdf_id, db=db)
            self.assertEqual(del_res, {"deleted": True})
            self.assertFalse((self.paths.pdfs_dir / f"{pdf_id}.pdf").exists())
            self.assertEqual(db.execute(select(func.count()).select_from(PdfDocument)).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(PdfChunk)).scalar_one(), 0)
            self.assertEqual(db.execute(text("SELECT COUNT(*) FROM pdf_chunks_fts")).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(TopicConversation)).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(TopicMessage)).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(TopicConversationSummary)).scalar_one(), 0)
            lec = db.execute(select(GeneratedLecture)).scalar_one()
            self.assertIsNone(lec.conversation_id)

            # 5. Re-upload another PDF and verify reset_learning_data clears DB rows + disk file after backup
            pdf2, _ = ingest_pdf_stream(
                db,
                student_id=self.student_id,
                file_stream=io.BytesIO(pdf_bytes),
                original_filename="reset_target.pdf",
                paths=self.paths,
            )
            pdf2_id = pdf2.id
            pdf2_path = self.paths.pdfs_dir / f"{pdf2_id}.pdf"
            self.assertTrue(pdf2_path.is_file())

        self.engine.dispose()
        reset_res = reset_learning_data(self.paths)
        self.assertTrue(reset_res.backup_path.is_file())
        self.assertEqual(reset_res.deleted_pdf_files, 1)
        self.assertFalse(pdf2_path.exists())

        with zipfile.ZipFile(reset_res.backup_path, "r") as zf:
            self.assertIn(f"assets/pdfs/{pdf2_id}.pdf", zf.namelist())

        # Clean downgrade succeeds once PDF rows are cleared
        command.downgrade(self.alembic_cfg, "0012_java_language_support")
        command.upgrade(self.alembic_cfg, "head")
        self.engine = create_sqlite_engine(self.paths.database_url)

    def test_07_pdf_upload_auto_tagging_zero_mastery_inflation_and_tag_search(self) -> None:
        cpp_loops_pdf = _build_pdf_bytes(
            [
                "C++ Loops and Iteration Guide. A C++ for loop initializes a counter, checks a condition, "
                "and increments each pass. While loops and do-while loops repeat until a condition becomes false."
            ]
        )
        sql_pdf = _build_pdf_bytes(
            [
                "Relational Databases and SQL Lab. Write SELECT queries using INNER JOIN, GROUP BY, "
                "HAVING, and table normalization across a PostgreSQL schema."
            ]
        )

        with self.Session() as db:
            res_cpp = asyncio.run(
                upload_pdf_document(
                    background_tasks=BackgroundTasks(),
                    file=UploadFile(filename="cpp_loops.pdf", file=io.BytesIO(cpp_loops_pdf)),
                    title="C++ Loops Guide",
                    db=db,
                )
            )
            self.assertEqual(res_cpp.language_slug, "cpp")
            self.assertIsNone(res_cpp.general_category)
            self.assertGreaterEqual(len(res_cpp.tags), 1)
            self.assertEqual(res_cpp.title, "C++ Loops Guide")

            # CRITICAL ANTI-INFLATION RULE: upload emits ZERO learning events or mastery records
            self.assertEqual(db.execute(select(func.count()).select_from(LearningEvent)).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(SubtopicMasteryRecord)).scalar_one(), 0)

            listed = list_pdf_documents(db=db)
            self.assertEqual(len(listed.items), 1)
            self.assertEqual(listed.items[0].language_slug, "cpp")
            self.assertEqual([t.id for t in listed.items[0].tags], [t.id for t in res_cpp.tags])

            detail = get_pdf_document(res_cpp.id, db=db)
            self.assertEqual(detail.language_slug, "cpp")
            self.assertEqual(len(detail.tags), len(res_cpp.tags))

            # Searching by linked tag title matches the PDF
            tag_title = res_cpp.tags[0].subtopic_title or res_cpp.tags[0].topic_title
            assert tag_title is not None
            by_tag = list_pdf_documents(q=tag_title, db=db)
            self.assertEqual([item.id for item in by_tag.items], [res_cpp.id])

            # Off-curriculum SQL PDF classifies under general_category with 0% mastery
            res_sql = asyncio.run(
                upload_pdf_document(
                    background_tasks=BackgroundTasks(),
                    file=UploadFile(filename="sql_lab.pdf", file=io.BytesIO(sql_pdf)),
                    title="Database Joins Lab",
                    db=db,
                )
            )
            self.assertEqual(res_sql.general_category, "Databases & SQL")
            self.assertEqual(res_sql.tags, [])
            self.assertEqual(db.execute(select(func.count()).select_from(LearningEvent)).scalar_one(), 0)
            self.assertEqual(db.execute(select(func.count()).select_from(SubtopicMasteryRecord)).scalar_one(), 0)

    def test_08_pdf_split_chat_multi_tagging_prereq_exclusion_chat_type_filter_and_delete(self) -> None:
        cpp_pdf_bytes = _build_pdf_bytes(
            [
                "C++ Iteration Notes. Covers for loop syntax and loop invariants in C++."
            ]
        )
        sql_pdf_bytes = _build_pdf_bytes(
            [
                "SQL Queries Lab. Covers SELECT, INNER JOIN, GROUP BY, and database schema design."
            ]
        )
        long_reply = (
            "In C++, a do-while loop checks its condition after executing the loop body at least once, "
            "whereas a range-based for loop iterates cleanly over containers like std::vector [Page 1]."
        )
        self.assertGreaterEqual(len(long_reply), 120)
        provider = _FakePdfLLMProvider(reply_chunks=[long_reply])

        with self.Session() as db:
            pdf_cpp = asyncio.run(
                upload_pdf_document(
                    background_tasks=BackgroundTasks(),
                    file=UploadFile(filename="cpp_iter.pdf", file=io.BytesIO(cpp_pdf_bytes)),
                    title="C++ Iteration Notes",
                    db=db,
                )
            )
            pdf_sql = asyncio.run(
                upload_pdf_document(
                    background_tasks=BackgroundTasks(),
                    file=UploadFile(filename="sql_queries.pdf", file=io.BytesIO(sql_pdf_bytes)),
                    title="SQL Queries Lab",
                    db=db,
                )
            )
            tutor_conv = post_conversation(
                ConversationCreateRequest(prompt="teach me loops in C++"),
                db=db,
            )

            assert pdf_cpp.conversation_id is not None
            assert pdf_sql.conversation_id is not None

            # Prerequisite popup is strictly excluded on PDF-linked conversations
            prereq = post_check_prerequisites(
                PrerequisiteCheckRequest(
                    message="teach data structures in cpp",
                    language_slug="cpp",
                    conversation_id=pdf_cpp.conversation_id,
                ),
                db=db,
            )
            self.assertFalse(prereq.should_prompt)

            # Substantive PDF chat turn appends newly discussed subtopic without renaming PDF chat
            events = _collect_sse_events(
                post_conversation_message_stream(
                    pdf_cpp.conversation_id,
                    ChatMessageCreateRequest(content="Explain do-while loop vs range-based for loop in C++"),
                    db=db,
                    provider=provider,  # type: ignore[arg-type]
                )
            )
            self.assertEqual(events[-1]["type"], "done")

            conv_row = db.get(TopicConversation, pdf_cpp.conversation_id)
            assert conv_row is not None
            self.assertEqual(conv_row.title, "C++ Iteration Notes")
            self.assertEqual(conv_row.custom_topic_title, "C++ Iteration Notes")

            cpp_detail = get_pdf_document(pdf_cpp.id, db=db)
            tag_sub_slugs = {t.subtopic_slug for t in cpp_detail.tags if t.subtopic_slug}
            self.assertIn("cpp-do-while-loops", tag_sub_slugs)

            # Mastery updated for matched curriculum subtopics (10% theory)
            mastery_recs = list(
                db.execute(
                    select(SubtopicMasteryRecord).where(SubtopicMasteryRecord.student_id == self.student_id)
                ).scalars()
            )
            self.assertGreaterEqual(len(mastery_recs), 1)
            self.assertTrue(all(r.theory_score == 10.0 for r in mastery_recs))

            # Off-curriculum SQL PDF chat emits ZERO mastery events
            before_events = db.execute(select(func.count()).select_from(LearningEvent)).scalar_one()
            _collect_sse_events(
                post_conversation_message_stream(
                    pdf_sql.conversation_id,
                    ChatMessageCreateRequest(content="Explain SQL INNER JOIN and GROUP BY on page 1"),
                    db=db,
                    provider=provider,  # type: ignore[arg-type]
                )
            )
            after_events = db.execute(select(func.count()).select_from(LearningEvent)).scalar_one()
            self.assertEqual(before_events, after_events)

            # Chat Type filter composes cleanly with language/subtopic/concept/general_category
            all_convs = get_conversations(chat_type="all", db=db)
            self.assertEqual(len(all_convs), 3)

            pdf_convs = get_conversations(chat_type="pdf", db=db)
            self.assertEqual({c.id for c in pdf_convs}, {pdf_cpp.conversation_id, pdf_sql.conversation_id})

            tutor_convs = get_conversations(chat_type="tutor", db=db)
            self.assertEqual([c.id for c in tutor_convs], [tutor_conv.id])

            by_sub = get_conversations(
                chat_type="pdf",
                language_slug="cpp",
                subtopic_slug="cpp-do-while-loops",
                db=db,
            )
            self.assertEqual([c.id for c in by_sub], [pdf_cpp.conversation_id])

            by_concept = get_conversations(
                chat_type="pdf",
                concept_slug="concept-loops-and-iteration",
                db=db,
            )
            self.assertEqual([c.id for c in by_concept], [pdf_cpp.conversation_id])

            by_cat = get_conversations(
                chat_type="pdf",
                general_category="Databases & SQL",
                db=db,
            )
            self.assertEqual([c.id for c in by_cat], [pdf_sql.conversation_id])

            # Deleting PDF cleanly removes conversation_tags, conversation, and file
            remove_pdf_document(pdf_cpp.id, db=db)
            remaining_tags = db.execute(
                select(func.count())
                .select_from(ConversationTag)
                .where(ConversationTag.conversation_id == pdf_cpp.conversation_id)
            ).scalar_one()
            self.assertEqual(remaining_tags, 0)
            self.assertIsNone(db.get(TopicConversation, pdf_cpp.conversation_id))
            self.assertFalse((self.paths.pdfs_dir / f"{pdf_cpp.id}.pdf").exists())


if __name__ == "__main__":
    unittest.main()
