import { useEffect, useRef, useState } from "react";
import { Compartment, EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import {
  buildCodeMirrorIdeExtensions,
  buildCodeMirrorLanguageExtension,
  buildCodeMirrorThemeExtension,
} from "../codingLabHelpers.ts";
import type { Theme } from "../theme.ts";
import type { CodingLanguage } from "../workspaceState.ts";

export interface CodeMirrorEditorProps {
  value: string;
  language: CodingLanguage;
  onChange: (nextValue: string) => void;
  disabled?: boolean;
  theme?: Theme;
  onRunShortcut?: () => void;
  onSaveShortcut?: () => void;
  fullHeight?: boolean;
}

function readDocumentTheme(): Theme {
  if (typeof document === "undefined") return "light";
  return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
}

export function CodeMirrorEditor({
  value,
  language,
  onChange,
  disabled = false,
  theme,
  onRunShortcut,
  onSaveShortcut,
  fullHeight = false,
}: CodeMirrorEditorProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const viewRef = useRef<EditorView | null>(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const onRunRef = useRef(onRunShortcut);
  onRunRef.current = onRunShortcut;
  const onSaveRef = useRef(onSaveShortcut);
  onSaveRef.current = onSaveShortcut;

  const [observedTheme, setObservedTheme] = useState<Theme>(() => theme ?? readDocumentTheme());
  const activeTheme = theme ?? observedTheme;

  const languageCompartmentRef = useRef<Compartment | null>(null);
  const themeCompartmentRef = useRef<Compartment | null>(null);
  const editableCompartmentRef = useRef<Compartment | null>(null);

  useEffect(() => {
    if (theme !== undefined || typeof document === "undefined") return;
    setObservedTheme(readDocumentTheme());
    const observer = new MutationObserver(() => {
      setObservedTheme(readDocumentTheme());
    });
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    return () => observer.disconnect();
  }, [theme]);

  useEffect(() => {
    const parent = containerRef.current;
    if (!parent) return;

    const languageCompartment = new Compartment();
    const themeCompartment = new Compartment();
    const editableCompartment = new Compartment();
    languageCompartmentRef.current = languageCompartment;
    themeCompartmentRef.current = themeCompartment;
    editableCompartmentRef.current = editableCompartment;

    const baseExtensions = buildCodeMirrorIdeExtensions({
      language,
      theme: activeTheme,
      disabled,
      onRunShortcut: () => onRunRef.current?.(),
      onSaveShortcut: () => onSaveRef.current?.(),
    });

    // Replace the static language, theme, and editable slots with compartments
    // so theme/language/disabled updates reconfigure in place without losing history.
    const staticExtensions = baseExtensions.slice(0, -3);

    const state = EditorState.create({
      doc: value,
      extensions: [
        ...staticExtensions,
        languageCompartment.of(buildCodeMirrorLanguageExtension(language)),
        themeCompartment.of(buildCodeMirrorThemeExtension(activeTheme)),
        editableCompartment.of(EditorView.editable.of(!disabled)),
        EditorView.updateListener.of((update) => {
          if (update.docChanged) {
            onChangeRef.current(update.state.doc.toString());
          }
        }),
      ],
    });

    const view = new EditorView({ state, parent });
    viewRef.current = view;

    return () => {
      view.destroy();
      viewRef.current = null;
    };
  }, []);

  useEffect(() => {
    const view = viewRef.current;
    const compartment = languageCompartmentRef.current;
    if (!view || !compartment) return;
    view.dispatch({
      effects: compartment.reconfigure(buildCodeMirrorLanguageExtension(language)),
    });
  }, [language]);

  useEffect(() => {
    const view = viewRef.current;
    const compartment = themeCompartmentRef.current;
    if (!view || !compartment) return;
    view.dispatch({
      effects: compartment.reconfigure(buildCodeMirrorThemeExtension(activeTheme)),
    });
  }, [activeTheme]);

  useEffect(() => {
    const view = viewRef.current;
    const compartment = editableCompartmentRef.current;
    if (!view || !compartment) return;
    view.dispatch({
      effects: compartment.reconfigure(EditorView.editable.of(!disabled)),
    });
  }, [disabled]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    const current = view.state.doc.toString();
    if (current !== value) {
      view.dispatch({
        changes: { from: 0, to: current.length, insert: value },
      });
    }
  }, [value]);

  const langLabel = language === "cpp" ? "C++" : language === "java" ? "Java" : "Python";

  return (
    <div
      ref={containerRef}
      className={fullHeight ? "cm-ide-container cm-ide-container--full" : "cm-ide-container"}
      aria-label={`${langLabel} code editor`}
    />
  );
}
