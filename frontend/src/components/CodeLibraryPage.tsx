import { useEffect, useRef, useState } from "react";
import {
  deleteCodeLibraryEntry,
  fetchCodeLibrary,
  type CodeLibraryEntry,
} from "../api/client.ts";
import {
  buildCodeLibraryOpenHandoff,
  formatLibraryLanguageLabel,
  formatLibraryUpdatedDate,
  removeLibraryEntryById,
} from "../codingLabHelpers.ts";
import { StatusState } from "./StatusState.tsx";

export interface CodingLabHandoff {
  entryId?: string | null;
  language_slug: "python" | "cpp" | "java";
  code: string;
  title: string;
}

interface CodeLibraryPageProps {
  apiBase: string;
  onOpenInCodingLab?: (handoff: CodingLabHandoff) => void;
  onOpenCodingLab?: () => void;
}

const LANGUAGE_FILTERS: Array<{ value: string; label: string }> = [
  { value: "", label: "All" },
  { value: "python", label: "Python" },
  { value: "cpp", label: "C++" },
  { value: "java", label: "Java" },
];

export function CodeLibraryPage({
  apiBase,
  onOpenInCodingLab,
  onOpenCodingLab,
}: CodeLibraryPageProps) {
  const [items, setItems] = useState<CodeLibraryEntry[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState<string>("");
  const [languageFilter, setLanguageFilter] = useState<string>("");
  const [previewIds, setPreviewIds] = useState<Record<string, boolean>>({});
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const reqSeqRef = useRef<number>(0);

  const load = async (q = query, lang = languageFilter) => {
    const seq = ++reqSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchCodeLibrary(apiBase, {
        q: q.trim() || undefined,
        language_slug: lang || undefined,
      });
      if (seq === reqSeqRef.current) {
        setItems(res.items);
      }
    } catch (err) {
      if (seq === reqSeqRef.current) {
        setError(err instanceof Error ? err.message : "Failed to load Code Library.");
      }
    } finally {
      if (seq === reqSeqRef.current) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    void load();
  }, [apiBase, query, languageFilter]);

  const togglePreview = (id: string) => {
    setPreviewIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleDelete = async (entry: CodeLibraryEntry) => {
    if (deletingId) return;
    setDeletingId(entry.id);
    setError(null);
    try {
      await deleteCodeLibraryEntry(apiBase, entry.id);
      setItems((prev) => removeLibraryEntryById(prev, entry.id));
      setConfirmDeleteId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete file.");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <section className="code-library-page" aria-label="Personal Code Library">
      <div className="code-library-toolbar">
        <input
          type="search"
          aria-label="Search saved files"
          placeholder="Search saved files..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="code-library-pills" role="group" aria-label="Filter by language">
          {LANGUAGE_FILTERS.map((f) => {
            const active = languageFilter === f.value;
            return (
              <button
                key={f.value || "all"}
                type="button"
                className={`code-library-pill${active ? " is-active" : ""}`}
                aria-pressed={active}
                onClick={() => setLanguageFilter(f.value)}
              >
                {f.label}
              </button>
            );
          })}
        </div>
      </div>

      {error && (
        <div role="alert" className="coding-lab-inline-alert">
          {error}
        </div>
      )}

      {loading ? (
        <StatusState
          variant="loading"
          title="Loading Code Library"
          message="Fetching saved files..."
        />
      ) : items.length === 0 ? (
        <div className="code-library-empty">
          <StatusState
            variant="empty"
            title="No saved files yet"
            message="Save a file from Coding Lab to reopen it here."
            actionLabel={onOpenCodingLab ? "Open Coding Lab" : undefined}
            onAction={onOpenCodingLab}
          />
        </div>
      ) : (
        <div className="code-library-list" role="list">
          {items.map((entry) => {
            const showPreview = Boolean(previewIds[entry.id]);
            const isConfirming = confirmDeleteId === entry.id;
            const isDeleting = deletingId === entry.id;
            return (
              <article key={entry.id} className="code-library-row" role="listitem">
                <div className="code-library-row-main">
                  <div className="code-library-row-info">
                    <strong className="code-library-row-title">{entry.title}</strong>
                    <span className="badge">
                      {formatLibraryLanguageLabel(entry.language_slug)}
                    </span>
                    <span className="code-library-row-date">
                      {formatLibraryUpdatedDate(entry.updated_at)}
                    </span>
                  </div>

                  <div className="code-library-row-actions">
                    <button
                      type="button"
                      className="workspace-mini-btn"
                      aria-expanded={showPreview}
                      onClick={() => togglePreview(entry.id)}
                    >
                      {showPreview ? "Hide Code" : "Preview"}
                    </button>
                    {onOpenInCodingLab && (
                      <button
                        type="button"
                        className="workspace-primary-btn"
                        onClick={() =>
                          onOpenInCodingLab(buildCodeLibraryOpenHandoff(entry))
                        }
                      >
                        Open in Coding Lab
                      </button>
                    )}
                    {isConfirming ? (
                      <>
                        <button
                          type="button"
                          className="workspace-mini-btn"
                          onClick={() => void handleDelete(entry)}
                          disabled={isDeleting}
                        >
                          {isDeleting ? "Deleting..." : "Confirm"}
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
                      <button
                        type="button"
                        className="workspace-mini-btn"
                        onClick={() => setConfirmDeleteId(entry.id)}
                      >
                        Delete
                      </button>
                    )}
                  </div>
                </div>

                {showPreview && (
                  <pre className="code-library-preview">{entry.code}</pre>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
