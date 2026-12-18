import React, { useState } from "react";
import { Link } from "react-router-dom";
import { invoicesApi } from "../../api/invoicesApi";
import { paymentsApi } from "../../api/paymentsApi";
import { IngestJobResult } from "../../types/payment";
import { ErrorBanner } from "../common/ErrorBanner";
import { FileDropzone } from "../common/FileDropzone";

export function PaymentUploadModal({
  defaultSource = "payment",
  onClose,
  onSuccess,
}: {
  defaultSource?: "invoice" | "payment";
  onClose: () => void;
  onSuccess?: (result: IngestJobResult) => void;
}) {
  const [sourceType, setSourceType] = useState<"invoice" | "payment">(defaultSource);
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<IngestJobResult | null>(null);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setError(null);
    setUploading(true);
    try {
      const res =
        sourceType === "invoice"
          ? await invoicesApi.upload(file)
          : await paymentsApi.upload(file);
      setResult(res);
      onSuccess?.(res);
    } catch (err) {
      setError(err);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="overlay">
      <div className="modal">
        <div className="card-header">
          <div>
            <h3 className="card-title">Upload CSV / JSON Batch</h3>
            <p className="card-subtitle">
              Validates rows via data contracts and isolates invalid records into Quarantine
            </p>
          </div>
          <button className="link-btn" onClick={onClose}>
            Close
          </button>
        </div>

        <ErrorBanner error={error} onDismiss={() => setError(null)} />

        {result ? (
          <div>
            <div className="banner success">
              <div>
                <strong>
                  Batch <span className="mono">{result.batch_id}</span> processed ({result.filename})
                </strong>
                <div style={{ marginTop: 4, fontSize: 12.5 }}>
                  {result.accepted_rows} accepted &amp; upserted · {result.quarantined_rows} quarantined
                </div>
              </div>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              {result.quarantined_rows > 0 ? (
                <Link to="/quarantine" className="link-btn" onClick={onClose}>
                  Inspect Quarantined Rows →
                </Link>
              ) : (
                <span />
              )}
              <button className="btn btn-primary" onClick={onClose}>
                Done
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleUpload}>
            <div className="field-group">
              <label className="field-label">Dataset Type</label>
              <div className="filter-pills">
                <button
                  type="button"
                  className={`pill-tab ${sourceType === "invoice" ? "active" : ""}`}
                  onClick={() => setSourceType("invoice")}
                >
                  Invoices Batch
                </button>
                <button
                  type="button"
                  className={`pill-tab ${sourceType === "payment" ? "active" : ""}`}
                  onClick={() => setSourceType("payment")}
                >
                  Bank Payments Statement
                </button>
              </div>
            </div>

            <div className="field-group">
              <FileDropzone selectedFile={file} onFileSelected={setFile} />
            </div>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
              <button type="button" className="btn btn-outline" onClick={onClose}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={!file || uploading}>
                {uploading ? "Ingesting..." : "Upload & Validate"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
