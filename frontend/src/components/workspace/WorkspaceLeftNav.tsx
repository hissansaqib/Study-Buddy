import {
  useEffect,
  useRef,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
} from "react";
import { PRIMARY_NAV_ROUTES } from "../../routes.ts";
import type { Theme } from "../../theme.ts";
import { useWorkspace } from "../../workspaceContext.tsx";
import {
  LEFT_PANEL_MAX,
  LEFT_PANEL_MIN,
  resizeByKeyboard,
} from "../../workspaceLayout.ts";

interface WorkspaceLeftNavProps {
  theme: Theme;
  onToggleTheme: () => void;
  navToggleRef: RefObject<HTMLButtonElement | null>;
}

export function WorkspaceLeftNav({
  theme,
  onToggleTheme,
  navToggleRef,
}: WorkspaceLeftNavProps) {
  const {
    activeRoute,
    leftCollapsed,
    leftWidth,
    mobileNavOpen,
    viewport,
    navigate,
    setLeftWidth,
    setMobileNavOpen,
  } = useWorkspace();

  const drawerRef = useRef<HTMLElement | null>(null);
  const wasMobileOpenRef = useRef<boolean>(false);

  useEffect(() => {
    if (viewport !== "mobile") {
      wasMobileOpenRef.current = false;
      return;
    }
    if (mobileNavOpen) {
      wasMobileOpenRef.current = true;
      const focusable = drawerRef.current?.querySelector<HTMLElement>(
        "button, a[href], [tabindex]:not([tabindex='-1'])",
      );
      focusable?.focus();
    } else if (wasMobileOpenRef.current) {
      wasMobileOpenRef.current = false;
      navToggleRef.current?.focus();
    }
  }, [mobileNavOpen, viewport, navToggleRef]);

  useEffect(() => {
    if (viewport !== "mobile" || !mobileNavOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setMobileNavOpen(false);
        return;
      }
      if (e.key === "Tab" && drawerRef.current) {
        const focusables = Array.from(
          drawerRef.current.querySelectorAll<HTMLElement>(
            "button:not([disabled]), a[href], [tabindex]:not([tabindex='-1'])",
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
  }, [viewport, mobileNavOpen, setMobileNavOpen]);

  const handleLinkClick = (e: MouseEvent<HTMLAnchorElement>, path: string) => {
    e.preventDefault();
    navigate(path);
  };

  const handleSplitterKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const next = resizeByKeyboard(leftWidth, e.key, e.shiftKey, LEFT_PANEL_MIN, LEFT_PANEL_MAX);
    if (next !== null) {
      e.preventDefault();
      setLeftWidth(next);
    }
  };

  const handleSplitterPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startX = e.clientX;
    const startWidth = leftWidth;
    const onMove = (moveEvt: PointerEvent) => {
      setLeftWidth(startWidth + (moveEvt.clientX - startX));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const navContent = (
    <div className="workspace-left-content">
      <nav aria-label="Primary Navigation" className="workspace-nav">
        <ul className="nav-list">
          {PRIMARY_NAV_ROUTES.map((route) => {
            const isActive = activeRoute?.path === route.path;
            return (
              <li key={route.path}>
                <a
                  href={route.path}
                  className="nav-link"
                  aria-current={isActive ? "page" : undefined}
                  onClick={(e) => handleLinkClick(e, route.path)}
                >
                  <span>{route.navLabel ?? route.label}</span>
                </a>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="workspace-left-footer">
        <a
          href="/settings"
          className="nav-link workspace-left-settings-link"
          aria-current={activeRoute?.path === "/settings" ? "page" : undefined}
          onClick={(e) => handleLinkClick(e, "/settings")}
        >
          <span>Settings</span>
        </a>
        <button
          type="button"
          className="workspace-theme-btn"
          aria-label={`Switch theme to ${theme === "dark" ? "light" : "dark"}`}
          onClick={onToggleTheme}
        >
          {theme === "dark" ? "Dark" : "Light"}
        </button>
      </div>
    </div>
  );

  if (viewport === "mobile") {
    if (!mobileNavOpen) return null;
    return (
      <>
        <div
          className="workspace-mobile-backdrop"
          aria-hidden="true"
          onClick={() => setMobileNavOpen(false)}
        />
        <aside
          ref={drawerRef}
          id="workspace-left-panel"
          className="workspace-mobile-drawer"
          role="dialog"
          aria-modal="true"
          aria-label="Workspace Navigation"
        >
          <div className="workspace-mobile-drawer-header">
            <strong>Navigation</strong>
            <button
              type="button"
              className="workspace-icon-btn"
              aria-label="Close navigation drawer"
              onClick={() => setMobileNavOpen(false)}
            >
              Close
            </button>
          </div>
          {navContent}
        </aside>
      </>
    );
  }

  if (leftCollapsed) {
    return null;
  }

  return (
    <>
      <aside
        id="workspace-left-panel"
        className="workspace-left-panel"
        style={{ width: `${leftWidth}px` }}
        aria-label="Workspace Navigation"
      >
        {navContent}
      </aside>
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize navigation panel"
        aria-valuemin={LEFT_PANEL_MIN}
        aria-valuemax={LEFT_PANEL_MAX}
        aria-valuenow={leftWidth}
        tabIndex={0}
        className="workspace-splitter"
        onKeyDown={handleSplitterKeyDown}
        onPointerDown={handleSplitterPointerDown}
      />
    </>
  );
}
