import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  deletePdf,
  fetchPdfBlobUrl,
  fetchPdfDetail,
  fetchPdfs,
  generateConversationRevision,
  listConversationMessages,
  retryPdfSummary,
  streamContinueTutorMessage,
  streamTutorMessage,
  uploadPdf,
  type ChatMessageResponse,
  type ConversationRevisionResponse,
  type PdfDocumentDetail,
  type PdfDocumentSummary,
  type PdfQuotaSummary,
} from "../api/client.ts";
import {
  buildPdfLibraryTagPills,
  computePdfQuotaPercent,
  DEFAULT_PDF_MAX_FILE_BYTES,
  formatPdfBytes,
  getPdfSummaryStatusBadge,
  hasActivePdfSummarization,
  isPdfSummaryInFlight,
  resolvePdfSplitPaneLayout,
  validatePdfUploadFile,
  type PdfNarrowTab,
  type PdfWorkspaceViewMode,
} from "../pdfHelpers.ts";
import {
  appendContinuationChunk,
  canOpenChatRevision,
  classifyTutorError,
  shouldCloseRevisionOnKey,
  shouldSubmitOnEnter,
  sortMessagesChronologically,
  validateMessageInput,
} from "../tutorState.ts";
import type { PendingPdfOpen } from "../workspaceState.ts";
import { useSpeechToText } from "../useSpeechToText.ts";
import { BrandLogo } from "./BrandLogo.tsx";
import { ChatMarkdown } from "./ChatMarkdown.tsx";
import { MicDictateButton } from "./MicDictateButton.tsx";
import { StatusState } from "./StatusState.tsx";

interface PdfWorkspacePageProps {
  apiBase: string;
  pendingOpen?: PendingPdfOpen | null;
  onConsumePendingOpen?: () => void;
  onPdfDeleted?: (conversationId: string | null) => void;
}

interface UiPdfChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  streaming?: boolean;
}

const PDF_STARTER_PROMPTS = [
  "Summarize the main concepts in this PDF",
  "Explain the key definitions with examples",
  "Quiz me on the key ideas from this document",
];

function toUiMessages(rows: ChatMessageResponse[]): UiPdfChatMessage[] {
  return sortMessagesChronologically(rows).map((row) => ({
    id: row.id,
    role: row.role === "assistant" ? "assistant" : "user",
    content: row.content,
  }));
}

export function PdfWorkspacePage({
  apiBase,
  pendingOpen = null,
  onConsumePendingOpen,
  onPdfDeleted,
}: PdfWorkspacePageProps) {
  const [viewMode, setViewMode] = useState<PdfWorkspaceViewMode>("library");
  const [items, setItems] = useState<PdfDocumentSummary[]>([]);
  const [quota, setQuota] = useState<PdfQuotaSummary | null>(null);
  const [search, setSearch] = useState<string>("");
  const [loadingList, setLoadingList] = useState<boolean>(true);
  const [listError, setListError] = useState<string | null>(null);

  const [uploadTitle, setUploadTitle] = useState<string>("");
  const [uploading, setUploading] = useState<boolean>(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState<boolean>(false);

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [activePdf, setActivePdf] = useState<PdfDocumentDetail | null>(null);
  const [loadingActivePdf, setLoadingActivePdf] = useState<boolean>(false);
  const [activePdfError, setActivePdfError] = useState<string | null>(null);

  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [blobLoading, setBlobLoading] = useState<boolean>(false);
  const [blobError, setBlobError] = useState<string | null>(null);
  const [blobRetryToken, setBlobRetryToken] = useState<number>(0);

  const [summaryModalOpen, setSummaryModalOpen] = useState<boolean>(false);
  const [revisionOpen, setRevisionOpen] = useState<boolean>(false);
  const [revisionLoading, setRevisionLoading] = useState<boolean>(false);
  const [revisionError, setRevisionError] = useState<string | null>(null);
  const [revisionData, setRevisionData] = useState<ConversationRevisionResponse | null>(null);

  const [messages, setMessages] = useState<UiPdfChatMessage[]>([]);
  const [loadingMessages, setLoadingMessages] = useState<boolean>(false);
  const [messagesError, setMessagesError] = useState<string | null>(null);
  const [input, setInput] = useState<string>("");
  const [inputError, setInputError] = useState<string | null>(null);
  const [streaming, setStreaming] = useState<boolean>(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [truncatedMessageId, setTruncatedMessageId] = useState<string | null>(null);

  const [narrowTab, setNarrowTab] = useState<PdfNarrowTab>("pdf");
  const [containerWidth, setContainerWidth] = useState<number>(1200);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const splitContainerRef = useRef<HTMLDivElement | null>(null);
  const chatAbortRef = useRef<AbortController | null>(null);
  const streamEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const resizeTextarea = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    const next = Math.min(el.scrollHeight, 140);
    el.style.height = `${next}px`;
    el.style.overflowY = el.scrollHeight > 140 ? "auto" : "hidden";
  }, []);

  useEffect(() => {
    resizeTextarea();
  }, [input, resizeTextarea, viewMode]);

  const handleSttTextChange = useCallback(
    (nextText: string) => {
      setInput(nextText);
      if (inputError) setInputError(null);
      requestAnimationFrame(() => resizeTextarea());
    },
    [inputError, resizeTextarea],
  );

  const stt = useSpeechToText({
    apiBase,
    text: input,
    onTextChange: handleSttTextChange,
    disabled: streaming || viewMode !== "split" || !activePdf?.conversation_id,
    maxLength: 2000,
  });
  const abortSttRef = useRef(stt.abortListening);
  abortSttRef.current = stt.abortListening;
  const clearSttErrorRef = useRef(stt.clearError);
  clearSttErrorRef.current = stt.clearError;

  const loadList = useCallback(
    async (query: string = search, silent = false) => {
      if (!silent) {
        setLoadingList(true);
      }
      setListError(null);
      try {
        const res = await fetchPdfs(apiBase, query);
        setItems(res.items);
        setQuota(res.quota);
      } catch (err) {
        if (!silent) {
          setListError(classifyTutorError(err).message);
        }
      } finally {
        if (!silent) {
          setLoadingList(false);
        }
      }
    },
    [apiBase, search],
  );

  // Load library list on mount and when search changes (debounced when non-empty)
  useEffect(() => {
    if (viewMode !== "library") return;
    const timer = window.setTimeout(() => {
      void loadList(search);
    }, search.trim() ? 200 : 0);
    return () => window.clearTimeout(timer);
  }, [viewMode, search, loadList]);

  // Handle incoming handoff (e.g., from Chat History)
  useEffect(() => {
    if (!pendingOpen) return;
    const { pdfId, mode } = pendingOpen;
    onConsumePendingOpen?.();

    let cancelled = false;
    setLoadingActivePdf(true);
    setActivePdfError(null);
    setActionError(null);
    setViewMode(mode);
    setNarrowTab(mode === "split" ? "chat" : "pdf");

    void (async () => {
      try {
        const detail = await fetchPdfDetail(apiBase, pdfId);
        if (!cancelled) {
          setActivePdf(detail);
        }
      } catch (err) {
        if (!cancelled) {
          setActivePdf(null);
          setActivePdfError(classifyTutorError(err).message);
          setViewMode("library");
          setActionError(classifyTutorError(err).message);
        }
      } finally {
        if (!cancelled) {
          setLoadingActivePdf(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [pendingOpen, apiBase, onConsumePendingOpen]);

  // Light 4s polling ONLY while at least one PDF has summary_status in ("pending", "processing")
  const hasPendingInList = useMemo(() => hasActivePdfSummarization(items), [items]);
  const activeSummaryInFlight = activePdf ? isPdfSummaryInFlight(activePdf.summary_status) : false;

  useEffect(() => {
    if (viewMode === "library") {
      if (!hasPendingInList) return;
      const timer = window.setInterval(() => {
        void loadList(search, true);
      }, 4000);
      return () => window.clearInterval(timer);
    }

    if (!activePdf || !activeSummaryInFlight) return;
    const pdfId = activePdf.id;
    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const fresh = await fetchPdfDetail(apiBase, pdfId);
          setActivePdf((prev) => (prev && prev.id === fresh.id ? fresh : prev));
        } catch {
          // Ignore transient poll errors while reading
        }
      })();
    }, 4000);
    return () => window.clearInterval(timer);
  }, [viewMode, hasPendingInList, activePdf, activeSummaryInFlight, apiBase, search, loadList]);

  // Blob URL loader for Reader / Split mode — ALWAYS revokes on switch or unmount
  const activePdfId = viewMode !== "library" ? activePdf?.id ?? null : null;
  useEffect(() => {
    if (!activePdfId) {
      setBlobUrl(null);
      setBlobLoading(false);
      setBlobError(null);
      return;
    }

    const controller = new AbortController();
    let createdUrl: string | null = null;
    let active = true;

    setBlobLoading(true);
    setBlobError(null);
    setBlobUrl(null);

    void (async () => {
      try {
        const url = await fetchPdfBlobUrl(apiBase, activePdfId, controller.signal);
        if (!active || controller.signal.aborted) {
          URL.revokeObjectURL(url);
          return;
        }
        createdUrl = url;
        setBlobUrl(url);
      } catch (err) {
        if (!active || controller.signal.aborted) return;
        setBlobError(classifyTutorError(err).message);
      } finally {
        if (active && !controller.signal.aborted) {
          setBlobLoading(false);
        }
      }
    })();

    return () => {
      active = false;
      controller.abort();
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
      setBlobUrl(null);
    };
  }, [apiBase, activePdfId, blobRetryToken]);

  // Load persisted messages when Split-Screen Study Mode opens with a linked conversation
  const activeConversationId =
    viewMode === "split" ? activePdf?.conversation_id ?? null : null;

  const loadConversationMessages = useCallback(
    async (convId: string) => {
      setLoadingMessages(true);
      setMessagesError(null);
      try {
        const rows = await listConversationMessages(convId, apiBase);
        setMessages(toUiMessages(rows));
      } catch (err) {
        setMessagesError(classifyTutorError(err).message);
      } finally {
        setLoadingMessages(false);
      }
    },
    [apiBase],
  );

  useEffect(() => {
    abortSttRef.current();
    clearSttErrorRef.current();
    setRevisionOpen(false);
    setRevisionError(null);
    setRevisionData(null);
    setStreamError(null);
    setInputError(null);

    if (!activeConversationId) {
      setMessages([]);
      setMessagesError(null);
      setLoadingMessages(false);
      return;
    }

    void loadConversationMessages(activeConversationId);

    return () => {
      chatAbortRef.current?.abort();
      chatAbortRef.current = null;
      setStreaming(false);
    };
  }, [activeConversationId, loadConversationMessages]);

  // Scroll chat stream as messages arrive
  useEffect(() => {
    if (viewMode === "split") {
      streamEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, streaming, viewMode]);

  // Observe center pane width in Split Mode to switch to PDF | Chat tabs when < 900px
  useEffect(() => {
    if (viewMode !== "split") return;
    const node = splitContainerRef.current;
    if (!node) return;

    const updateWidth = (w: number) => {
      if (w > 0) {
        setContainerWidth(w);
      }
    };

    updateWidth(node.getBoundingClientRect().width);

    if (typeof ResizeObserver === "undefined") {
      return;
    }
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        updateWidth(entry.contentRect.width);
      }
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [viewMode]);

  // Close modals on Escape
  useEffect(() => {
    if (!summaryModalOpen && !revisionOpen) return;
    const handleKey = (e: globalThis.KeyboardEvent) => {
      if (shouldCloseRevisionOnKey(e.key)) {
        setSummaryModalOpen(false);
        setRevisionOpen(false);
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [summaryModalOpen, revisionOpen]);

  // Abort any in-flight stream on unmount
  useEffect(() => {
    return () => {
      chatAbortRef.current?.abort();
    };
  }, []);

  const handleFileUpload = async (file: File) => {
    setUploadError(null);
    setActionError(null);
    const maxFileBytes = quota?.max_file_bytes ?? DEFAULT_PDF_MAX_FILE_BYTES;
    const validationErr = validatePdfUploadFile(file, maxFileBytes);
    if (validationErr) {
      setUploadError(validationErr);
      return;
    }

    setUploading(true);
    try {
      await uploadPdf(apiBase, file, uploadTitle.trim() || undefined);
      setUploadTitle("");
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      await loadList(search, false);
    } catch (err) {
      setUploadError(classifyTutorError(err).message);
    } finally {
      setUploading(false);
    }
  };

  const handleFileInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      void handleFileUpload(file);
    }
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragOver(false);
    if (uploading) return;
    const file = e.dataTransfer.files?.[0];
    if (file) {
      void handleFileUpload(file);
    }
  };

  const handleOpenPdf = (doc: PdfDocumentSummary, mode: "read" | "split") => {
    stt.abortListening();
    stt.clearError();
    setActionError(null);
    setActivePdfError(null);
    setTruncatedMessageId(null);
    setSummaryModalOpen(false);
    setRevisionOpen(false);
    setActivePdf(doc);
    setViewMode(mode);
    setNarrowTab("pdf");
  };

  const handleBackToLibrary = () => {
    stt.abortListening();
    stt.clearError();
    chatAbortRef.current?.abort();
    chatAbortRef.current = null;
    setStreaming(false);
    setTruncatedMessageId(null);
    setSummaryModalOpen(false);
    setRevisionOpen(false);
    setActivePdf(null);
    setActivePdfError(null);
    setViewMode("library");
  };

  const handleRetrySummary = async (pdfId: string) => {
    setActionError(null);
    setRetryingId(pdfId);
    try {
      const updated = await retryPdfSummary(apiBase, pdfId);
      setItems((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      setActivePdf((prev) => (prev && prev.id === updated.id ? updated : prev));
    } catch (err) {
      setActionError(classifyTutorError(err).message);
    } finally {
      setRetryingId(null);
    }
  };

  const handleDeletePdf = async (doc: PdfDocumentSummary) => {
    setActionError(null);
    setDeletingId(doc.id);
    try {
      await deletePdf(apiBase, doc.id);
      setConfirmDeleteId(null);
      onPdfDeleted?.(doc.conversation_id);
      await loadList(search, false);
    } catch (err) {
      setActionError(classifyTutorError(err).message);
    } finally {
      setDeletingId(null);
    }
  };

  const handleTextareaChange = (val: string) => {
    setInput(val);
    stt.syncExternalTextEdit(val);
    if (inputError) setInputError(null);
    resizeTextarea();
  };

  const handleStopStream = () => {
    chatAbortRef.current?.abort();
    chatAbortRef.current = null;
    setStreaming(false);
    setMessages((prev) => prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)));
  };

  const sendText = async (rawText: string) => {
    if (streaming || !activePdf?.conversation_id) return;
    stt.abortListening();
    stt.clearError();
    const validationErr = validateMessageInput(rawText);
    if (validationErr) {
      setInputError(validationErr);
      return;
    }

    const text = rawText.trim();
    const convId = activePdf.conversation_id;
    setInput("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.overflowY = "hidden";
    }
    setInputError(null);
    setStreamError(null);
    setTruncatedMessageId(null);

    const userTempId = `pdf-u-${Date.now()}`;
    const asstTempId = `pdf-a-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: userTempId, role: "user", content: text },
      { id: asstTempId, role: "assistant", content: "", streaming: true },
    ]);
    setStreaming(true);

    const controller = new AbortController();
    chatAbortRef.current = controller;

    try {
      await streamTutorMessage(
        apiBase,
        convId,
        text,
        {
          onToken: (chunk) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === asstTempId ? { ...m, content: m.content + chunk } : m)),
            );
          },
          onDone: (meta) => {
            const finalId = meta.assistant_message_id ?? meta.message_id ?? asstTempId;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === asstTempId
                  ? { ...m, id: finalId, streaming: false }
                  : m,
              ),
            );
            setTruncatedMessageId(meta.truncated ? finalId : null);
          },
          onError: (err) => {
            setStreamError(err.message);
            setMessages((prev) =>
              prev.filter((m) => !(m.id === asstTempId && m.content.trim() === "")),
            );
          },
        },
        controller.signal,
      );
    } catch (err) {
      if ((err as { name?: string })?.name !== "AbortError") {
        setStreamError(classifyTutorError(err).message);
        setMessages((prev) =>
          prev.filter((m) => !(m.id === asstTempId && m.content.trim() === "")),
        );
      }
    } finally {
      chatAbortRef.current = null;
      setStreaming(false);
      setMessages((prev) => prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)));
    }
  };

  const handleContinueGenerating = async (messageId: string) => {
    const convId = activePdf?.conversation_id;
    if (!convId || streaming) return;
    setStreamError(null);
    setTruncatedMessageId(null);
    setStreaming(true);
    setMessages((prev) =>
      prev.map((m) => (m.id === messageId ? { ...m, streaming: true } : m)),
    );

    const controller = new AbortController();
    chatAbortRef.current = controller;

    try {
      await streamContinueTutorMessage(
        apiBase,
        convId,
        messageId,
        {
          onToken: (chunk) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === messageId
                  ? { ...m, content: appendContinuationChunk(m.content, chunk) }
                  : m,
              ),
            );
          },
          onDone: (meta) => {
            const finalId = meta.assistant_message_id ?? meta.message_id ?? messageId;
            setMessages((prev) =>
              prev.map((m) => (m.id === messageId ? { ...m, id: finalId, streaming: false } : m)),
            );
            setTruncatedMessageId(meta.truncated ? finalId : null);
          },
          onError: (err) => {
            setStreamError(err.message);
          },
        },
        controller.signal,
      );
    } catch (err) {
      if ((err as { name?: string })?.name !== "AbortError") {
        setStreamError(classifyTutorError(err).message);
      }
    } finally {
      chatAbortRef.current = null;
      setStreaming(false);
      setMessages((prev) => prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)));
    }
  };

  const handleChatSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendText(input);
  };

  const handleChatKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      shouldSubmitOnEnter({
        key: e.key,
        shiftKey: e.shiftKey,
        isComposing: e.nativeEvent.isComposing,
      })
    ) {
      e.preventDefault();
      void sendText(input);
    }
  };

  const openRevision = async () => {
    const convId = activePdf?.conversation_id ?? null;
    if (!convId || !canOpenChatRevision(convId, messages.length, streaming)) {
      return;
    }
    setRevisionOpen(true);
    setRevisionLoading(true);
    setRevisionError(null);
    try {
      const res = await generateConversationRevision(apiBase, convId);
      setRevisionData(res);
    } catch (err) {
      setRevisionError(classifyTutorError(err).message);
    } finally {
      setRevisionLoading(false);
    }
  };

  // --- Render Library Mode ---
  if (viewMode === "library") {
    const quotaPct = quota ? computePdfQuotaPercent(quota.used_bytes, quota.quota_bytes) : 0;
    const maxFileLabel = formatPdfBytes(quota?.max_file_bytes ?? DEFAULT_PDF_MAX_FILE_BYTES);

    return (
      <section className="pdf-library-page" aria-label="PDF Study Library">
        <div className="workspace-center-header pdf-library-header">
          <div>
            <h1 className="workspace-page-title">PDFs</h1>
            <p className="workspace-page-desc muted">
              Upload study PDFs, read full-screen, or study side-by-side with grounded AI chat.
            </p>
          </div>
          {quota && (
            <div className="pdf-quota-box" aria-label="PDF Storage Quota">
              <div className="pdf-quota-label">
                <span>
                  {formatPdfBytes(quota.used_bytes)} / {formatPdfBytes(quota.quota_bytes)} used
                </span>
                <span className="muted">Max {maxFileLabel} / file</span>
              </div>
              <div className="pdf-quota-track" aria-hidden="true">
                <div className="pdf-quota-fill" style={{ width: `${quotaPct}%` }} />
              </div>
            </div>
          )}
        </div>

        <div
          className={`pdf-upload-bar${dragOver ? " is-drag-over" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            if (!uploading) setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={handleDrop}
        >
          <div className="pdf-upload-fields">
            <label htmlFor="pdf-upload-title" className="workspace-sr-label">
              Optional PDF title
            </label>
            <input
              id="pdf-upload-title"
              name="pdf_title"
              type="text"
              className="workspace-select pdf-upload-title-input"
              placeholder="Optional title (defaults to filename)"
              value={uploadTitle}
              onChange={(e) => setUploadTitle(e.target.value)}
              maxLength={200}
              disabled={uploading}
            />
            <input
              ref={fileInputRef}
              id="pdf-upload-input"
              name="pdf_file"
              type="file"
              accept="application/pdf,.pdf"
              className="workspace-sr-label"
              onChange={handleFileInputChange}
              disabled={uploading}
            />
            <button
              type="button"
              className="workspace-primary-btn"
              onClick={() => fileInputRef.current?.click()}
              disabled={uploading}
            >
              {uploading ? "Uploading PDF..." : "Upload PDF"}
            </button>
          </div>
          <span className="muted pdf-upload-hint">
            Drag &amp; drop a `.pdf` file here (up to {maxFileLabel})
          </span>
          {uploading && (
            <div className="ai-wait-card" role="status">
              <BrandLogo size="md" animated />
              <div className="ai-wait-card-text">
                <strong>Indexing PDF document...</strong>
                <span>Extracting text and building local search index.</span>
              </div>
            </div>
          )}
        </div>

        {uploadError && (
          <StatusState variant="error" title="Upload Failed" message={uploadError} />
        )}

        {actionError && (
          <StatusState variant="error" title="PDF Action Failed" message={actionError} />
        )}

        <div className="pdf-library-toolbar">
          <label htmlFor="pdf-library-search" className="workspace-sr-label">
            Search stored PDFs
          </label>
          <input
            id="pdf-library-search"
            name="pdf_search"
            type="search"
            className="chat-history-search"
            placeholder="Search PDFs by title, filename, or topic tag..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <div className="pdf-library-scroll">
          {loadingList && (
            <StatusState variant="loading" title="Loading PDFs..." message="Fetching your local PDF library." />
          )}

          {!loadingList && listError && (
            <StatusState
              variant="error"
              title="Could Not Load PDFs"
              message={listError}
              actionLabel="Retry"
              onAction={() => void loadList(search)}
            />
          )}

          {!loadingList && !listError && items.length === 0 && (
            <StatusState
              variant="empty"
              title={search.trim() ? "No Matching PDFs" : "No PDFs Uploaded Yet"}
              message={
                search.trim()
                  ? "Try a different search term."
                  : "Upload a PDF above to read it in full-pane mode or study it side-by-side with AI Tutor."
              }
            />
          )}

          {!loadingList && !listError && items.length > 0 && (
            <ul className="pdf-library-list">
              {items.map((doc) => {
                const badge = getPdfSummaryStatusBadge(doc.summary_status);
                const tagPills = buildPdfLibraryTagPills(doc);
                const isConfirmingDelete = confirmDeleteId === doc.id;
                const isDeleting = deletingId === doc.id;
                const isRetrying = retryingId === doc.id;
                return (
                  <li key={doc.id} className="pdf-library-item">
                    <div className="pdf-library-item-main">
                      <div className="pdf-library-item-info">
                        <div className="pdf-library-title-row">
                          <strong className="pdf-library-title">{doc.title}</strong>
                          <span className={badge.badgeClass}>{badge.label}</span>
                          {badge.canRetry && (
                            <button
                              type="button"
                              className="workspace-mini-btn"
                              onClick={() => void handleRetrySummary(doc.id)}
                              disabled={isRetrying}
                            >
                              {isRetrying ? "Retrying..." : "Retry"}
                            </button>
                          )}
                        </div>
                        <div className="pdf-library-meta muted">
                          <span>
                            {doc.page_count} {doc.page_count === 1 ? "page" : "pages"}
                          </span>
                          <span>·</span>
                          <span>{formatPdfBytes(doc.file_size_bytes)}</span>
                          {doc.original_filename && doc.original_filename !== doc.title && (
                            <>
                              <span>·</span>
                              <span className="pdf-library-filename">{doc.original_filename}</span>
                            </>
                          )}
                        </div>
                        {tagPills.length > 0 && (
                          <div className="pdf-library-tags" aria-label="Document topics">
                            {tagPills.map((pill, idx) => (
                              <span
                                key={`${doc.id}-tag-${idx}`}
                                className={`badge pdf-library-tag-pill${pill.kind === "subtopic" ? " badge--subtopic" : ""}`}
                              >
                                {pill.label}
                              </span>
                            ))}
                          </div>
                        )}
                        {doc.summary_error && badge.canRetry && (
                          <div className="tutor-inline-error">{doc.summary_error}</div>
                        )}
                      </div>

                      <div className="pdf-library-actions">
                        {isConfirmingDelete ? (
                          <>
                            <button
                              type="button"
                              className="workspace-mini-btn chat-history-delete-confirm"
                              onClick={() => void handleDeletePdf(doc)}
                              disabled={isDeleting}
                            >
                              {isDeleting ? "Deleting..." : "Confirm Delete"}
                            </button>
                            <button
                              type="button"
                              className="workspace-mini-btn"
                              onClick={() => setConfirmDeleteId(null)}
                              disabled={isDeleting}
                            >
                              Cancel
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              className="workspace-mini-btn"
                              onClick={() => handleOpenPdf(doc, "read")}
                            >
                              Read
                            </button>
                            <button
                              type="button"
                              className="workspace-primary-btn pdf-open-chat-btn"
                              onClick={() => handleOpenPdf(doc, "split")}
                            >
                              Open with Chat
                            </button>
                            <button
                              type="button"
                              className="workspace-mini-btn"
                              onClick={() => setConfirmDeleteId(doc.id)}
                            >
                              Delete
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </section>
    );
  }

  // --- Shared Loading / Missing Active PDF State for Read & Split Modes ---
  if (loadingActivePdf && !activePdf) {
    return (
      <section className="pdf-workspace-shell" aria-label="PDF Study Workspace">
        <div className="pdf-workspace-topbar">
          <button type="button" className="workspace-mini-btn" onClick={handleBackToLibrary}>
            ← Back to PDFs
          </button>
        </div>
        <StatusState variant="loading" title="Opening PDF..." message="Loading document details." />
      </section>
    );
  }

  if (!activePdf) {
    return (
      <section className="pdf-workspace-shell" aria-label="PDF Study Workspace">
        <div className="pdf-workspace-topbar">
          <button type="button" className="workspace-mini-btn" onClick={handleBackToLibrary}>
            ← Back to PDFs
          </button>
        </div>
        <StatusState
          variant="error"
          title="PDF Not Available"
          message={activePdfError ?? "Could not open the selected PDF."}
          actionLabel="Back to PDFs"
          onAction={handleBackToLibrary}
        />
      </section>
    );
  }

  const summaryBadge = getPdfSummaryStatusBadge(activePdf.summary_status);
  const splitLayout = resolvePdfSplitPaneLayout(containerWidth, narrowTab);
  const pdfViewerPane = (
    <div className="pdf-viewer-frame-wrap">
      {blobLoading && (
        <StatusState variant="loading" title="Loading PDF..." message="Preparing secure local viewer." />
      )}
      {!blobLoading && blobError && (
        <StatusState
          variant="error"
          title="Could Not Load PDF File"
          message={blobError}
          actionLabel="Retry"
          onAction={() => setBlobRetryToken((n) => n + 1)}
        />
      )}
      {!blobLoading && !blobError && blobUrl && (
        <iframe
          src={blobUrl}
          title={activePdf.title}
          className="pdf-viewer-iframe"
        />
      )}
    </div>
  );

  const summaryModal = summaryModalOpen && (
    <div
      className="tutor-revision-backdrop"
      role="presentation"
      onClick={() => setSummaryModalOpen(false)}
    >
      <div
        className="tutor-revision-modal"
        role="dialog"
        aria-modal="true"
        aria-label="PDF AI Summary"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="tutor-revision-header">
          <div className="tutor-revision-title-group">
            <h3>AI Summary</h3>
            <span className={summaryBadge.badgeClass}>{summaryBadge.label}</span>
          </div>
          <div className="tutor-revision-actions">
            {summaryBadge.canRetry && (
              <button
                type="button"
                className="workspace-mini-btn"
                onClick={() => void handleRetrySummary(activePdf.id)}
                disabled={retryingId === activePdf.id}
              >
                {retryingId === activePdf.id ? "Retrying..." : "Retry"}
              </button>
            )}
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => setSummaryModalOpen(false)}
            >
              Close
            </button>
          </div>
        </div>
        <div className="tutor-revision-body">
          {isPdfSummaryInFlight(activePdf.summary_status) && (
            <StatusState
              variant="loading"
              title="Summarizing PDF..."
              message="Generating a grounded summary in the background. You can close this and keep reading or chatting."
            />
          )}
          {summaryBadge.canRetry && (
            <StatusState
              variant="error"
              title="Summary Unavailable"
              message={activePdf.summary_error ?? "PDF summarization did not complete."}
              actionLabel="Retry Summary"
              onAction={() => void handleRetrySummary(activePdf.id)}
            />
          )}
          {activePdf.summary_status === "ready" && activePdf.ai_summary && (
            <ChatMarkdown content={activePdf.ai_summary} />
          )}
          {activePdf.summary_status === "ready" && !activePdf.ai_summary && (
            <StatusState
              variant="empty"
              title="No Summary Content"
              message="No text summary was produced for this PDF."
            />
          )}
        </div>
      </div>
    </div>
  );

  const revisionModal = revisionOpen && (
    <div
      className="tutor-revision-backdrop"
      role="presentation"
      onClick={() => setRevisionOpen(false)}
    >
      <div
        className="tutor-revision-modal"
        role="dialog"
        aria-modal="true"
        aria-label="PDF Chat Revision Sheet"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="tutor-revision-header">
          <div className="tutor-revision-title-group">
            <h3>Chat Revision Sheet</h3>
            {revisionData?.source === "deterministic_fallback" && (
              <span className="tutor-revision-badge">Offline summary</span>
            )}
          </div>
          <div className="tutor-revision-actions">
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => void openRevision()}
              disabled={revisionLoading}
            >
              {revisionLoading ? "Refreshing..." : "Refresh"}
            </button>
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => setRevisionOpen(false)}
            >
              Close
            </button>
          </div>
        </div>
        <div className="tutor-revision-body">
          {revisionLoading && !revisionData && (
            <StatusState
              variant="loading"
              title="Generating revision sheet..."
              message="Summarizing key concepts and takeaways from this PDF chat."
            />
          )}
          {revisionError && (
            <StatusState
              variant="error"
              title="Could not generate revision sheet"
              message={revisionError}
              actionLabel="Retry"
              onAction={() => void openRevision()}
            />
          )}
          {!revisionError && revisionData && (
            <ChatMarkdown content={revisionData.markdown} />
          )}
        </div>
      </div>
    </div>
  );

  // --- Render Full-Pane Scrollable Reader Mode ---
  if (viewMode === "read") {
    return (
      <section className="pdf-workspace-shell pdf-reader-shell" aria-label="PDF Reader Mode">
        <header className="pdf-workspace-topbar">
          <div className="pdf-topbar-left">
            <button type="button" className="workspace-mini-btn" onClick={handleBackToLibrary}>
              ← Back to PDFs
            </button>
            <h1 className="pdf-topbar-title" title={activePdf.title}>
              {activePdf.title}
            </h1>
            <span className="badge">
              {activePdf.page_count} {activePdf.page_count === 1 ? "page" : "pages"}
            </span>
          </div>
          <div className="pdf-topbar-actions">
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => setSummaryModalOpen(true)}
            >
              AI Summary
            </button>
            <button
              type="button"
              className="workspace-primary-btn"
              onClick={() => {
                setNarrowTab("pdf");
                setViewMode("split");
              }}
            >
              Open Split Chat
            </button>
          </div>
        </header>

        <div className="pdf-reader-body">{pdfViewerPane}</div>

        {summaryModal}
      </section>
    );
  }

  // --- Render 50/50 Split-Screen Study Mode ---
  return (
    <section
      ref={splitContainerRef}
      className="pdf-workspace-shell pdf-split-shell"
      aria-label="PDF Split-Screen Study Mode"
    >
      <header className="pdf-workspace-topbar">
        <div className="pdf-topbar-left">
          <button type="button" className="workspace-mini-btn" onClick={handleBackToLibrary}>
            ← Back to PDFs
          </button>
          <h1 className="pdf-topbar-title" title={activePdf.title}>
            {activePdf.title}
          </h1>
          <span className="badge">
            {activePdf.page_count} {activePdf.page_count === 1 ? "page" : "pages"}
          </span>
        </div>
        <div className="pdf-topbar-actions">
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => setViewMode("read")}
          >
            Read Only
          </button>
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => setSummaryModalOpen(true)}
          >
            AI Summary
          </button>
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => void openRevision()}
            disabled={!canOpenChatRevision(activePdf.conversation_id, messages.length, streaming)}
            title="Generate a concise revision sheet from this PDF chat"
          >
            Revision
          </button>
        </div>
      </header>

      {isPdfSummaryInFlight(activePdf.summary_status) && (
        <div className="pdf-split-status-note" role="status">
          Summary in progress — you can start chatting now.
        </div>
      )}

      {splitLayout.isNarrow && (
        <div className="pdf-split-narrow-tabs" role="tablist" aria-label="PDF Study View Switcher">
          <button
            type="button"
            role="tab"
            aria-selected={narrowTab === "pdf"}
            className={`pdf-split-narrow-tab${narrowTab === "pdf" ? " is-active" : ""}`}
            onClick={() => setNarrowTab("pdf")}
          >
            PDF
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={narrowTab === "chat"}
            className={`pdf-split-narrow-tab${narrowTab === "chat" ? " is-active" : ""}`}
            onClick={() => setNarrowTab("chat")}
          >
            Chat
          </button>
        </div>
      )}

      <div className={`pdf-split-grid${splitLayout.isNarrow ? " pdf-split-grid--narrow" : ""}`}>
        <div
          className={`pdf-split-pane pdf-split-pdf-pane${!splitLayout.showPdfPane ? " pdf-split-pane--hidden" : ""}`}
          aria-label="PDF Document Pane"
        >
          {pdfViewerPane}
        </div>

        <div
          className={`pdf-split-pane pdf-split-chat-pane${!splitLayout.showChatPane ? " pdf-split-pane--hidden" : ""}`}
          aria-label="PDF AI Chat Pane"
        >
          {!activePdf.conversation_id ? (
            <StatusState
              variant="error"
              title="PDF Chat Unavailable"
              message="No permanent conversation is linked to this PDF document."
            />
          ) : (
            <>
              <div className="pdf-chat-stream" aria-live="polite">
                <div className="pdf-chat-stream-inner">
                  {loadingMessages && (
                    <StatusState
                      variant="loading"
                      title="Loading chat history..."
                      message="Fetching saved messages for this PDF."
                    />
                  )}

                  {messagesError && (
                    <StatusState
                      variant="error"
                      title="Could Not Load Chat"
                      message={messagesError}
                      actionLabel="Retry"
                      onAction={() =>
                        activePdf.conversation_id &&
                        void loadConversationMessages(activePdf.conversation_id)
                      }
                    />
                  )}

                  {!loadingMessages && !messagesError && messages.length === 0 && (
                    <div className="tutor-empty-state pdf-chat-empty">
                      <h2 className="tutor-empty-heading">Ask about {activePdf.title}</h2>
                      <p className="muted">
                        Answers are grounded in your uploaded PDF with page citations.
                      </p>
                      <div className="tutor-starter-chips">
                        {PDF_STARTER_PROMPTS.map((prompt) => (
                          <button
                            key={prompt}
                            type="button"
                            className="tutor-starter-chip"
                            onClick={() => void sendText(prompt)}
                          >
                            {prompt}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {messages.map((msg) => (
                    <article
                      key={msg.id}
                      className={`chat-turn chat-turn-${msg.role}`}
                      aria-label={msg.role === "user" ? "Your message" : "AI Tutor reply"}
                    >
                      <div className="chat-turn-role">
                        {msg.role === "assistant" && <BrandLogo size="xs" />}
                        <span>{msg.role === "user" ? "You" : "Study Buddy"}</span>
                      </div>
                      <div className="chat-turn-body">
                        {msg.role === "assistant" ? (
                          msg.content ? (
                            <>
                              <ChatMarkdown content={msg.content} />
                              {msg.streaming && (
                                <div className="ai-streaming-status" role="status">
                                  <BrandLogo size="xs" animated />
                                  <span>Generating response...</span>
                                </div>
                              )}
                            </>
                          ) : msg.streaming ? (
                            <span className="ai-thinking-indicator" role="status">
                              <BrandLogo size="sm" animated />
                              <span>Study Buddy is thinking...</span>
                            </span>
                          ) : null
                        ) : (
                          <div className="chat-user-text">{msg.content}</div>
                        )}
                        {msg.role === "assistant" &&
                          !msg.streaming &&
                          !streaming &&
                          truncatedMessageId === msg.id && (
                            <div className="tutor-continue-row">
                              <span className="tutor-continue-caption">
                                Response reached length limit
                              </span>
                              <button
                                type="button"
                                className="workspace-mini-btn tutor-continue-btn"
                                onClick={() => void handleContinueGenerating(msg.id)}
                              >
                                Continue generating
                              </button>
                            </div>
                          )}
                      </div>
                    </article>
                  ))}

                  {streamError && (
                    <StatusState variant="error" title="AI Tutor Error" message={streamError} />
                  )}
                  <div ref={streamEndRef} />
                </div>
              </div>

              <form onSubmit={handleChatSubmit} className="tutor-composer pdf-chat-composer">
                <div className="tutor-composer-inner pdf-chat-composer-inner">
                  <label htmlFor="pdf-chat-input" className="workspace-sr-label">
                    Ask a question about this PDF
                  </label>
                  <textarea
                    ref={textareaRef}
                    id="pdf-chat-input"
                    name="pdf_chat_message"
                    className="tutor-composer-textarea"
                    rows={1}
                    value={input}
                    onChange={(e) => handleTextareaChange(e.target.value)}
                    onKeyDown={handleChatKeyDown}
                    placeholder="Ask about this PDF... (Enter to send, Shift+Enter for new line)"
                    maxLength={2000}
                    disabled={streaming}
                  />
                  <div className="pdf-chat-mic-slot">
                    <MicDictateButton
                      status={stt.status}
                      disabled={streaming}
                      onToggle={stt.toggleListening}
                    />
                  </div>
                  {streaming ? (
                    <button
                      type="button"
                      className="workspace-icon-btn tutor-stop-btn"
                      onClick={handleStopStream}
                    >
                      Stop
                    </button>
                  ) : (
                    <button
                      type="submit"
                      className="workspace-primary-btn"
                      disabled={!input.trim()}
                    >
                      Send
                    </button>
                  )}
                </div>
                {inputError && <div className="tutor-composer-error">{inputError}</div>}
                {stt.error && (
                  <div className="tutor-composer-error" role="alert">
                    {stt.error}
                  </div>
                )}
              </form>
            </>
          )}
        </div>
      </div>

      {summaryModal}
      {revisionModal}
    </section>
  );
}
