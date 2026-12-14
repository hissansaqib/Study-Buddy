import { useEffect, useRef, type ReactNode } from "react";
import type { BackendState } from "../../healthState.ts";
import type { Theme } from "../../theme.ts";
import { useWorkspace } from "../../workspaceContext.tsx";
import { resolveWorkspaceShortcut } from "../../workspaceLayout.ts";
import { WorkspaceLeftNav } from "./WorkspaceLeftNav.tsx";
import { WorkspaceRightPanel } from "./WorkspaceRightPanel.tsx";
import { WorkspaceTopBar } from "./WorkspaceTopBar.tsx";

interface WorkspaceShellProps {
  apiBase: string;
  theme: Theme;
  onToggleTheme: () => void;
  backend: BackendState;
  onRetryBackend: () => void;
  children: ReactNode;
}

export function WorkspaceShell({
  apiBase,
  theme,
  onToggleTheme,
  backend,
  onRetryBackend,
  children,
}: WorkspaceShellProps) {
  const {
    activeRoute,
    viewport,
    toggleLeftPanel,
    toggleRightPanel,
  } = useWorkspace();

  const navToggleRef = useRef<HTMLButtonElement | null>(null);
  const rightToggleRef = useRef<HTMLButtonElement | null>(null);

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
      if (action === "toggle-left") {
        toggleLeftPanel();
      } else if (action === "toggle-right") {
        toggleRightPanel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggleLeftPanel, toggleRightPanel]);

  return (
    <div className={`workspace-root workspace-viewport-${viewport}`}>
      <a href="#workspace-main" className="skip-link">
        Skip to main workspace
      </a>

      <WorkspaceTopBar
        backend={backend}
        onRetryBackend={onRetryBackend}
        navToggleRef={navToggleRef}
        rightToggleRef={rightToggleRef}
      />

      <div className="workspace-body">
        <WorkspaceLeftNav
          theme={theme}
          onToggleTheme={onToggleTheme}
          navToggleRef={navToggleRef}
        />

        <div className="workspace-center-column">
          <main
            id="workspace-main"
            className={`workspace-center${activeRoute?.path === "/pdfs" ? " workspace-center--pdfs" : ""}`}
            tabIndex={-1}
          >
            {activeRoute && activeRoute.path !== "/analytics" && activeRoute.path !== "/pdfs" && (
              <div className="workspace-center-header">
                <h1 className="workspace-page-title">
                  {activeRoute.navLabel ?? activeRoute.label}
                </h1>
              </div>
            )}

            <div
              className={`workspace-center-body${activeRoute?.path === "/pdfs" ? " workspace-center-body--full" : ""}`}
            >
              {children}
            </div>
          </main>
        </div>

        <WorkspaceRightPanel
          apiBase={apiBase}
          rightToggleRef={rightToggleRef}
        />
      </div>
    </div>
  );
}
