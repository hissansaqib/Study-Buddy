import { getAiStatusPresentation } from "../../aiStatus.ts";
import { useWorkspace } from "../../workspaceContext.tsx";

export function GlobalAiStatusPill() {
  const { aiStatus, refreshAiStatus, viewport } = useWorkspace();
  const presentation = getAiStatusPresentation(aiStatus, viewport);

  return (
    <section
      className={`workspace-ai-pill${presentation.compact ? " workspace-ai-pill-compact" : ""}`}
      aria-label="Local AI Status"
    >
      <span
        className={`${presentation.badgeClass} workspace-ai-badge`}
        role="status"
        aria-live="polite"
        aria-atomic="true"
        aria-label={presentation.ariaLabel}
        title={presentation.tooltip}
        data-ai-status={aiStatus.kind}
      >
        <span
          className={`workspace-ai-dot workspace-ai-dot-${aiStatus.kind}`}
          aria-hidden="true"
        />
        <span className="workspace-ai-label">{presentation.label}</span>
      </span>

      <button
        type="button"
        className="workspace-mini-btn workspace-ai-refresh-btn"
        onClick={() => void refreshAiStatus()}
        disabled={presentation.actionDisabled}
        aria-label={presentation.actionAriaLabel}
        title={presentation.tooltip}
      >
        {presentation.actionLabel}
      </button>
    </section>
  );
}
