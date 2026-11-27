import type { ReactNode } from "react";

export function LoadingBlock({ label = "Loading school data…" }: { label?: string }) {
  return (
    <div className="feedback loading-feedback" role="status">
      <span className="loader" />
      {label}
    </div>
  );
}

export function ErrorBlock({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="feedback error-feedback" role="alert">
      <div>
        <strong>We couldn’t load this information.</strong>
        <p>{message}</p>
      </div>
      {onRetry && (
        <button className="button button-secondary button-small" onClick={onRetry} type="button">
          Try again
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  children,
}: {
  icon: ReactNode;
  title: string;
  children: ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="empty-icon">{icon}</span>
      <strong>{title}</strong>
      <p>{children}</p>
    </div>
  );
}
