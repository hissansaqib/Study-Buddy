import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
} from "react";
import {
  fetchCodeLibrary,
  listConversations,
  type CodeLibraryEntry,
  type ConversationResponse,
  type ProgrammingLanguage,
} from "../../api/client.ts";
import { APP_ROUTES, WORKSPACE_NAV_GROUPS } from "../../routes.ts";
import { useWorkspace } from "../../workspaceContext.tsx";
import {
  LEFT_PANEL_MAX,
  LEFT_PANEL_MIN,
  resizeByKeyboard,
} from "../../workspaceLayout.ts";
import {
  buildCodeLibraryHandoff,
  filterCodeLibraryByQuery,
} from "../../workspaceLeftHelpers.ts";
import type { CodingLabHandoff } from "../CodeLibraryPage.tsx";

interface WorkspaceLeftNavProps {
  apiBase: string;
  onOpenInCodingLab: (handoff: CodingLabHandoff) => void;
  navToggleRef: RefObject<HTMLButtonElement | null>;
  quickSearchTrigger: number;
}

export function WorkspaceLeftNav({
  apiBase,
  onOpenInCodingLab,
  navToggleRef,
  quickSearchTrigger,
}: WorkspaceLeftNavProps) {
  const {
    activeRoute,
    selectedConversationId,
    conversationRefreshToken,
    leftCollapsed,
    leftWidth,
    mobileNavOpen,
    viewport,
    navigate,
    setConversationId,
    setTopicSlug,
    setCustomTopicTitle,
    setLeftWidth,
    setMobileNavOpen,
  } = useWorkspace();

  const drawerRef = useRef<HTMLElement | null>(null);
  const convSearchRef = useRef<HTMLInputElement | null>(null);
  const wasMobileOpenRef = useRef<boolean>(false);
  const convReqIdRef = useRef<number>(0);

  // Collapsible Left Panel resource drawers (collapsed by default to avoid unnecessary startup requests)
  const [convsOpen, setConvsOpen] = useState<boolean>(false);
  const [conversations, setConversations] = useState<ConversationResponse[]>([]);
  const [convsLoading, setConvsLoading] = useState<boolean>(false);
  const [convsError, setConvsError] = useState<string | null>(null);
  const [convSearch, setConvSearch] = useState<string>("");
  const [convLangFilter, setConvLangFilter] = useState<"" | ProgrammingLanguage>("");

  const [libOpen, setLibOpen] = useState<boolean>(false);
  const [libEntries, setLibEntries] = useState<CodeLibraryEntry[]>([]);
  const [libLoading, setLibLoading] = useState<boolean>(false);
  const [libError, setLibError] = useState<string | null>(null);
  const [libSearch, setLibSearch] = useState<string>("");

  const loadConversations = useCallback(
    async (queryText: string = convSearch, lang: "" | ProgrammingLanguage = convLangFilter) => {
      const reqId = ++convReqIdRef.current;
      setConvsLoading(true);
      setConvsError(null);
      try {
        const rows = await listConversations(
          {
            ...(queryText.trim() ? { q: queryText.trim() } : {}),
            ...(lang ? { language_slug: lang } : {}),
            limit: 30,
          },
          apiBase,
        );
        if (convReqIdRef.current === reqId) {
          setConversations(rows);
        }
      } catch (err) {
        if (convReqIdRef.current === reqId) {
          setConvsError(err instanceof Error ? err.message : "Failed to load conversations.");
        }
      } finally {
        if (convReqIdRef.current === reqId) {
          setConvsLoading(false);
        }
      }
    },
    [apiBase, convSearch, convLangFilter],
  );

  const loadCodeLibrary = useCallback(async () => {
    setLibLoading(true);
    setLibError(null);
    try {
      const res = await fetchCodeLibrary(apiBase, {});
      setLibEntries(res.items);
    } catch (err) {
      setLibError(err instanceof Error ? err.message : "Failed to load code library.");
    } finally {
      setLibLoading(false);
    }
  }, [apiBase]);

  useEffect(() => {
    if (!convsOpen) return;
    const delayMs = convSearch.trim() ? 250 : 0;
    const timer = window.setTimeout(() => {
      void loadConversations(convSearch, convLangFilter);
    }, delayMs);
    return () => window.clearTimeout(timer);
  }, [convsOpen, convSearch, convLangFilter, conversationRefreshToken, loadConversations]);

  useEffect(() => {
    if (libOpen) {
      void loadCodeLibrary();
    }
  }, [libOpen, loadCodeLibrary]);

  // Respond to Ctrl/Cmd+K quick-search trigger from WorkspaceShell
  useEffect(() => {
    if (quickSearchTrigger === 0) return;
    setConvsOpen(true);
    const timer = window.setTimeout(() => {
      convSearchRef.current?.focus();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [quickSearchTrigger]);

  // Move focus into mobile drawer on open; restore focus to toggle button on close.
  useEffect(() => {
    if (viewport !== "mobile") {
      wasMobileOpenRef.current = false;
      return;
    }
    if (mobileNavOpen) {
      wasMobileOpenRef.current = true;
      const focusable = drawerRef.current?.querySelector<HTMLElement>(
        "button, a[href], input, [tabindex]:not([tabindex='-1'])",
      );
      focusable?.focus();
    } else if (wasMobileOpenRef.current) {
      wasMobileOpenRef.current = false;
      navToggleRef.current?.focus();
    }
  }, [mobileNavOpen, viewport, navToggleRef]);

  // Escape dismissal + focus trap for mobile drawer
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
            "button:not([disabled]), a[href], input:not([disabled]), [tabindex]:not([tabindex='-1'])",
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

  const handleOpenConversation = (conv: ConversationResponse) => {
    setConversationId(conv.id);
    setTopicSlug(conv.topic_slug ?? null);
    setCustomTopicTitle(conv.custom_topic_title ?? null);
    navigate("/chat-history");
  };

  const handleStartNewChat = () => {
    setConversationId(null);
    setCustomTopicTitle(null);
    navigate("/tutor");
    if (viewport === "mobile") {
      setMobileNavOpen(false);
    }
  };

  const handleLoadLibraryEntry = (entry: CodeLibraryEntry) => {
    onOpenInCodingLab(buildCodeLibraryHandoff(entry));
    if (viewport === "mobile") {
      setMobileNavOpen(false);
    }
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

  const filteredLibEntries = filterCodeLibraryByQuery(libEntries, libSearch);

  const navContent = (
    <div className="workspace-left-content">
      <nav aria-label="Primary Navigation" className="workspace-nav">
        {WORKSPACE_NAV_GROUPS.map((group) => {
          const routesInGroup = APP_ROUTES.filter((r) => r.group === group.id);
          if (routesInGroup.length === 0) return null;
          return (
            <div key={group.id} className="workspace-nav-group">
              <div className="workspace-nav-group-title">{group.label}</div>
              <ul className="nav-list">
                {routesInGroup.map((route) => {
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
                        {route.routeKind === "compatibility" && (
                          <span className="nav-route-tag">Compat</span>
                        )}
                      </a>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </nav>

      <div className="workspace-left-resources" aria-label="Workspace Resources">
        <div className="workspace-accordion">
          <button
            type="button"
            className="workspace-accordion-trigger"
            aria-expanded={convsOpen}
            aria-controls="left-conversations-drawer"
            onClick={() => setConvsOpen((prev) => !prev)}
          >
            <span>Saved Conversations</span>
            <span aria-hidden="true">{convsOpen ? "−" : "+"}</span>
          </button>

          {convsOpen && (
            <div id="left-conversations-drawer" className="workspace-accordion-body">
              <div className="workspace-left-search-row">
                <label htmlFor="left-conv-search" className="workspace-sr-label">
                  Search saved conversations
                </label>
                <input
                  ref={convSearchRef}
                  id="left-conv-search"
                  name="left_conv_search"
                  type="search"
                  className="workspace-left-search"
                  placeholder="Search chats (Ctrl+K)..."
                  value={convSearch}
                  onChange={(e) => setConvSearch(e.target.value)}
                />
                <button
                  type="button"
                  className="workspace-mini-btn"
                  aria-label="Refresh saved conversations"
                  onClick={() => void loadConversations(convSearch, convLangFilter)}
                  disabled={convsLoading}
                >
                  ↻
                </button>
              </div>

              <div className="workspace-left-filter-row">
                <label htmlFor="left-conv-lang-filter" className="workspace-sr-label">
                  Filter conversations by language
                </label>
                <select
                  id="left-conv-lang-filter"
                  name="left_conv_lang_filter"
                  className="workspace-select workspace-left-lang-select"
                  value={convLangFilter}
                  onChange={(e) => setConvLangFilter(e.target.value as "" | ProgrammingLanguage)}
                >
                  <option value="">All languages</option>
                  <option value="python">Python 3.12</option>
                  <option value="cpp">C++20</option>
                  <option value="java">Java 25</option>
                </select>
                <button
                  type="button"
                  className="workspace-mini-btn"
                  onClick={handleStartNewChat}
                >
                  + New Chat
                </button>
              </div>

              {convsLoading && <p className="muted workspace-left-status">Loading chats...</p>}
              {convsError && (
                <div role="alert" className="workspace-left-status">
                  <span>{convsError}</span>
                </div>
              )}
              {!convsLoading && !convsError && conversations.length === 0 && (
                <p className="muted workspace-left-status">
                  {convSearch.trim() || convLangFilter
                    ? "No matching conversations."
                    : "No saved conversations yet."}
                </p>
              )}
              {!convsLoading && !convsError && conversations.length > 0 && (
                <ul className="workspace-resource-list">
                  {conversations.slice(0, 20).map((conv) => (
                    <li key={conv.id}>
                      <button
                        type="button"
                        className={`workspace-resource-item${
                          selectedConversationId === conv.id && activeRoute?.path === "/chat-history"
                            ? " active"
                            : ""
                        }`}
                        onClick={() => handleOpenConversation(conv)}
                      >
                        <span className="workspace-resource-title">{conv.title}</span>
                        <span className="workspace-resource-meta">
                          {conv.language_slug === "python"
                            ? "Python"
                            : conv.language_slug === "cpp"
                              ? "C++"
                              : conv.language_slug === "java"
                                ? "Java"
                                : "General"}
                          {conv.topic_id === null ? " · Open" : ""}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>

        <div className="workspace-accordion">
          <button
            type="button"
            className="workspace-accordion-trigger"
            aria-expanded={libOpen}
            aria-controls="left-code-library-drawer"
            onClick={() => setLibOpen((prev) => !prev)}
          >
            <span>Code Library</span>
            <span aria-hidden="true">{libOpen ? "−" : "+"}</span>
          </button>

          {libOpen && (
            <div id="left-code-library-drawer" className="workspace-accordion-body">
              <div className="workspace-left-search-row">
                <label htmlFor="left-codelib-search" className="workspace-sr-label">
                  Search code library snippets
                </label>
                <input
                  id="left-codelib-search"
                  name="left_codelib_search"
                  type="search"
                  className="workspace-left-search"
                  placeholder="Filter snippets..."
                  value={libSearch}
                  onChange={(e) => setLibSearch(e.target.value)}
                />
                <button
                  type="button"
                  className="workspace-mini-btn"
                  aria-label="Refresh code library"
                  onClick={() => void loadCodeLibrary()}
                  disabled={libLoading}
                >
                  ↻
                </button>
              </div>

              {libLoading && <p className="muted workspace-left-status">Loading snippets...</p>}
              {libError && (
                <div role="alert" className="workspace-left-status">
                  <span>{libError}</span>
                </div>
              )}
              {!libLoading && !libError && filteredLibEntries.length === 0 && (
                <p className="muted workspace-left-status">
                  {libEntries.length === 0 ? "No saved code snippets yet." : "No matching snippets."}
                </p>
              )}
              {!libLoading && !libError && filteredLibEntries.length > 0 && (
                <ul className="workspace-resource-list">
                  {filteredLibEntries.slice(0, 15).map((entry) => (
                    <li key={entry.id} className="workspace-codelib-row">
                      <div className="workspace-codelib-meta">
                        <span className="workspace-resource-title">{entry.title}</span>
                        <span className="badge">
                          {entry.language_slug === "cpp"
                            ? "C++"
                            : entry.language_slug === "java"
                              ? "Java"
                              : "Python"}
                        </span>
                      </div>
                      <button
                        type="button"
                        className="workspace-mini-btn"
                        aria-label={`Load ${entry.title} into Coding Drawer`}
                        onClick={() => handleLoadLibraryEntry(entry)}
                      >
                        Load in Editor
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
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
