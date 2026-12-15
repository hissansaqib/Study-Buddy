import type { MouseEvent, RefObject } from "react";
import type { BackendState } from "../../healthState.ts";
import { useWorkspace } from "../../workspaceContext.tsx";
import type { WorkspaceLanguage } from "../../workspaceState.ts";
import { BrandLogo } from "../BrandLogo.tsx";
import { GlobalAiStatusPill } from "./GlobalAiStatusPill.tsx";

interface WorkspaceTopBarProps {
  backend: BackendState;
  onRetryBackend: () => void;
  navToggleRef: RefObject<HTMLButtonElement | null>;
  rightToggleRef: RefObject<HTMLButtonElement | null>;
}

export function WorkspaceTopBar({
  backend,
  onRetryBackend,
  navToggleRef,
  rightToggleRef,
}: WorkspaceTopBarProps) {
  const {
    activeRoute,
    selectedLanguage,
    setLanguage,
    leftCollapsed,
    rightCollapsed,
    mobileNavOpen,
    mobileRightOpen,
    viewport,
    toggleLeftPanel,
    toggleRightPanel,
    navigate,
  } = useWorkspace();

  const isLeftExpanded = viewport === "mobile" ? mobileNavOpen : !leftCollapsed;
  const isRightExpanded = viewport === "mobile" ? mobileRightOpen : !rightCollapsed;

  const handleBrandClick = (e: MouseEvent<HTMLAnchorElement>) => {
    e.preventDefault();
    navigate("/");
  };

  return (
    <header className="workspace-topbar" aria-label="Workspace Header">
      <div className="workspace-topbar-left">
        <button
          ref={navToggleRef}
          type="button"
          className="workspace-icon-btn"
          aria-expanded={isLeftExpanded}
          aria-controls="workspace-left-panel"
          aria-label={isLeftExpanded ? "Collapse navigation panel" : "Expand navigation panel"}
          title={viewport === "mobile" ? "Toggle navigation drawer" : "Toggle navigation panel (Ctrl+B)"}
          onClick={toggleLeftPanel}
        >
          {isLeftExpanded ? "<<" : ">>"}
        </button>

        <a href="/" className="workspace-brand" onClick={handleBrandClick}>
          <BrandLogo size="sm" />
          <span>Study Buddy</span>
        </a>

        <span className="workspace-active-title">
          {activeRoute ? (activeRoute.navLabel ?? activeRoute.label) : "Not Found"}
        </span>
      </div>

      <div className="workspace-topbar-right">
        <div className="workspace-lang-control">
          <label htmlFor="workspace-language-select" className="workspace-sr-label">
            Active Language
          </label>
          <select
            id="workspace-language-select"
            name="workspace_language"
            className="workspace-select"
            value={selectedLanguage}
            onChange={(e) => setLanguage(e.target.value as WorkspaceLanguage)}
          >
            <option value="python">Python 3.12</option>
            <option value="cpp">C++20</option>
            <option value="java">Java 25</option>
            <option value="language-neutral">Language-Neutral</option>
          </select>
        </div>

        <GlobalAiStatusPill />

        <section className="workspace-health-pill" aria-label="Backend Health Status">
          {backend.kind === "loading" && <span className="badge">Backend: Checking...</span>}
          {backend.kind === "offline" && (
            <span className="workspace-health-offline">
              <span className="badge badge-danger">Backend Offline</span>
              <button type="button" className="workspace-mini-btn" onClick={onRetryBackend}>
                Retry
              </button>
            </span>
          )}
          {backend.kind === "online" && backend.health && (
            <span
              className={`badge ${backend.health.schema_ready === false ? "badge-warn" : "badge-ok"}`}
              title={
                backend.health.schema_ready === false
                  ? backend.health.status_detail ?? "Database migration required"
                  : `${backend.health.app} (${backend.health.version})`
              }
            >
              {backend.health.schema_ready === false
                ? "Schema Not Ready"
                : `System: ${backend.health.status}`}
            </span>
          )}
        </section>

        <button
          ref={rightToggleRef}
          type="button"
          className={`workspace-icon-btn${isRightExpanded ? " workspace-icon-btn-active" : ""}`}
          aria-expanded={isRightExpanded}
          aria-controls="workspace-right-panel"
          aria-label={isRightExpanded ? "Close Temporary Chat" : "Open Temporary Chat"}
          title={viewport === "mobile" ? "Toggle Temporary Chat" : "Toggle Temporary Chat (Ctrl+.)"}
          onClick={toggleRightPanel}
        >
          Temp Chat
        </button>
      </div>
    </header>
  );
}
