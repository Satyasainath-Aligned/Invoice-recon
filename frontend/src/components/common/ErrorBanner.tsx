import { ApiClientError } from "../../types/api";

export function ErrorBanner({
  error,
  onDismiss,
}: {
  error: unknown;
  onDismiss?: () => void;
}) {
  if (!error) return null;

  const message =
    error instanceof ApiClientError
      ? error.message
      : error instanceof Error
        ? error.message
        : String(error);

  const details = error instanceof ApiClientError ? error.details : [];

  return (
    <div className="banner error">
      <div>
        <strong>{message}</strong>
        {details.length > 0 && (
          <ul style={{ margin: "6px 0 0 18px", padding: 0, fontSize: 12 }}>
            {details.map((d, idx) => (
              <li key={idx}>
                <span className="mono">{d.field}</span>: {d.problem}
              </li>
            ))}
          </ul>
        )}
      </div>
      {onDismiss && (
        <button className="link-btn" style={{ color: "#9f1239" }} onClick={onDismiss}>
          Dismiss
        </button>
      )}
    </div>
  );
}
