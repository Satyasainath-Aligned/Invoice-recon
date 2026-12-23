import { ApiClientError } from "../../types/api";

function shortFieldName(field: string): string {
  const parts = field.split(".");
  return parts[parts.length - 1] || field;
}

function friendlyMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code === "forbidden") {
      return "Your role can't do this. Ask a clerk or admin.";
    }
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return String(error);
}

export function ErrorBanner({
  error,
  onDismiss,
}: {
  error: unknown;
  onDismiss?: () => void;
}) {
  if (!error) return null;

  const message = friendlyMessage(error);
  const details = error instanceof ApiClientError ? error.details : [];

  return (
    <div className="banner error">
      <div>
        <strong>{message}</strong>
        {details.length > 0 && (
          <ul style={{ margin: "6px 0 0 18px", padding: 0, fontSize: 12 }}>
            {details.map((d, idx) => (
              <li key={idx}>
                <span className="mono">{shortFieldName(d.field)}</span>: {d.problem}
              </li>
            ))}
          </ul>
        )}
      </div>
      {onDismiss && (
        <button className="link-btn" style={{ color: "var(--rose)" }} onClick={onDismiss}>
          Dismiss
        </button>
      )}
    </div>
  );
}
