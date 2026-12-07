import { useEffect, useRef, type ReactNode } from "react";
import type { BackendState } from "../../healthState.ts";
import type { Theme } from "../../theme.ts";
import { useWorkspace } from "../../workspaceContext.tsx";
import { isTextInputTarget } from "../../workspaceLayout.ts";
import { WorkspaceLeftNav } from "./WorkspaceLeftNav.tsx";
import { WorkspaceTopBar } from "./WorkspaceTopBar.tsx";

interface WorkspaceShellProps {
  theme: Theme;
  onToggleTheme: () => void;
  backend: BackendState;
  onRetryBackend: () => void;
  rightPanel?: ReactNode;
  children: ReactNode;
}

export function WorkspaceShell({
  theme,
  onToggleTheme,
  backend,
  onRetryBackend,
  rightPanel,
  children,
}: WorkspaceShellProps) {
  const {
    activeRoute,
    selectedLanguage,
    selectedTopicSlug,
    viewport,
    toggleLeftPanel,
  } = useWorkspace();

  const navToggleRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
      if (e.key.toLowerCase() !== "b") return;
      if (isTextInputTarget(e.target as HTMLElement | null)) return;
      e.preventDefault();
      toggleLeftPanel();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggleLeftPanel]);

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
      />

      <div className="workspace-body">
        <WorkspaceLeftNav navToggleRef={navToggleRef} />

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
                      : "Language-Neutral"}
                </span>
                {selectedTopicSlug && (
                  <span className="badge">Topic: {selectedTopicSlug}</span>
                )}
              </div>
            </div>
          )}

          <div className="workspace-center-body">{children}</div>
        </main>

        {rightPanel ? (
          <aside className="workspace-right-slot" aria-label="Contextual Workspace Panel">
            {rightPanel}
          </aside>
        ) : null}
      </div>
    </div>
  );
}
