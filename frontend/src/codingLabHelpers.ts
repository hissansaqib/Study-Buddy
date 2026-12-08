import type { Extension } from "@codemirror/state";
import { EditorView, highlightActiveLine, highlightActiveLineGutter, keymap, lineNumbers, type KeyBinding } from "@codemirror/view";
import { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
import { HighlightStyle, bracketMatching, foldGutter, indentOnInput, indentUnit, syntaxHighlighting } from "@codemirror/language";
import { autocompletion, closeBrackets, closeBracketsKeymap } from "@codemirror/autocomplete";
import { python } from "@codemirror/lang-python";
import { cpp } from "@codemirror/lang-cpp";
import { java } from "@codemirror/lang-java";
import { oneDark } from "@codemirror/theme-one-dark";
import { tags as t } from "@lezer/highlight";
import type { CodeLibraryEntry, CodingLabStatusResponse } from "./api/client.ts";
import type { Theme } from "./theme.ts";
import { CODING_STARTER_CODE, type CodingLanguage, type CodingLanguageMeta } from "./workspaceState.ts";
import type { CodingLabHandoff } from "./components/CodeLibraryPage.tsx";

export const VSCODE_LIGHT_HIGHLIGHT_STYLE = HighlightStyle.define([
  { tag: t.keyword, color: "#0000ff" },
  { tag: [t.controlKeyword, t.moduleKeyword], color: "#af00db" },
  { tag: [t.name, t.deleted, t.character, t.macroName], color: "#001080" },
  { tag: [t.propertyName], color: "#001080" },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: "#795e26" },
  { tag: [t.labelName], color: "#000000" },
  { tag: [t.color, t.constant(t.name), t.standard(t.name)], color: "#0070c1" },
  { tag: [t.definition(t.name), t.separator], color: "#001080" },
  { tag: [t.typeName, t.className, t.changed, t.annotation, t.modifier, t.self, t.namespace], color: "#267f99" },
  { tag: [t.number, t.bool, t.null], color: "#098658" },
  { tag: [t.operator, t.operatorKeyword], color: "#000000" },
  { tag: [t.url, t.escape, t.regexp, t.link, t.special(t.string)], color: "#811f3f" },
  { tag: [t.meta, t.comment], color: "#008000", fontStyle: "italic" },
  { tag: t.string, color: "#a31515" },
  { tag: t.strong, fontWeight: "bold" },
  { tag: t.emphasis, fontStyle: "italic" },
  { tag: t.invalid, color: "#cd3131" },
]);

export const VSCODE_LIGHT_THEME = EditorView.theme(
  {
    "&": {
      color: "#1e293b",
      backgroundColor: "#ffffff",
    },
    ".cm-content": {
      caretColor: "#0f172a",
    },
    ".cm-cursor, .cm-dropCursor": {
      borderLeftColor: "#0f172a",
    },
    "&.cm-focused .cm-selectionBackground, .cm-selectionBackground, .cm-content ::selection": {
      backgroundColor: "#add6ff",
    },
    ".cm-activeLine": {
      backgroundColor: "#eef6ff",
    },
    ".cm-gutters": {
      backgroundColor: "#f8fafc",
      color: "#64748b",
      borderRight: "1px solid #e2e8f0",
    },
    ".cm-activeLineGutter": {
      backgroundColor: "#e2eefc",
      color: "#0f172a",
    },
    ".cm-matchingBracket, &.cm-focused .cm-matchingBracket": {
      backgroundColor: "rgba(37, 99, 235, 0.16)",
      outline: "1px solid rgba(37, 99, 235, 0.45)",
    },
  },
  { dark: false },
);

export const VSCODE_TYPOGRAPHY_THEME = EditorView.theme({
  "&": {
    height: "100%",
    fontSize: "0.92rem",
  },
  ".cm-scroller": {
    overflow: "auto",
    fontFamily: "'JetBrains Mono', 'Fira Code', Consolas, 'Courier New', monospace",
    lineHeight: "1.55",
  },
  ".cm-content": {
    padding: "0.5rem 0",
  },
  ".cm-gutters": {
    fontFamily: "'JetBrains Mono', 'Fira Code', Consolas, 'Courier New', monospace",
  },
});

export function buildCodeMirrorLanguageExtension(language: CodingLanguage): Extension {
  if (language === "cpp") return cpp();
  if (language === "java") return java();
  return python();
}

export function buildCodeMirrorThemeExtension(theme: Theme): Extension {
  if (theme === "dark") {
    return [oneDark, VSCODE_TYPOGRAPHY_THEME];
  }
  return [VSCODE_LIGHT_THEME, syntaxHighlighting(VSCODE_LIGHT_HIGHLIGHT_STYLE), VSCODE_TYPOGRAPHY_THEME];
}

export function buildCodeMirrorIdeExtensions(options: {
  language: CodingLanguage;
  theme: Theme;
  disabled?: boolean;
  onRunShortcut?: () => void;
  onSaveShortcut?: () => void;
}): Extension[] {
  const customShortcuts: KeyBinding[] = [];
  if (options.onRunShortcut) {
    const run = options.onRunShortcut;
    customShortcuts.push({
      key: "Mod-Enter",
      run: () => {
        run();
        return true;
      },
    });
  }
  if (options.onSaveShortcut) {
    const save = options.onSaveShortcut;
    customShortcuts.push({
      key: "Mod-s",
      preventDefault: true,
      run: () => {
        save();
        return true;
      },
    });
  }

  return [
    lineNumbers(),
    highlightActiveLineGutter(),
    highlightActiveLine(),
    foldGutter(),
    history(),
    indentOnInput(),
    indentUnit.of("    "),
    bracketMatching(),
    closeBrackets(),
    autocompletion(),
    keymap.of([
      ...customShortcuts,
      indentWithTab,
      ...closeBracketsKeymap,
      ...defaultKeymap,
      ...historyKeymap,
    ]),
    buildCodeMirrorLanguageExtension(options.language),
    buildCodeMirrorThemeExtension(options.theme),
    EditorView.editable.of(!options.disabled),
  ];
}

export function isCodingBufferDirty(
  code: string,
  language: CodingLanguage,
  meta: CodingLanguageMeta,
): boolean {
  if (meta.entryId) {
    return code !== (meta.savedCode ?? "");
  }
  return code !== CODING_STARTER_CODE[language];
}

export function getCodingFileBadgeLabel(meta: CodingLanguageMeta): string {
  const trimmed = meta.title.trim();
  return trimmed.length > 0 ? trimmed : "Unsaved";
}

export function resolveSaveMode(meta: CodingLanguageMeta): "update" | "create" {
  return meta.entryId ? "update" : "create";
}

export function formatSandboxBannerMessage(status: CodingLabStatusResponse | null): string | null {
  if (!status || status.available) {
    return null;
  }
  const msg = status.message?.trim();
  if (msg) return msg;
  const reason = status.reason?.trim();
  if (reason) return reason;
  return "Execution sandbox is currently unavailable.";
}

export function buildCodeLibraryOpenHandoff(
  entry: Pick<CodeLibraryEntry, "id" | "language_slug" | "code" | "title">,
): CodingLabHandoff {
  return {
    entryId: entry.id,
    language_slug: entry.language_slug,
    code: entry.code,
    title: entry.title,
  };
}

export function formatLibraryLanguageLabel(language: CodingLanguage): string {
  if (language === "cpp") return "C++";
  if (language === "java") return "Java";
  return "Python";
}

export function formatLibraryUpdatedDate(iso: string): string {
  const parsed = Date.parse(iso);
  if (Number.isNaN(parsed)) return iso;
  return new Date(parsed).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function removeLibraryEntryById<T extends { id: string }>(items: T[], entryId: string): T[] {
  return items.filter((item) => item.id !== entryId);
}
