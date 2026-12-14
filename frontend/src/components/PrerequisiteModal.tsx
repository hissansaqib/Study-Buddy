import { useEffect } from "react";
import type {
  MissingPrerequisiteItem,
  PrerequisiteResolveAction,
  PrerequisiteTargetTopicInfo,
} from "../api/client.ts";

interface PrerequisiteModalProps {
  targetTopic: PrerequisiteTargetTopicInfo;
  missingPrerequisites: MissingPrerequisiteItem[];
  resolving: boolean;
  onSelectAction: (action: PrerequisiteResolveAction) => void;
  onCancel: () => void;
}

export function PrerequisiteModal({
  targetTopic,
  missingPrerequisites,
  resolving,
  onSelectAction,
  onCancel,
}: PrerequisiteModalProps) {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !resolving) {
        onCancel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onCancel, resolving]);

  const missingList =
    missingPrerequisites.map((p) => p.title).join(", ") || "the prerequisite topic(s)";

  return (
    <div
      className="tutor-revision-backdrop"
      role="presentation"
      onClick={() => {
        if (!resolving) onCancel();
      }}
    >
      <div
        className="tutor-revision-modal prereq-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="prereq-modal-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="tutor-revision-header">
          <div className="tutor-revision-title-group">
            <h3 id="prereq-modal-title">Prerequisites Recommended for {targetTopic.title}</h3>
          </div>
          <button
            type="button"
            className="workspace-mini-btn"
            disabled={resolving}
            onClick={onCancel}
            aria-label="Cancel and keep editing message"
          >
            Cancel
          </button>
        </div>

        <div className="tutor-revision-body prereq-modal-body">
          <p className="muted prereq-modal-intro">
            Strengthening these foundational prerequisites helps make {targetTopic.title} click faster.
          </p>

          <ul className="prereq-missing-list" aria-label="Missing prerequisites">
            {missingPrerequisites.map((item) => (
              <li key={item.slug} className="prereq-missing-item">
                <span className="prereq-missing-title">{item.title}</span>
                <span className="badge">{Math.round(item.mastery_percent)}% mastery</span>
              </li>
            ))}
          </ul>

          <div className="prereq-actions-grid" role="group" aria-label="Prerequisite options">
            <button
              type="button"
              className="prereq-action-card"
              disabled={resolving}
              onClick={() => onSelectAction("teach_brief")}
            >
              <strong>Brief Refresher First</strong>
              <span className="muted">
                Quick crash refresher on {missingList} only, then answer your {targetTopic.title}{" "}
                question.
              </span>
            </button>

            <button
              type="button"
              className="prereq-action-card"
              disabled={resolving}
              onClick={() => onSelectAction("teach_detailed")}
            >
              <strong>Learn Prerequisites in Detail</strong>
              <span className="muted">
                Teach {missingList} in detail step-by-step first before moving to{" "}
                {targetTopic.title}.
              </span>
            </button>

            <button
              type="button"
              className="prereq-action-card"
              disabled={resolving}
              onClick={() => onSelectAction("already_know")}
            >
              <strong>I Already Know These</strong>
              <span className="muted">
                Record 15% prior familiarity and continue straight to {targetTopic.title}.
              </span>
            </button>

            <button
              type="button"
              className="prereq-action-card"
              disabled={resolving}
              onClick={() => onSelectAction("skip")}
            >
              <strong>Skip &amp; Continue Anyway</strong>
              <span className="muted">Proceed directly without updating prerequisite progress.</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
