import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  deleteConversation,
  listConversations,
  renameConversation,
  type ConversationResponse,
} from "../api/client.ts";
import { validateConversationRename } from "../openTopicHelpers.ts";
import { getConversationOpenTarget, isPdfLinkedConversation } from "../pdfHelpers.ts";
import { classifyTutorError } from "../tutorState.ts";
import { StatusState } from "./StatusState.tsx";

interface ChatHistoryPageProps {
  apiBase: string;
  initialConversationId?: string | null;
  onSelectConversation?: (conversationId: string | null) => void;
  onOpenConversation?: (conversationId: string) => void;
  onOpenPdfConversation?: (pdfId: string) => void;
  onManagePdfs?: () => void;
  onConversationUpdated?: (conv: ConversationResponse) => void;
}

function formatLanguageLabel(slug: string | null): string | null {
  if (slug === "python") return "Python 3.12";
  if (slug === "cpp") return "C++20";
  if (slug === "java") return "Java 25";
  return null;
}

function formatDateLabel(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export function ChatHistoryPage({
  apiBase,
  initialConversationId = null,
  onSelectConversation,
  onOpenConversation,
  onOpenPdfConversation,
  onManagePdfs,
  onConversationUpdated,
}: ChatHistoryPageProps) {
  const [conversations, setConversations] = useState<ConversationResponse[]>([]);
  const [search, setSearch] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState<string>("");
  const [renameError, setRenameError] = useState<string | null>(null);

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(
    async (query: string = search) => {
      setLoading(true);
      setError(null);
      try {
        const rows = await listConversations(
          { ...(query.trim() ? { q: query.trim() } : {}), limit: 100 },
          apiBase,
        );
        setConversations(rows);
      } catch (err) {
        setError(classifyTutorError(err).message);
      } finally {
        setLoading(false);
      }
    },
    [apiBase, search],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void load(search);
    }, search.trim() ? 200 : 0);
    return () => window.clearTimeout(timer);
  }, [search, load]);

  const handleOpen = (conv: ConversationResponse) => {
    const target = getConversationOpenTarget(conv);
    if (target.kind === "pdf") {
      onOpenPdfConversation?.(target.pdfId);
      return;
    }
    onSelectConversation?.(target.conversationId);
    onOpenConversation?.(target.conversationId);
  };

  const handleStartRename = (conv: ConversationResponse) => {
    setRenamingId(conv.id);
    setRenameDraft(conv.title);
    setRenameError(null);
    setConfirmDeleteId(null);
  };

  const handleSubmitRename = async (e: FormEvent, conv: ConversationResponse) => {
    e.preventDefault();
    const err = validateConversationRename(renameDraft);
    if (err) {
      setRenameError(err);
      return;
    }
    try {
      const updated = await renameConversation(conv.id, renameDraft.trim(), apiBase);
      setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setRenamingId(null);
      onConversationUpdated?.(updated);
    } catch (apiErr) {
      setRenameError(classifyTutorError(apiErr).message);
    }
  };

  const handleDelete = async (convId: string) => {
    setActionError(null);
    try {
      await deleteConversation(apiBase, convId);
      setConversations((prev) => prev.filter((c) => c.id !== convId));
      setConfirmDeleteId(null);
      if (initialConversationId === convId) {
        onSelectConversation?.(null);
      }
    } catch (err) {
      setActionError(classifyTutorError(err).message);
    }
  };

  return (
    <section className="chat-history-page" aria-label="Chat History">
      <div className="chat-history-toolbar">
        <label htmlFor="chat-history-search" className="workspace-sr-label">
          Search saved conversations
        </label>
        <input
          id="chat-history-search"
          name="chat_history_search"
          type="search"
          className="chat-history-search"
          placeholder="Search conversations..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      {actionError && (
        <StatusState variant="error" title="Action Failed" message={actionError} />
      )}

      {loading && (
        <StatusState variant="loading" title="Loading Chat History..." message="Fetching saved conversations." />
      )}

      {!loading && error && (
        <StatusState
          variant="error"
          title="Could Not Load Chat History"
          message={error}
          actionLabel="Retry"
          onAction={() => void load(search)}
        />
      )}

      {!loading && !error && conversations.length === 0 && (
        <StatusState
          variant="empty"
          title={search.trim() ? "No Matching Conversations" : "No Saved Conversations Yet"}
          message={
            search.trim()
              ? "Try a different search term."
              : "Start a conversation in AI Tutor and it will be saved here automatically."
          }
        />
      )}

      {!loading && !error && conversations.length > 0 && (
        <ul className="chat-history-list">
          {conversations.map((conv) => {
            const langLabel = formatLanguageLabel(conv.language_slug ?? null);
            const isPdf = isPdfLinkedConversation(conv);
            const isActive = initialConversationId === conv.id;
            return (
              <li
                key={conv.id}
                className={`chat-history-item${isActive ? " chat-history-item-active" : ""}`}
              >
                {renamingId === conv.id ? (
                  <form
                    onSubmit={(e) => void handleSubmitRename(e, conv)}
                    className="tutor-rename-form"
                  >
                    <label htmlFor={`rename-${conv.id}`} className="workspace-sr-label">
                      New title
                    </label>
                    <input
                      id={`rename-${conv.id}`}
                      name="rename_title"
                      type="text"
                      className="workspace-select tutor-rename-input"
                      value={renameDraft}
                      onChange={(e) => setRenameDraft(e.target.value)}
                      maxLength={200}
                      autoFocus
                    />
                    <button type="submit" className="workspace-mini-btn">
                      Save
                    </button>
                    <button
                      type="button"
                      className="workspace-mini-btn"
                      onClick={() => setRenamingId(null)}
                    >
                      Cancel
                    </button>
                    {renameError && <span className="tutor-inline-error">{renameError}</span>}
                  </form>
                ) : (
                  <div className="chat-history-row">
                    <button
                      type="button"
                      className="chat-history-open-btn"
                      onClick={() => handleOpen(conv)}
                    >
                      <span className="chat-history-title">{conv.title}</span>
                      <span className="chat-history-meta">
                        {isPdf && <span className="badge badge-pdf">PDF</span>}
                        {langLabel && <span className="badge">{langLabel}</span>}
                        <span className="muted">{formatDateLabel(conv.updated_at)}</span>
                      </span>
                    </button>

                    <div className="chat-history-actions">
                      {confirmDeleteId === conv.id ? (
                        <>
                          <button
                            type="button"
                            className="workspace-mini-btn chat-history-delete-confirm"
                            onClick={() => void handleDelete(conv.id)}
                          >
                            Confirm Delete
                          </button>
                          <button
                            type="button"
                            className="workspace-mini-btn"
                            onClick={() => setConfirmDeleteId(null)}
                          >
                            Cancel
                          </button>
                        </>
                      ) : (
                        <>
                          <button
                            type="button"
                            className="workspace-mini-btn"
                            onClick={() => handleStartRename(conv)}
                          >
                            Rename
                          </button>
                          {isPdf ? (
                            <button
                              type="button"
                              className="workspace-mini-btn chat-history-manage-pdfs"
                              onClick={() => onManagePdfs?.()}
                              title="PDF-linked chats are deleted from the PDFs tab"
                            >
                              Manage in PDFs
                            </button>
                          ) : (
                            <button
                              type="button"
                              className="workspace-mini-btn"
                              onClick={() => setConfirmDeleteId(conv.id)}
                            >
                              Delete
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
