import { useEffect, useState } from "react";
import {
  fetchCrossLanguageTransfer,
  type CrossLanguageSlug,
  type CrossLanguageTransferResponse,
} from "../api/client.ts";
import { getEligibleTransferItems } from "../readinessHelpers.ts";

interface CrossLanguageTransferCardProps {
  apiBase: string;
  targetLanguage: CrossLanguageSlug | null;
  topicSlug: string | null;
  onOpenCrossLanguage?: () => void;
}

export function CrossLanguageTransferCard({
  apiBase,
  targetLanguage,
  topicSlug,
  onOpenCrossLanguage,
}: CrossLanguageTransferCardProps) {
  const [transfer, setTransfer] = useState<CrossLanguageTransferResponse | null>(null);
  const [showDiffs, setShowDiffs] = useState<boolean>(false);

  useEffect(() => {
    setShowDiffs(false);
    if (!targetLanguage || !topicSlug) {
      setTransfer(null);
      return;
    }
    let cancelled = false;
    void fetchCrossLanguageTransfer(
      { target_language: targetLanguage, topic_slug: topicSlug },
      apiBase,
    )
      .then((res) => {
        if (!cancelled) setTransfer(res);
      })
      .catch(() => {
        if (!cancelled) setTransfer(null);
      });
    return () => {
      cancelled = true;
    };
  }, [apiBase, targetLanguage, topicSlug]);

  const eligible = getEligibleTransferItems(transfer);
  if (!transfer || eligible.length === 0) {
    return null;
  }

  return (
    <aside className="transfer-context-card" aria-label="Cross-Language Knowledge Transfer">
      <div className="transfer-context-header">
        <div>
          <span className="badge badge-ok">
            Transfer from {transfer.source_language.toUpperCase()} → {transfer.target_language.toUpperCase()}
          </span>
          <strong style={{ marginLeft: "0.5rem" }}>
            {eligible.map((item) => item.concept_title).join(", ")}
          </strong>
        </div>
        <div className="transfer-context-actions">
          <button
            type="button"
            className="workspace-mini-btn"
            aria-expanded={showDiffs}
            onClick={() => setShowDiffs((prev) => !prev)}
          >
            {showDiffs ? "Hide Differences" : "Key Differences"}
          </button>
          {onOpenCrossLanguage && (
            <button
              type="button"
              className="workspace-mini-btn"
              onClick={onOpenCrossLanguage}
            >
              Compare Side-by-Side
            </button>
          )}
        </div>
      </div>

      {eligible.map((item) => (
        <div key={item.concept_slug} className="transfer-context-item">
          <p className="transfer-context-line">
            <strong>Already understood:</strong> {item.already_understood_summary}
          </p>
          <p className="transfer-context-line muted">
            <strong>Practice focus in {item.target_language.toUpperCase()}:</strong>{" "}
            {item.target_practice_focus}
          </p>
          {showDiffs && item.key_differences.length > 0 && (
            <ul className="transfer-context-diffs">
              {item.key_differences.map((diff, idx) => (
                <li key={idx}>{diff}</li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </aside>
  );
}
