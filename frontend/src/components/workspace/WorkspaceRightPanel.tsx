import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
} from "react";
import type { CodingLabHandoff } from "../CodeLibraryPage.tsx";
import { HintPanel } from "../HintPanel.tsx";
import { ProfilePage } from "../ProfilePage.tsx";
import { RevisionPage } from "../RevisionPage.tsx";
import { TempChatPage, type EphemeralMessage } from "../TempChatPage.tsx";
import { useWorkspace } from "../../workspaceContext.tsx";
import {
  resizeRightByKeyboard,
  RIGHT_PANEL_MAX,
  RIGHT_PANEL_MIN,
  RIGHT_PANEL_TABS,
  type RightPanelTab,
} from "../../workspaceLayout.ts";
import { getNextRightTab } from "../../workspaceState.ts";

interface WorkspaceRightPanelProps {
  apiBase: string;
  onOpenInCodingLab: (handoff: CodingLabHandoff) => void;
  rightToggleRef: RefObject<HTMLButtonElement | null>;
}

export function WorkspaceRightPanel({
  apiBase,
  onOpenInCodingLab,
  rightToggleRef,
}: WorkspaceRightPanelProps) {
  const {
    selectedTopicSlug,
    selectedCustomTopicTitle,
    selectedConceptSlug,
    selectedLanguage,
    codingLanguage,
    codingBuffers,
    activeMode,
    rightCollapsed,
    rightWidth,
    activeRightTab,
    mobileRightOpen,
    viewport,
    setRightWidth,
    setRightTab,
    setRightCollapsed,
    setMobileRightOpen,
  } = useWorkspace();

  // Strictly ephemeral in-memory state for Temporary Chat inside the contextual panel.
  // Never written to localStorage, sessionStorage, SQLite, WorkspaceContext, or other APIs.
  const [ephemeralTempMessages, setEphemeralTempMessages] = useState<EphemeralMessage[]>([]);

  const drawerRef = useRef<HTMLElement | null>(null);
  const tabRefs = useRef<Partial<Record<RightPanelTab, HTMLButtonElement | null>>>({});
  const wasMobileOpenRef = useRef<boolean>(false);

  // Move focus into mobile drawer on open; restore focus to toggle button on close.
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

  // Escape dismissal + Tab focus trap for mobile right drawer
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

  const handleTabKeyDown = (e: ReactKeyboardEvent<HTMLButtonElement>) => {
    const nextTab = getNextRightTab(activeRightTab, e.key);
    if (nextTab) {
      e.preventDefault();
      setRightTab(nextTab);
      tabRefs.current[nextTab]?.focus();
    }
  };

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

  const hintLanguage: "python" | "cpp" | "java" =
    selectedLanguage === "cpp" || selectedLanguage === "java" ? selectedLanguage : "python";
  const drawerCode = codingBuffers[codingLanguage] ?? "";

  const activeContent = (
    <div
      id={`right-tabpanel-${activeRightTab}`}
      role="tabpanel"
      aria-labelledby={`right-tab-${activeRightTab}`}
      className="workspace-right-content"
    >
      {activeRightTab === "temp-chat" && (
        <TempChatPage
          apiBase={apiBase}
          contextTopicSlug={selectedTopicSlug}
          contextTopicTitle={selectedCustomTopicTitle}
          contextLanguage={selectedLanguage}
          compact
          ephemeralMessages={ephemeralTempMessages}
          onEphemeralMessagesChange={setEphemeralTempMessages}
        />
      )}
      {activeRightTab === "profile" && (
        <ProfilePage
          apiBase={apiBase}
          contextLanguage={selectedLanguage}
          compact
        />
      )}
      {activeRightTab === "hints" && (
        <HintPanel
          apiBase={apiBase}
          topicSlug={selectedTopicSlug}
          conceptSlug={selectedConceptSlug}
          defaultLanguage={hintLanguage}
          defaultCodeSnippet={drawerCode}
        />
      )}
      {activeRightTab === "revision" && (
        <RevisionPage
          apiBase={apiBase}
          onOpenInCodingLab={onOpenInCodingLab}
          contextTopicSlug={selectedTopicSlug}
          contextLanguage={selectedLanguage}
          compact
        />
      )}
    </div>
  );

  const panelHeaderAndTabs = (
    <>
      <div className="workspace-right-header">
        <div>
          <strong className="workspace-right-title">Contextual Tools</strong>
          <div className="muted workspace-right-context-meta">
            {activeMode ? `Mode: ${activeMode}` : "Workspace"}
            {selectedTopicSlug ? ` · ${selectedTopicSlug}` : ""}
          </div>
        </div>
        <button
          type="button"
          className="workspace-icon-btn"
          aria-label="Close contextual panel"
          onClick={() => (viewport === "mobile" ? setMobileRightOpen(false) : setRightCollapsed(true))}
        >
          Close
        </button>
      </div>

      <div
        role="tablist"
        aria-label="Contextual learning tools"
        className="workspace-right-tabs"
      >
        {RIGHT_PANEL_TABS.map((tab) => {
          const isSelected = activeRightTab === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                tabRefs.current[tab.id] = el;
              }}
              id={`right-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={isSelected}
              aria-controls={`right-tabpanel-${tab.id}`}
              tabIndex={isSelected ? 0 : -1}
              className="workspace-right-tab"
              onClick={() => setRightTab(tab.id)}
              onKeyDown={handleTabKeyDown}
            >
              {tab.shortLabel}
            </button>
          );
        })}
      </div>
    </>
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
          aria-label="Contextual Learning Panel"
        >
          {panelHeaderAndTabs}
          {activeContent}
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
        aria-label="Resize contextual panel"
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
        aria-label="Contextual Learning Panel"
      >
        {panelHeaderAndTabs}
        {activeContent}
      </aside>
    </>
  );
}
