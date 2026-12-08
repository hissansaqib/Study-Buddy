import { useEffect, useState } from "react";
import { fetchTopicReadiness, type TopicReadinessResponse } from "../api/client.ts";
import {
  formatReadinessStateLabel,
  getReadinessBadgeClass,
  getUnmetPrerequisites,
} from "../readinessHelpers.ts";

interface PrerequisiteReadinessBannerProps {
  apiBase: string;
  topicSlug: string | null;
  onReviewPrerequisite?: (topicSlug: string) => void;
  onStartPrerequisiteChat?: (topicSlug: string) => void;
}

export function PrerequisiteReadinessBanner({
  apiBase,
  topicSlug,
  onReviewPrerequisite,
  onStartPrerequisiteChat,
}: PrerequisiteReadinessBannerProps) {
  const [readiness, setReadiness] = useState<TopicReadinessResponse | null>(null);
  const [dismissedSlug, setDismissedSlug] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<boolean>(false);

  useEffect(() => {
    setDismissedSlug(null);
    setExpanded(false);
    if (!topicSlug) {
      setReadiness(null);
      return;
    }
    let cancelled = false;
    void fetchTopicReadiness(topicSlug, apiBase)
      .then((res) => {
        if (!cancelled) setReadiness(res);
      })
      .catch(() => {
        if (!cancelled) setReadiness(null);
      });
    return () => {
      cancelled = true;
    };
  }, [apiBase, topicSlug]);

  if (!readiness || !topicSlug || dismissedSlug === topicSlug) {
    return null;
  }

  const unmet = getUnmetPrerequisites(readiness);
  if (unmet.length === 0) {
    return null;
  }

  return (
    <aside
      className="prereq-readiness-banner"
      aria-label="Prerequisite Readiness"
      role="region"
    >
      <div className="prereq-readiness-top">
        <div className="prereq-readiness-summary">
          <span className={getReadinessBadgeClass(readiness.overall_readiness)}>
            {formatReadinessStateLabel(readiness.overall_readiness)}
          </span>
          <span>{readiness.summary_message}</span>
        </div>
        <div className="prereq-readiness-actions">
          <button
            type="button"
            className="workspace-mini-btn"
            aria-expanded={expanded}
            onClick={() => setExpanded((prev) => !prev)}
          >
            {expanded ? "Hide Details" : `Details (${unmet.length})`}
          </button>
          <button
            type="button"
            className="workspace-mini-btn"
            onClick={() => setDismissedSlug(topicSlug)}
          >
            Proceed Anyway
          </button>
        </div>
      </div>

      {expanded && (
        <ul className="prereq-readiness-list">
          {unmet.map((item) => (
            <li key={item.topic_id} className="prereq-readiness-item">
              <div className="prereq-readiness-item-info">
                <div className="prereq-readiness-item-badges">
                  <span className={getReadinessBadgeClass(item.readiness_state)}>
                    {formatReadinessStateLabel(item.readiness_state)}
                  </span>
                  <span className="badge">{item.strength}</span>
                  {item.is_blocker && <span className="badge badge-danger">Blocker</span>}
                </div>
                <strong>{item.topic_title}</strong>
                <p className="muted prereq-readiness-explanation">{item.explanation}</p>
              </div>
              <div className="prereq-readiness-item-actions">
                {onReviewPrerequisite && (
                  <button
                    type="button"
                    className="workspace-mini-btn"
                    onClick={() => onReviewPrerequisite(item.topic_slug)}
                  >
                    Review Prerequisite
                  </button>
                )}
                {onStartPrerequisiteChat && (
                  <button
                    type="button"
                    className="workspace-primary-btn"
                    onClick={() => onStartPrerequisiteChat(item.topic_slug)}
                  >
                    Study Prerequisite
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
