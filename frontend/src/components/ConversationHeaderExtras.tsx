import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  confirmConversationConcepts,
  generateLecture,
  listLectures,
  renameConversation,
  type ConversationResponse,
  type DifficultyLevel,
  type GeneratedLectureResponse,
} from "../api/client.ts";
import {
  getPendingSuggestedConcepts,
  mergeConfirmedConcepts,
  validateConversationRename,
} from "../openTopicHelpers.ts";
import { classifyTutorError, extractLectureSections, type ClassifiedTutorError } from "../tutorState.ts";
import { StatusState } from "./StatusState.tsx";

interface ConversationHeaderExtrasProps {
  apiBase: string;
  conversation: ConversationResponse;
  difficultyLevel?: DifficultyLevel;
  onConversationUpdated: (updated: ConversationResponse) => void;
  onRefreshList?: () => void;
}

export function ConversationHeaderExtras({
  apiBase,
  conversation,
  difficultyLevel = "beginner",
  onConversationUpdated,
  onRefreshList,
}: ConversationHeaderExtrasProps) {
  const [renaming, setRenaming] = useState<boolean>(false);
  const [renameDraft, setRenameDraft] = useState<string>(conversation.title);
  const [renamePending, setRenamePending] = useState<boolean>(false);
  const [renameError, setRenameError] = useState<string | null>(null);

  const [confirmingSlug, setConfirmingSlug] = useState<string | null>(null);
  const [conceptStatus, setConceptStatus] = useState<string | null>(null);
  const [conceptError, setConceptError] = useState<string | null>(null);

  const [lecturesOpen, setLecturesOpen] = useState<boolean>(false);
  const [lectures, setLectures] = useState<GeneratedLectureResponse[]>([]);
  const [lecturesLoading, setLecturesLoading] = useState<boolean>(false);
  const [lecturePending, setLecturePending] = useState<boolean>(false);
  const [lectureError, setLectureError] = useState<ClassifiedTutorError | null>(null);

  useEffect(() => {
    setRenaming(false);
    setRenameDraft(conversation.title);
    setRenameError(null);
    setConceptStatus(null);
    setConceptError(null);
    setLecturesOpen(false);
    setLectures([]);
    setLectureError(null);
  }, [conversation.id, conversation.title]);

  const loadLinkedLectures = useCallback(async () => {
    setLecturesLoading(true);
    setLectureError(null);
    try {
      const rows = await listLectures({ conversation_id: conversation.id }, apiBase);
      setLectures(rows);
    } catch (err) {
      setLectureError(classifyTutorError(err));
    } finally {
      setLecturesLoading(false);
    }
  }, [apiBase, conversation.id]);

  useEffect(() => {
    if (lecturesOpen) {
      void loadLinkedLectures();
    }
  }, [lecturesOpen, loadLinkedLectures]);

  const handleRenameSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (renamePending) return;
    const errMsg = validateConversationRename(renameDraft);
    if (errMsg) {
      setRenameError(errMsg);
      return;
    }
    setRenamePending(true);
    setRenameError(null);
    try {
      const updated = await renameConversation(conversation.id, renameDraft.trim(), apiBase);
      onConversationUpdated({
        ...updated,
        suggested_concept_slugs: conversation.suggested_concept_slugs ?? [],
      });
      onRefreshList?.();
      setRenaming(false);
    } catch (err) {
      setRenameError(err instanceof Error ? err.message : "Failed to rename conversation.");
    } finally {
      setRenamePending(false);
    }
  };

  const handleConfirmConcept = async (slug: string) => {
    if (confirmingSlug) return;
    setConfirmingSlug(slug);
    setConceptError(null);
    setConceptStatus(null);
    try {
      const nextConfirmed = mergeConfirmedConcepts(
        conversation.confirmed_concept_slugs ?? [],
        slug,
      );
      const updated = await confirmConversationConcepts(conversation.id, nextConfirmed, apiBase);
      onConversationUpdated({
        ...updated,
        suggested_concept_slugs: conversation.suggested_concept_slugs ?? [],
      });
      setConceptStatus(`Confirmed concept "${slug}".`);
    } catch (err) {
      setConceptError(err instanceof Error ? err.message : "Failed to confirm concept.");
    } finally {
      setConfirmingSlug(null);
    }
  };

  const handleGenerateLinkedLecture = async () => {
    if (lecturePending) return;
    setLecturePending(true);
    setLectureError(null);
    setLecturesOpen(true);
    try {
      const created = await generateLecture(
        {
          conversation_id: conversation.id,
          difficulty_level: difficultyLevel,
        },
        apiBase,
      );
      setLectures((prev) => [created, ...prev]);
    } catch (err) {
      setLectureError(classifyTutorError(err));
    } finally {
      setLecturePending(false);
    }
  };

  const confirmedConcepts = conversation.confirmed_concept_slugs ?? [];
  const pendingSuggestions = getPendingSuggestedConcepts(
    conversation.suggested_concept_slugs ?? [],
    confirmedConcepts,
  );
  const customLabels = conversation.custom_concept_labels ?? [];

  return (
    <div className="conv-header-extras">
      <div className="conv-header-title-row">
        {renaming ? (
          <form onSubmit={(e) => void handleRenameSubmit(e)} className="conv-rename-form">
            <label htmlFor={`conv-rename-${conversation.id}`} className="workspace-sr-label">
              Conversation title
            </label>
            <input
              id={`conv-rename-${conversation.id}`}
              name="conversation_title"
              type="text"
              value={renameDraft}
              onChange={(e) => {
                setRenameDraft(e.target.value);
                if (renameError) setRenameError(null);
              }}
              disabled={renamePending}
            />
            <button type="submit" className="workspace-primary-btn" disabled={renamePending}>
              {renamePending ? "Saving..." : "Save"}
            </button>
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={() => {
                setRenaming(false);
                setRenameDraft(conversation.title);
                setRenameError(null);
              }}
              disabled={renamePending}
            >
              Cancel
            </button>
          </form>
        ) : (
          <div className="conv-title-display">
            <h3>{conversation.title}</h3>
            <div className="conv-title-actions">
              <button
                type="button"
                className="workspace-mini-btn"
                onClick={() => {
                  setRenameDraft(conversation.title);
                  setRenaming(true);
                }}
              >
                Rename
              </button>
              <button
                type="button"
                className="workspace-mini-btn"
                aria-expanded={lecturesOpen}
                onClick={() => setLecturesOpen((prev) => !prev)}
              >
                {lecturesOpen ? "Hide Lectures" : "Lectures"}
              </button>
              <button
                type="button"
                className="workspace-mini-btn"
                onClick={() => void handleGenerateLinkedLecture()}
                disabled={lecturePending}
              >
                {lecturePending ? "Generating Lecture..." : "Generate Lecture"}
              </button>
            </div>
          </div>
        )}
        {renameError && (
          <p className="field-error" role="alert">
            {renameError}
          </p>
        )}
      </div>

      <div className="conv-badges-row">
        {conversation.topic_id === null ? (
          <span className="badge">
            Open Topic{conversation.custom_topic_title ? `: ${conversation.custom_topic_title}` : ""}
          </span>
        ) : (
          <span className="badge">
            Topic: {conversation.topic_slug ?? conversation.topic_id}
          </span>
        )}
        {conversation.language_slug && (
          <span className="badge">
            {conversation.language_slug === "python" ? "Python 3.12" : "C++20"}
          </span>
        )}
        {confirmedConcepts.map((slug) => (
          <span key={`confirmed-${slug}`} className="badge badge-ok" title="Student-confirmed concept">
            Confirmed: {slug}
          </span>
        ))}
        {customLabels.slice(0, 3).map((lbl) => (
          <span key={`tag-${lbl}`} className="badge" title="Non-canonical topic tag">
            Tag: {lbl}
          </span>
        ))}
      </div>

      {pendingSuggestions.length > 0 && (
        <div className="conv-suggestions-row" aria-label="Suggested canonical concepts">
          <span className="muted">Suggested concepts (unconfirmed):</span>
          {pendingSuggestions.map((slug) => (
            <span key={slug} className="conv-suggestion-chip">
              <span>{slug}</span>
              <button
                type="button"
                className="workspace-mini-btn"
                onClick={() => void handleConfirmConcept(slug)}
                disabled={confirmingSlug !== null}
                aria-label={`Confirm concept ${slug}`}
              >
                {confirmingSlug === slug ? "Confirming..." : "Confirm"}
              </button>
            </span>
          ))}
        </div>
      )}

      {conceptStatus && (
        <p className="muted" role="status">
          {conceptStatus}
        </p>
      )}
      {conceptError && (
        <p className="field-error" role="alert">
          {conceptError}
        </p>
      )}

      {lecturesOpen && (
        <section className="conv-linked-lectures" aria-label="Conversation Lectures">
          {lecturesLoading && <p className="muted">Loading linked lectures...</p>}
          {lectureError && (
            <StatusState
              variant={lectureError.kind === "offline" || lectureError.kind === "unavailable" ? "offline" : "error"}
              title="Lecture Error"
              message={lectureError.message}
            />
          )}
          {!lecturesLoading && !lectureError && lectures.length === 0 && (
            <p className="muted">
              No lectures linked to this conversation yet. Click &ldquo;Generate Lecture&rdquo; to create one.
            </p>
          )}
          {!lecturesLoading && lectures.length > 0 && (
            <div className="conv-lecture-cards">
              {lectures.map((lec) => {
                const sections = extractLectureSections(lec);
                return (
                  <article key={lec.id} className="tutor-result-card">
                    <div className="tutor-badges">
                      <span className="badge">{lec.difficulty_level}</span>
                      <span className="badge">{lec.provenance.model}</span>
                    </div>
                    {sections.explanation && <p>{sections.explanation}</p>}
                    {sections.examples && (
                      <p>
                        <strong>Examples:</strong> {sections.examples}
                      </p>
                    )}
                    {sections.summary && (
                      <p>
                        <strong>Summary:</strong> {sections.summary}
                      </p>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
