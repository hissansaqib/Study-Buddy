import { useEffect, useRef, useState, type ReactNode } from "react";
import type { BackendState } from "../../healthState.ts";
import type { Theme } from "../../theme.ts";
import { useWorkspace } from "../../workspaceContext.tsx";
import { resolveWorkspaceShortcut } from "../../workspaceLayout.ts";
import type { CodingLabHandoff } from "../CodeLibraryPage.tsx";
import { WorkspaceCodingDrawer } from "./WorkspaceCodingDrawer.tsx";
import { WorkspaceLeftNav } from "./WorkspaceLeftNav.tsx";
import { WorkspaceRightPanel } from "./WorkspaceRightPanel.tsx";
import { WorkspaceTopBar } from "./WorkspaceTopBar.tsx";

interface WorkspaceShellProps {
  apiBase: string;
  theme: Theme;
  onToggleTheme: () => void;
  backend: BackendState;
  onRetryBackend: () => void;
  handoffCode: CodingLabHandoff | null;
  onConsumeHandoff: () => void;
  onOpenInCodingLab: (handoff: CodingLabHandoff) => void;
  children: ReactNode;
}

export function WorkspaceShell({
  apiBase,
  theme,
  onToggleTheme,
  backend,
  onRetryBackend,
  handoffCode,
  onConsumeHandoff,
  onOpenInCodingLab,
  children,
}: WorkspaceShellProps) {
  const {
    activeRoute,
    selectedLanguage,
    selectedTopicSlug,
    selectedConceptSlug,
    viewport,
    toggleLeftPanel,
    setLeftCollapsed,
    setMobileNavOpen,
    toggleRightPanel,
    toggleCodingDrawer,
  } = useWorkspace();

  const navToggleRef = useRef<HTMLButtonElement | null>(null);
  const rightToggleRef = useRef<HTMLButtonElement | null>(null);
  const codingToggleRef = useRef<HTMLButtonElement | null>(null);
  const [quickSearchTrigger, setQuickSearchTrigger] = useState<number>(0);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const action = resolveWorkspaceShortcut({
        key: e.key,
        ctrlKey: e.ctrlKey,
        metaKey: e.metaKey,
        altKey: e.altKey,
        target: e.target as HTMLElement | null,
      });
      if (!action) return;
      e.preventDefault();
      if (action === "focus-conversation-search") {
        if (viewport === "mobile") {
          setMobileNavOpen(true);
        } else {
          setLeftCollapsed(false);
        }
        setQuickSearchTrigger((n) => n + 1);
      } else if (action === "toggle-left") {
        toggleLeftPanel();
      } else if (action === "toggle-right") {
        toggleRightPanel();
      } else if (action === "toggle-coding-drawer") {
        toggleCodingDrawer();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [viewport, setLeftCollapsed, setMobileNavOpen, toggleLeftPanel, toggleRightPanel, toggleCodingDrawer]);

  return (
    <div className={`workspace-root workspace-viewport-${viewport}`}>
      <a href="#workspace-main" className="skip-link">
        Skip to main workspace
      </a>

      <WorkspaceTopBar
        theme={theme}
        onToggleTheme={onToggleTheme}
        backend={backend}
        onRetryBackend={onRetryBackend}
        navToggleRef={navToggleRef}
        rightToggleRef={rightToggleRef}
        codingToggleRef={codingToggleRef}
      />

      <div className="workspace-body">
        <WorkspaceLeftNav
          apiBase={apiBase}
          onOpenInCodingLab={onOpenInCodingLab}
          navToggleRef={navToggleRef}
          quickSearchTrigger={quickSearchTrigger}
        />

        <div className="workspace-center-column">
          <main id="workspace-main" className="workspace-center" tabIndex={-1}>
            {activeRoute && (
              <div className="workspace-center-header">
                <div>
                  <h1 className="workspace-page-title">
                    {activeRoute.navLabel ?? activeRoute.label}
                  </h1>
                  <p className="muted workspace-page-desc">{activeRoute.description}</p>
                </div>
                <div className="workspace-context-badges">
                  <span className="badge">
                    Language:{" "}
                    {selectedLanguage === "python"
                      ? "Python 3.12"
                      : selectedLanguage === "cpp"
                        ? "C++20"
                        : selectedLanguage === "java"
                          ? "Java 25"
                          : "Language-Neutral"}
                  </span>
                  {selectedTopicSlug && (
                    <span className="badge">Topic: {selectedTopicSlug}</span>
                  )}
                  {selectedConceptSlug && (
                    <span className="badge">Concept: {selectedConceptSlug}</span>
                  )}
                </div>
              </div>
            )}

            <div className="workspace-center-body">{children}</div>
          </main>

          <WorkspaceCodingDrawer
            apiBase={apiBase}
            handoffCode={handoffCode}
            onConsumeHandoff={onConsumeHandoff}
            codingToggleRef={codingToggleRef}
          />
        </div>

        <WorkspaceRightPanel
          apiBase={apiBase}
          onOpenInCodingLab={onOpenInCodingLab}
          rightToggleRef={rightToggleRef}
        />
      </div>
    </div>
  );
}
