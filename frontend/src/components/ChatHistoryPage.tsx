import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  deleteConversation,
  fetchCurriculumFilterOptions,
  listConversations,
  renameConversation,
  type ChatTypeFilter,
  type ConversationResponse,
  type FilterTopicOption,
  type ProgrammingLanguage,
  type UnifiedTopicOption,
} from "../api/client.ts";
import {
  ALL_LANGUAGES_CONCEPT_PREFIX,
  ALL_LANGUAGES_GENERAL_PREFIX,
  buildConversationCurriculumPills,
  filterSubtopicsForTopic,
  filterTopicsForLanguage,
  formatChatHistoryPillsDisplay,
  hasActiveChatHistoryFilters,
  parseChatHistoryTopicSelection,
} from "../chatHistoryHelpers.ts";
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
  const [selectedChatType, setSelectedChatType] = useState<ChatTypeFilter>("all");
  const [selectedLang, setSelectedLang] = useState<string>("");
  const [selectedTopicSlug, setSelectedTopicSlug] = useState<string>("");
  const [selectedSubtopicSlug, setSelectedSubtopicSlug] = useState<string>("");
  const [filterTopics, setFilterTopics] = useState<FilterTopicOption[]>([]);
  const [unifiedTopics, setUnifiedTopics] = useState<UnifiedTopicOption[]>([]);
  const [generalCategories, setGeneralCategories] = useState<string[]>([]);

  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState<string>("");
  const [renameError, setRenameError] = useState<string | null>(null);

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void fetchCurriculumFilterOptions(apiBase)
      .then((res) => {
        if (!cancelled) {
          setFilterTopics(res.topics);
          setUnifiedTopics(res.unified_topics ?? []);
          setGeneralCategories(res.general_categories ?? []);
        }
      })
      .catch(() => {
        // Non-blocking: search remains usable if filter options fail
      });
    return () => {
      cancelled = true;
    };
  }, [apiBase]);

  const parsedTopicSelection = useMemo(
    () => parseChatHistoryTopicSelection(selectedLang, selectedTopicSlug),
    [selectedLang, selectedTopicSlug],
  );

  const availableTopics = useMemo(
    () => (selectedLang ? filterTopicsForLanguage(filterTopics, selectedLang) : []),
    [filterTopics, selectedLang],
  );

  const availableSubtopics = useMemo(
    () =>
      selectedLang && parsedTopicSelection.topicSlug
        ? filterSubtopicsForTopic(availableTopics, parsedTopicSelection.topicSlug)
        : [],
    [availableTopics, selectedLang, parsedTopicSelection.topicSlug],
  );

  const filtersActive = hasActiveChatHistoryFilters({
    q: search,
    chatType: selectedChatType,
    languageSlug: selectedLang,
    topicSlug: parsedTopicSelection.topicSlug ?? "",
    subtopicSlug: selectedSubtopicSlug,
    conceptSlug: parsedTopicSelection.conceptSlug,
    generalCategory: parsedTopicSelection.generalCategory,
  });

  const load = useCallback(
    async (
      query: string = search,
      chatType: ChatTypeFilter = selectedChatType,
      lang: string = selectedLang,
      topicSelection: string = selectedTopicSlug,
      subtopicSlug: string = selectedSubtopicSlug,
    ) => {
      setLoading(true);
      setError(null);
      try {
        const parsed = parseChatHistoryTopicSelection(lang, topicSelection);
        const rows = await listConversations(
          {
            ...(query.trim() ? { q: query.trim() } : {}),
            ...(chatType !== "all" ? { chat_type: chatType } : {}),
            ...(lang === "python" || lang === "cpp" || lang === "java"
              ? { language_slug: lang as ProgrammingLanguage }
              : {}),
            ...(parsed.topicSlug ? { topic_slug: parsed.topicSlug } : {}),
            ...(parsed.conceptSlug ? { conceptSlug: parsed.conceptSlug } : {}),
            ...(parsed.generalCategory ? { generalCategory: parsed.generalCategory } : {}),
            ...(lang && subtopicSlug ? { subtopic_slug: subtopicSlug } : {}),
            limit: 100,
          },
          apiBase,
        );
        setConversations(rows);
      } catch (err) {
        setError(classifyTutorError(err).message);
      } finally {
        setLoading(false);
      }
    },
    [apiBase, search, selectedChatType, selectedLang, selectedTopicSlug, selectedSubtopicSlug],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void load(search, selectedChatType, selectedLang, selectedTopicSlug, selectedSubtopicSlug);
    }, search.trim() ? 200 : 0);
    return () => window.clearTimeout(timer);
  }, [search, selectedChatType, selectedLang, selectedTopicSlug, selectedSubtopicSlug, load]);

  const handleClearFilters = () => {
    setSearch("");
    setSelectedChatType("all");
    setSelectedLang("");
    setSelectedTopicSlug("");
    setSelectedSubtopicSlug("");
  };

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

        <div className="chat-history-filters" role="group" aria-label="Curriculum filters">
          <label htmlFor="chat-history-type-filter" className="workspace-sr-label">
            Filter by chat type
          </label>
          <select
            id="chat-history-type-filter"
            className="workspace-select chat-history-filter-select"
            value={selectedChatType}
            onChange={(e) => setSelectedChatType(e.target.value as ChatTypeFilter)}
          >
            <option value="all">All Chats</option>
            <option value="tutor">AI Tutor</option>
            <option value="pdf">PDF Chats</option>
          </select>

          <label htmlFor="chat-history-lang-filter" className="workspace-sr-label">
            Filter by language
          </label>
          <select
            id="chat-history-lang-filter"
            className="workspace-select chat-history-filter-select"
            value={selectedLang}
            onChange={(e) => {
              setSelectedLang(e.target.value);
              setSelectedTopicSlug("");
              setSelectedSubtopicSlug("");
            }}
          >
            <option value="">All Languages</option>
            <option value="python">Python 3.12</option>
            <option value="cpp">C++20</option>
            <option value="java">Java 25</option>
          </select>

          <label htmlFor="chat-history-topic-filter" className="workspace-sr-label">
            Filter by topic
          </label>
          <select
            id="chat-history-topic-filter"
            className="workspace-select chat-history-filter-select"
            value={selectedTopicSlug}
            onChange={(e) => {
              setSelectedTopicSlug(e.target.value);
              setSelectedSubtopicSlug("");
            }}
          >
            <option value="">All Topics</option>
            {!selectedLang ? (
              <>
                {unifiedTopics.length > 0 && (
                  <optgroup label="Curriculum Topics (All Languages)">
                    {unifiedTopics.map((t) => (
                      <option
                        key={t.concept_slug}
                        value={`${ALL_LANGUAGES_CONCEPT_PREFIX}${t.concept_slug}`}
                      >
                        {t.title}
                      </option>
                    ))}
                  </optgroup>
                )}
                {generalCategories.length > 0 && (
                  <optgroup label="General / Labs">
                    {generalCategories.map((cat) => (
                      <option key={cat} value={`${ALL_LANGUAGES_GENERAL_PREFIX}${cat}`}>
                        {cat}
                      </option>
                    ))}
                  </optgroup>
                )}
              </>
            ) : (
              availableTopics.map((t) => (
                <option key={t.slug} value={t.slug}>
                  {t.title}
                </option>
              ))
            )}
          </select>

          {selectedLang && (
            <>
              <label htmlFor="chat-history-subtopic-filter" className="workspace-sr-label">
                Filter by subtopic
              </label>
              <select
                id="chat-history-subtopic-filter"
                className="workspace-select chat-history-filter-select"
                value={selectedSubtopicSlug}
                disabled={!parsedTopicSelection.topicSlug || availableSubtopics.length === 0}
                onChange={(e) => setSelectedSubtopicSlug(e.target.value)}
              >
                <option value="">All Subtopics</option>
                {availableSubtopics.map((s) => (
                  <option key={s.slug} value={s.slug}>
                    {s.title}
                  </option>
                ))}
              </select>
            </>
          )}

          {filtersActive && (
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={handleClearFilters}
            >
              Clear
            </button>
          )}
        </div>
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
          onAction={() => void load(search, selectedChatType, selectedLang, selectedTopicSlug, selectedSubtopicSlug)}
        />
      )}

      {!loading && !error && conversations.length === 0 && (
        <StatusState
          variant="empty"
          title={filtersActive ? "No Matching Conversations" : "No Saved Conversations Yet"}
          message={
            filtersActive
              ? "Try clearing filters or using a different search term."
              : "Start a conversation in AI Tutor and it will be saved here automatically."
          }
        />
      )}

      {!loading && !error && conversations.length > 0 && (
        <ul className="chat-history-list">
          {conversations.map((conv) => {
            const isPdf = isPdfLinkedConversation(conv);
            const isActive = initialConversationId === conv.id;
            const pills = buildConversationCurriculumPills(conv);
            const pillDisplay = formatChatHistoryPillsDisplay(pills, 6);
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
                        {pillDisplay.visible.map((pill, idx) => (
                          <span
                            key={`${conv.id}-pill-${idx}`}
                            className={`badge${idx === 2 ? " badge--subtopic" : ""}`}
                          >
                            {pill}
                          </span>
                        ))}
                        {pillDisplay.overflowCount > 0 && (
                          <span
                            className="badge"
                            title={pillDisplay.hidden.join(", ")}
                          >
                            +{pillDisplay.overflowCount} more
                          </span>
                        )}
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
