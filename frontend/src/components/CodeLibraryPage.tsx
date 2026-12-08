import { useEffect, useRef, useState } from "react";
import {
  createCodeLibraryEntry,
  deleteCodeLibraryEntry,
  fetchCodeLibrary,
  updateCodeLibraryEntry,
  type CodeLibraryEntry,
} from "../api/client.ts";
import { CodeMirrorEditor } from "./CodeMirrorEditor.tsx";
import { StatusState } from "./StatusState.tsx";

export interface CodingLabHandoff {
  language_slug: "python" | "cpp" | "java";
  code: string;
  title: string;
}

interface CodeLibraryPageProps {
  apiBase: string;
  onOpenInCodingLab?: (handoff: CodingLabHandoff) => void;
}

export function CodeLibraryPage({ apiBase, onOpenInCodingLab }: CodeLibraryPageProps) {
  const [items, setItems] = useState<CodeLibraryEntry[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const [query, setQuery] = useState<string>("");
  const [languageFilter, setLanguageFilter] = useState<string>("");
  const [tagFilter, setTagFilter] = useState<string>("");

  const [editingId, setEditingId] = useState<string | null>(null);
  const [title, setTitle] = useState<string>("");
  const [description, setDescription] = useState<string>("");
  const [languageSlug, setLanguageSlug] = useState<"python" | "cpp" | "java">("python");
  const [tagsInput, setTagsInput] = useState<string>("");
  const [code, setCode] = useState<string>("");
  const [saving, setSaving] = useState<boolean>(false);

  const reqSeqRef = useRef<number>(0);

  const load = async (q = query, lang = languageFilter, tag = tagFilter) => {
    const seq = ++reqSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchCodeLibrary(apiBase, {
        q: q.trim() || undefined,
        language_slug: lang || undefined,
        tag: tag.trim() || undefined,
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
  }, [apiBase, query, languageFilter, tagFilter]);

  const resetForm = () => {
    setEditingId(null);
    setTitle("");
    setDescription("");
    setLanguageSlug("python");
    setTagsInput("");
    setCode("");
  };

  const startEdit = (entry: CodeLibraryEntry) => {
    setEditingId(entry.id);
    setTitle(entry.title);
    setDescription(entry.description);
    setLanguageSlug(entry.language_slug);
    setTagsInput(entry.tags.join(", "));
    setCode(entry.code);
    setStatusMessage(null);
    setError(null);
  };

  const handleSave = async () => {
    if (saving) return;
    if (!title.trim() || !code.trim()) {
      setError("Title and source code are required.");
      return;
    }
    setSaving(true);
    setError(null);
    setStatusMessage(null);
    const tags = tagsInput
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);
    try {
      if (editingId) {
        await updateCodeLibraryEntry(apiBase, editingId, {
          title: title.trim(),
          description: description.trim(),
          language_slug: languageSlug,
          code,
          tags,
        });
        setStatusMessage("Code entry updated.");
      } else {
        await createCodeLibraryEntry(apiBase, {
          title: title.trim(),
          description: description.trim(),
          language_slug: languageSlug,
          code,
          tags,
        });
        setStatusMessage("Code entry saved.");
      }
      resetForm();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save code entry.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (entry: CodeLibraryEntry) => {
    setError(null);
    setStatusMessage(null);
    try {
      await deleteCodeLibraryEntry(apiBase, entry.id);
      if (editingId === entry.id) resetForm();
      setStatusMessage(`Deleted "${entry.title}".`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete code entry.");
    }
  };

  return (
    <section className="page-section" aria-label="Personal Code Library">
      <div style={{ marginBottom: "1rem" }}>
        <h2 style={{ margin: 0 }}>Personal Code Library</h2>
        <p style={{ margin: "0.25rem 0 0", opacity: 0.8 }}>
          Save, organize, and reopen your Python and C++ programs.
        </p>
      </div>

      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginBottom: "1rem" }}>
        <input
          type="search"
          aria-label="Search saved code"
          placeholder="Search title, description, or tags..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <select
          aria-label="Filter by language"
          value={languageFilter}
          onChange={(e) => setLanguageFilter(e.target.value)}
        >
          <option value="">All languages</option>
          <option value="python">Python</option>
          <option value="cpp">C++</option>
            <option value="java">Java</option>
        </select>
        <input
          type="text"
          aria-label="Filter by tag"
          placeholder="Tag filter..."
          value={tagFilter}
          onChange={(e) => setTagFilter(e.target.value)}
        />
      </div>

      {error && (
        <div role="alert" style={{ padding: "0.75rem", marginBottom: "1rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          {error}
        </div>
      )}
      {statusMessage && (
        <div role="status" style={{ padding: "0.75rem", marginBottom: "1rem", border: "1px solid currentColor", borderRadius: "6px" }}>
          {statusMessage}
        </div>
      )}

      <div style={{ border: "1px solid var(--border-color, #ccc)", borderRadius: "8px", padding: "1rem", marginBottom: "1.25rem" }}>
        <h3 style={{ marginTop: 0 }}>{editingId ? "Edit Saved Entry" : "Save New Code Entry"}</h3>
        <div style={{ display: "grid", gap: "0.5rem", marginBottom: "0.75rem" }}>
          <input
            type="text"
            aria-label="Entry title"
            placeholder="Title (required)"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            disabled={saving}
          />
          <input
            type="text"
            aria-label="Entry description"
            placeholder="Description (optional)"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            disabled={saving}
          />
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <select
              aria-label="Entry language"
              value={languageSlug}
              onChange={(e) => setLanguageSlug(e.target.value as "python" | "cpp" | "java")}
              disabled={saving}
            >
              <option value="python">Python</option>
              <option value="cpp">C++</option>
            <option value="java">Java</option>
            </select>
            <input
              type="text"
              aria-label="Entry tags"
              placeholder="Tags (comma-separated)"
              value={tagsInput}
              onChange={(e) => setTagsInput(e.target.value)}
              disabled={saving}
            />
          </div>
          <CodeMirrorEditor value={code} language={languageSlug} onChange={setCode} disabled={saving} />
        </div>
        <div style={{ display: "flex", gap: "0.5rem" }}>
          <button type="button" onClick={() => void handleSave()} disabled={saving}>
            {saving ? "Saving..." : editingId ? "Update Entry" : "Save Entry"}
          </button>
          {editingId && (
            <button type="button" onClick={resetForm} disabled={saving}>
              Cancel
            </button>
          )}
        </div>
      </div>

      {loading ? (
        <StatusState variant="loading" title="Loading Code Library" message="Fetching saved programs..." />
      ) : items.length === 0 ? (
        <StatusState
          variant="empty"
          title="No saved code entries"
          message="Save a snippet above or from Coding Lab to build your personal library."
        />
      ) : (
        <div style={{ display: "grid", gap: "0.75rem" }}>
          {items.map((entry) => (
            <article
              key={entry.id}
              style={{
                border: "1px solid var(--border-color, #ccc)",
                borderRadius: "8px",
                padding: "1rem",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", flexWrap: "wrap" }}>
                <strong>{entry.title}</strong>
                <span>
                  {entry.language_slug === "cpp"
                    ? "C++"
                    : entry.language_slug === "java"
                      ? "Java"
                      : "Python"}
                </span>
              </div>
              {entry.description && <p style={{ margin: "0.35rem 0" }}>{entry.description}</p>}
              {entry.tags.length > 0 && (
                <div style={{ fontSize: "0.85rem", opacity: 0.8, marginBottom: "0.5rem" }}>
                  Tags: {entry.tags.join(", ")}
                </div>
              )}
              <pre style={{ margin: "0.5rem 0", padding: "0.5rem", borderRadius: "4px", overflowX: "auto", border: "1px dashed var(--border-color, #999)" }}>
                {entry.code}
              </pre>
              <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginTop: "0.5rem" }}>
                {onOpenInCodingLab && (
                  <button
                    type="button"
                    onClick={() =>
                      onOpenInCodingLab({
                        language_slug: entry.language_slug,
                        code: entry.code,
                        title: entry.title,
                      })
                    }
                  >
                    Open in Coding Lab
                  </button>
                )}
                <button type="button" onClick={() => startEdit(entry)}>
                  Edit
                </button>
                <button type="button" onClick={() => void handleDelete(entry)}>
                  Delete
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
