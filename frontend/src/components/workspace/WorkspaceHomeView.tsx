import type { StudentProfile } from "../../api/client.ts";
import { APP_ROUTES } from "../../routes.ts";
import { useWorkspace } from "../../workspaceContext.tsx";

interface WorkspaceHomeViewProps {
  student: StudentProfile | null;
}

const FEATURED_PATHS = [
  "/tutor",
  "/topics",
  "/coding-lab",
  "/code-library",
  "/cross-language",
  "/revision",
  "/profile",
  "/recommendations",
  "/analytics",
  "/settings",
];

export function WorkspaceHomeView({ student }: WorkspaceHomeViewProps) {
  const { selectedLanguage, navigate } = useWorkspace();
  const featuredRoutes = APP_ROUTES.filter((r) => FEATURED_PATHS.includes(r.path));

  return (
    <section className="workspace-home" aria-label="Workspace Home">
      <div className="panel workspace-home-hero">
        <h2>
          {student ? `Welcome back, ${student.display_name}` : "Study Buddy Learning Workspace"}
        </h2>
        <p className="muted">
          Unified local-first programming workspace. Active language context:{" "}
          <strong>
            {selectedLanguage === "python"
              ? "Python 3.12"
              : selectedLanguage === "cpp"
                ? "C++20"
                : "Language-Neutral"}
          </strong>
          . Choose a module below or from the navigation panel to begin.
        </p>
      </div>

      <div className="workspace-home-grid">
        {featuredRoutes.map((route) => (
          <div key={route.path} className="panel workspace-home-card">
            <div className="workspace-home-card-header">
              <h3>{route.label}</h3>
              {route.routeKind === "compatibility" && (
                <span className="badge">Compatibility</span>
              )}
            </div>
            <p className="muted">{route.description}</p>
            <button
              type="button"
              className="workspace-primary-btn"
              onClick={() => navigate(route.path)}
            >
              Open {route.label}
            </button>
          </div>
        ))}
      </div>
    </section>
  );
}
