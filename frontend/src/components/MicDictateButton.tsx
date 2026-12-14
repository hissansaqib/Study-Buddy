import type { SttHookStatus } from "../useSpeechToText.ts";

interface MicDictateButtonProps {
  status: SttHookStatus;
  disabled?: boolean;
  onToggle: () => void;
}

export function MicDictateButton({
  status,
  disabled = false,
  onToggle,
}: MicDictateButtonProps) {
  const isListening = status === "listening";
  const isLoading = status === "loading_model";
  const isActive = isListening || isLoading;

  const ariaLabel = isLoading
    ? "Loading local speech model, click to cancel"
    : isListening
      ? "Stop voice dictation"
      : "Dictate message with local voice input";

  const title = isLoading
    ? "Loading local speech model... (click to cancel)"
    : isListening
      ? "Listening... Click to stop dictation"
      : "Dictate message (local Whisper)";

  return (
    <button
      type="button"
      className={`mic-dictate-btn${isListening ? " is-listening" : ""}${isLoading ? " is-loading" : ""}`}
      onClick={onToggle}
      disabled={disabled}
      aria-label={ariaLabel}
      aria-pressed={isActive}
      title={title}
    >
      {isLoading ? (
        <>
          <span className="mic-spinner" aria-hidden="true" />
          <span className="mic-btn-label">Loading...</span>
        </>
      ) : isListening ? (
        <>
          <span className="mic-pulse-dot" aria-hidden="true" />
          <svg
            width="14"
            height="14"
            viewBox="0 0 16 16"
            fill="currentColor"
            aria-hidden="true"
          >
            <rect x="3" y="3" width="10" height="10" rx="2" />
          </svg>
          <span className="mic-btn-label">Listening</span>
        </>
      ) : (
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
          <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
          <line x1="12" x2="12" y1="19" y2="22" />
        </svg>
      )}
    </button>
  );
}
