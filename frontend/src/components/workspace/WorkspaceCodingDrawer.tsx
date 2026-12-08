import {
  useEffect,
  useRef,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
} from "react";
import type { CodingLabHandoff } from "../CodeLibraryPage.tsx";
import { CodingLabPage } from "../CodingLabPage.tsx";
import { useWorkspace } from "../../workspaceContext.tsx";
import {
  CODING_DRAWER_MAX_HEIGHT,
  CODING_DRAWER_MIN_HEIGHT,
  resizeVerticalByKeyboard,
} from "../../workspaceLayout.ts";

interface WorkspaceCodingDrawerProps {
  apiBase: string;
  handoffCode: CodingLabHandoff | null;
  onConsumeHandoff: () => void;
  codingToggleRef: RefObject<HTMLButtonElement | null>;
}

export function WorkspaceCodingDrawer({
  apiBase,
  handoffCode,
  onConsumeHandoff,
  codingToggleRef,
}: WorkspaceCodingDrawerProps) {
  const {
    activeMode,
    selectedTopicSlug,
    selectedConversationId,
    codingDrawerOpen,
    codingDrawerHeight,
    codingDrawerMaximized,
    codingLanguage,
    codingBuffers,
    codingStdin,
    codingSaveTitle,
    viewport,
    setCodingDrawerOpen,
    setCodingDrawerHeight,
    toggleCodingDrawerMaximized,
    setCodingLanguage,
    setCodingCode,
    applyCodingHandoff,
    setCodingStdin,
    setCodingSaveTitle,
  } = useWorkspace();

  const wasOpenRef = useRef<boolean>(false);

  // Restore focus to the Top Bar Code toggle button when drawer closes.
  useEffect(() => {
    if (codingDrawerOpen) {
      wasOpenRef.current = true;
    } else if (wasOpenRef.current) {
      wasOpenRef.current = false;
      codingToggleRef.current?.focus();
    }
  }, [codingDrawerOpen, codingToggleRef]);

  // Do not render a duplicate drawer while already on the standalone /coding-lab compatibility view.
  if (!codingDrawerOpen || activeMode === "coding-lab") {
    return null;
  }

  const handleSplitterKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const next = resizeVerticalByKeyboard(
      codingDrawerHeight,
      e.key,
      e.shiftKey,
      CODING_DRAWER_MIN_HEIGHT,
      CODING_DRAWER_MAX_HEIGHT,
    );
    if (next !== null) {
      e.preventDefault();
      setCodingDrawerHeight(next);
    }
  };

  const handleSplitterPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startY = e.clientY;
    const startHeight = codingDrawerHeight;
    const onMove = (moveEvt: PointerEvent) => {
      setCodingDrawerHeight(startHeight - (moveEvt.clientY - startY));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const isOverlayMaximized = codingDrawerMaximized || viewport === "mobile";

  return (
    <section
      id="workspace-coding-drawer"
      aria-label="Coding Lab Drawer"
      className={`workspace-coding-drawer${isOverlayMaximized ? " workspace-coding-drawer-maximized" : ""}`}
      style={isOverlayMaximized ? undefined : { height: `${codingDrawerHeight}px` }}
    >
      {!isOverlayMaximized && (
        <div
          role="separator"
          aria-orientation="horizontal"
          aria-label="Resize coding drawer"
          aria-valuemin={CODING_DRAWER_MIN_HEIGHT}
          aria-valuemax={CODING_DRAWER_MAX_HEIGHT}
          aria-valuenow={codingDrawerHeight}
          tabIndex={0}
          className="workspace-h-splitter"
          onKeyDown={handleSplitterKeyDown}
          onPointerDown={handleSplitterPointerDown}
        />
      )}

      <div className="workspace-coding-drawer-header">
        <div className="workspace-coding-drawer-title-group">
          <strong>Coding Lab</strong>
          <span className="badge">
            {codingLanguage === "cpp"
              ? "C++20"
              : codingLanguage === "java"
                ? "Java 25"
                : "Python 3.12"}
          </span>
          {selectedTopicSlug && <span className="badge">Topic: {selectedTopicSlug}</span>}
        </div>
        <div className="workspace-coding-drawer-controls">
          {viewport !== "mobile" && (
            <button
              type="button"
              className="workspace-icon-btn"
              aria-pressed={codingDrawerMaximized}
              aria-label={codingDrawerMaximized ? "Restore coding drawer height" : "Maximize coding drawer"}
              onClick={toggleCodingDrawerMaximized}
            >
              {codingDrawerMaximized ? "Restore" : "Maximize"}
            </button>
          )}
          <button
            type="button"
            className="workspace-icon-btn"
            aria-label="Close coding drawer"
            onClick={() => setCodingDrawerOpen(false)}
          >
            Close
          </button>
        </div>
      </div>

      <div className="workspace-coding-drawer-body">
        <CodingLabPage
          apiBase={apiBase}
          topicSlug={selectedTopicSlug}
          conversationId={selectedConversationId}
          compact
          showHints={false}
          handoffCode={handoffCode}
          onConsumeHandoff={onConsumeHandoff}
          language={codingLanguage}
          onLanguageChange={setCodingLanguage}
          code={codingBuffers[codingLanguage]}
          onCodeChange={(next, lang) => setCodingCode(lang ?? codingLanguage, next)}
          onApplyHandoff={applyCodingHandoff}
          stdin={codingStdin}
          onStdinChange={setCodingStdin}
          saveTitle={codingSaveTitle}
          onSaveTitleChange={setCodingSaveTitle}
        />
      </div>
    </section>
  );
}
