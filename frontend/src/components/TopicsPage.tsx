import { useEffect, useState } from "react";
import {
  getCurriculumTopicDetail,
  listCurriculumLanguages,
  listCurriculumSubjects,
  listCurriculumTopics,
  type LanguageSummary,
  type SubjectSummary,
  type TopicDetail,
  type TopicSummary,
} from "../api/client.ts";
import { StatusState } from "./StatusState.tsx";

interface TopicsPageProps {
  apiBase: string;
  topicSlug: string | null;
  preferredLanguage: string;
  onNavigateTopic: (slug: string | null) => void;
}

function renderContentBody(contentType: string, body: Record<string, unknown>) {
  if (contentType === "code_demonstration" || contentType === "syntax_reference") {
    return (
      <div>
        {typeof body.code === "string" && (
          <pre className="code-block"><code>{body.code}</code></pre>
        )}
        {typeof body.expected_output === "string" && (
          <p className="muted"><strong>Expected output:</strong> <code>{body.expected_output}</code></p>
        )}
      </div>
    );
  }
  if (contentType === "common_mistake") {
    return (
      <div>
        {typeof body.mistake === "string" && <p><strong>Common mistake:</strong> <code>{body.mistake}</code></p>}
        {typeof body.correction === "string" && <p><strong>Correction:</strong> <code>{body.correction}</code></p>}
      </div>
    );
  }
  if (contentType === "question_item") {
    return (
      <div>
        {typeof body.prompt === "string" && <p>{body.prompt}</p>}
        {typeof body.answer === "string" && <p className="muted"><strong>Reference answer:</strong> {body.answer}</p>}
      </div>
    );
  }
  const text =
    (typeof body.markdown === "string" && body.markdown) ||
    (typeof body.summary === "string" && body.summary) ||
    JSON.stringify(body);
  return <p>{text}</p>;
}

export function TopicsPage({
  apiBase,
  topicSlug,
  preferredLanguage,
  onNavigateTopic,
}: TopicsPageProps) {
  const [subjects, setSubjects] = useState<SubjectSummary[]>([]);
  const [languages, setLanguages] = useState<LanguageSummary[]>([]);
  const [selectedLang, setSelectedLang] = useState<string>(preferredLanguage || "python");
  const [topics, setTopics] = useState<TopicSummary[]>([]);
  const [detail, setDetail] = useState<TopicDetail | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function loadMeta() {
      try {
        const [subs, langs] = await Promise.all([
          listCurriculumSubjects(apiBase),
          listCurriculumLanguages(apiBase),
        ]);
        if (!cancelled) {
          setSubjects(subs);
          setLanguages(langs);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load curriculum.");
      }
    }
    loadMeta();
    return () => { cancelled = true; };
  }, [apiBase]);

  useEffect(() => {
    let cancelled = false;
    async function loadView() {
      setLoading(true);
      setError(null);
      try {
        if (topicSlug) {
          const d = await getCurriculumTopicDetail(topicSlug, apiBase);
          if (!cancelled) setDetail(d);
        } else {
          setDetail(null);
          const subjectSlug = subjects[0]?.slug;
          const list = await listCurriculumTopics(
            { subjectSlug, languageSlug: selectedLang },
            apiBase,
          );
          if (!cancelled) setTopics(list);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load topics.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    loadView();
    return () => { cancelled = true; };
  }, [apiBase, topicSlug, selectedLang, subjects]);

  if (loading) {
    return <StatusState variant="loading" title="Loading curriculum" message="Fetching topics and published content..." />;
  }

  if (error) {
    return <StatusState variant="error" title="Curriculum unavailable" message={error} />;
  }

  if (topicSlug && detail) {
    return (
      <section className="card">
        <button type="button" className="btn-secondary" onClick={() => onNavigateTopic(null)}>
          ← Back to Topics
        </button>
        <h2>{detail.title}</h2>
        <p className="muted">
          Difficulty: <strong>{detail.difficulty_level}</strong> · Scope:{" "}
          <strong>{detail.language_slug ?? "language-neutral"}</strong> · Order: #{detail.sort_order}
        </p>
        <p>{detail.description}</p>

        {detail.prerequisites.length > 0 && (
          <div className="section-block">
            <h3>Prerequisites</h3>
            <ul>
              {detail.prerequisites.map((p) => (
                <li key={p.topic_slug}>
                  <button type="button" className="link-btn" onClick={() => onNavigateTopic(p.topic_slug)}>
                    {p.topic_title}
                  </button>{" "}
                  ({p.strength})
                </li>
              ))}
            </ul>
          </div>
        )}

        {detail.subtopics.length > 0 && (
          <div className="section-block">
            <h3>Subtopics</h3>
            <ol>
              {detail.subtopics.map((s) => (
                <li key={s.id}>{s.title}</li>
              ))}
            </ol>
          </div>
        )}

        {detail.concepts.length > 0 && (
          <div className="section-block">
            <h3>Shared Concepts</h3>
            <ul>
              {detail.concepts.map((c) => (
                <li key={c.id}><strong>{c.title}</strong> — {c.description}</li>
              ))}
            </ul>
          </div>
        )}

        {detail.learning_objectives.length > 0 && (
          <div className="section-block">
            <h3>Learning Objectives</h3>
            <ul>
              {detail.learning_objectives.map((o) => (
                <li key={o.id}>[{o.objective_kind}] {o.title}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="section-block">
          <h3>Published Learning Content</h3>
          {detail.content_items.length === 0 ? (
            <StatusState
              variant="empty"
              title="No published content yet"
              message="This topic does not have published canonical content yet."
            />
          ) : (
            detail.content_items.map((item) => (
              <article key={item.id} className="content-card">
                <header>
                  <span className="badge">{item.content_type}</span>{" "}
                  {item.language_slug && <span className="badge">{item.language_slug}</span>}{" "}
                  <strong>{item.title}</strong>
                </header>
                {renderContentBody(item.content_type, item.body)}
              </article>
            ))
          )}
        </div>
      </section>
    );
  }

  return (
    <section className="card">
      <div className="topics-header">
        <div>
          <h2>{subjects[0]?.title ?? "Learning Topics"}</h2>
          <p className="muted">{subjects[0]?.description ?? "Browse curriculum topics and language-neutral foundations."}</p>
        </div>
        <div className="lang-selector" role="group" aria-label="Programming language">
          {languages.map((lang) => (
            <button
              key={lang.slug}
              type="button"
              className={selectedLang === lang.slug ? "btn-primary" : "btn-secondary"}
              onClick={() => setSelectedLang(lang.slug)}
            >
              {lang.name}
            </button>
          ))}
        </div>
      </div>

      {topics.length === 0 ? (
        <StatusState variant="empty" title="No topics found" message="No active topics match this selection." />
      ) : (
        <div className="topics-grid">
          {topics.map((t) => (
            <article key={t.id} className="topic-card">
              <h3>
                <button type="button" className="link-btn" onClick={() => onNavigateTopic(t.slug)}>
                  {t.title}
                </button>
              </h3>
              <p>{t.description}</p>
              <p className="muted">
                {t.difficulty_level} · {t.language_slug ?? "language-neutral"} · Order #{t.sort_order} ·{" "}
                {t.subtopic_count} subtopics · {t.prerequisite_count} prerequisites
              </p>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
