import type { ReactNode } from "react";

export type StateVariant = "loading" | "empty" | "error" | "not-found" | "offline";

interface StatusStateProps {
  variant: StateVariant;
  title: string;
  message: string;
  actionLabel?: string;
  onAction?: () => void;
  children?: ReactNode;
}

export function StatusState({
  variant,
  title,
  message,
  actionLabel,
  onAction,
  children,
}: StatusStateProps) {
  const isAlert = variant === "error" || variant === "offline";
  return (
    <div
      className="panel"
      role={isAlert ? "alert" : "status"}
      aria-live={isAlert ? "assertive" : "polite"}
      data-state-variant={variant}
    >
      <h3>{title}</h3>
      <p className="muted">{message}</p>
      {children}
      {actionLabel && onAction && (
        <button type="button" className="theme-toggle" onClick={onAction}>
          {actionLabel}
        </button>
      )}
    </div>
  );
}
