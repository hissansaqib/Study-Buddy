export type Theme = "light" | "dark";
export type ThemePreference = "system" | "light" | "dark";

export const THEME_STORAGE_KEY = "study-buddy-theme";

export function resolveTheme(
  preference: ThemePreference,
  prefersDark: boolean = typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)").matches
    : false
): Theme {
  if (preference === "light" || preference === "dark") {
    return preference;
  }
  return prefersDark ? "dark" : "light";
}

export function getInitialTheme(
  storage: Pick<Storage, "getItem"> | undefined = typeof window !== "undefined" ? window.localStorage : undefined,
  prefersDark: boolean = typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)").matches
    : false
): Theme {
  const saved = storage?.getItem(THEME_STORAGE_KEY);
  if (saved === "light" || saved === "dark") {
    return saved;
  }
  return prefersDark ? "dark" : "light";
}

export function saveTheme(
  theme: Theme,
  storage: Pick<Storage, "setItem"> | undefined = typeof window !== "undefined" ? window.localStorage : undefined
): void {
  storage?.setItem(THEME_STORAGE_KEY, theme);
}
