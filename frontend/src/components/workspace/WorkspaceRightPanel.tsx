import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
} from "react";
import { TempChatPage, type EphemeralMessage } from "../TempChatPage.tsx";
import { useWorkspace } from "../../workspaceContext.tsx";
import {
  resizeRightByKeyboard,
  RIGHT_PANEL_MAX,
  RIGHT_PANEL_MIN,
} from "../../workspaceLayout.ts";

interface WorkspaceRightPanelProps {
  apiBase: string;
  rightToggleRef: RefObject<HTMLButtonElement | null>;
}

export function WorkspaceRightPanel({
  apiBase,
  rightToggleRef,
}: WorkspaceRightPanelProps) {
  const {
    selectedTopicSlug,
    selectedCustomTopicTitle,
    selectedLanguage,
    rightCollapsed,
    rightWidth,
    mobileRightOpen,
    viewport,
    setRightWidth,
    setRightCollapsed,
    setMobileRightOpen,
  } = useWorkspace();

  // Strictly ephemeral in-memory state for Temporary Chat inside the right panel.
  // Never written to localStorage, sessionStorage, SQLite, WorkspaceContext, or other APIs.
  const [ephemeralTempMessages, setEphemeralTempMessages] = useState<EphemeralMessage[]>([]);

  const drawerRef = useRef<HTMLElement | null>(null);
  const wasMobileOpenRef = useRef<boolean>(false);

  useEffect(() => {
    if (viewport !== "mobile") {
      wasMobileOpenRef.current = false;
      return;
    }
    if (mobileRightOpen) {
      wasMobileOpenRef.current = true;
      const focusable = drawerRef.current?.querySelector<HTMLElement>(
        "button:not([disabled]), a[href], input, select, textarea, [tabindex]:not([tabindex='-1'])",
      );
      focusable?.focus();
    } else if (wasMobileOpenRef.current) {
      wasMobileOpenRef.current = false;
      rightToggleRef.current?.focus();
    }
  }, [mobileRightOpen, viewport, rightToggleRef]);

  useEffect(() => {
    if (viewport !== "mobile" || !mobileRightOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setMobileRightOpen(false);
        return;
      }
      if (e.key === "Tab" && drawerRef.current) {
        const focusables = Array.from(
          drawerRef.current.querySelectorAll<HTMLElement>(
            "button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])",
          ),
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [viewport, mobileRightOpen, setMobileRightOpen]);

  const handleSplitterKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const next = resizeRightByKeyboard(rightWidth, e.key, e.shiftKey, RIGHT_PANEL_MIN, RIGHT_PANEL_MAX);
    if (next !== null) {
      e.preventDefault();
      setRightWidth(next);
    }
  };

  const handleSplitterPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startX = e.clientX;
    const startWidth = rightWidth;
    const onMove = (moveEvt: PointerEvent) => {
      setRightWidth(startWidth - (moveEvt.clientX - startX));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const panelHeader = (
    <div className="workspace-right-header">
      <div>
        <strong className="workspace-right-title">Temporary Chat</strong>
        <div className="muted workspace-right-context-meta">
          Ephemeral · Not saved
        </div>
      </div>
      <button
        type="button"
        className="workspace-icon-btn"
        aria-label="Close Temporary Chat"
        onClick={() => (viewport === "mobile" ? setMobileRightOpen(false) : setRightCollapsed(true))}
      >
        Close
      </button>
    </div>
  );

  const panelContent = (
    <div className="workspace-right-content">
      <TempChatPage
        apiBase={apiBase}
        contextTopicSlug={selectedTopicSlug}
        contextTopicTitle={selectedCustomTopicTitle}
        contextLanguage={selectedLanguage}
        compact
        ephemeralMessages={ephemeralTempMessages}
        onEphemeralMessagesChange={setEphemeralTempMessages}
      />
    </div>
  );

  if (viewport === "mobile") {
    if (!mobileRightOpen) return null;
    return (
      <>
        <div
          className="workspace-mobile-backdrop"
          aria-hidden="true"
          onClick={() => setMobileRightOpen(false)}
        />
        <aside
          ref={drawerRef}
          id="workspace-right-panel"
          className="workspace-mobile-drawer workspace-mobile-drawer-right"
          role="dialog"
          aria-modal="true"
          aria-label="Temporary Chat Panel"
        >
          {panelHeader}
          {panelContent}
        </aside>
      </>
    );
  }

  if (rightCollapsed) {
    return null;
  }

  return (
    <>
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize Temporary Chat panel"
        aria-valuemin={RIGHT_PANEL_MIN}
        aria-valuemax={RIGHT_PANEL_MAX}
        aria-valuenow={rightWidth}
        tabIndex={0}
        className="workspace-splitter"
        onKeyDown={handleSplitterKeyDown}
        onPointerDown={handleSplitterPointerDown}
      />
      <aside
        id="workspace-right-panel"
        className="workspace-right-panel"
        style={{ width: `${rightWidth}px` }}
        aria-label="Temporary Chat Panel"
      >
        {panelHeader}
        {panelContent}
      </aside>
    </>
  );
}
