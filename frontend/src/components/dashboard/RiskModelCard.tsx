import { FormEvent, useEffect, useState } from "react";
import { Activity, AlertTriangle, ShieldCheck } from "lucide-react";
import { scoringApi, RiskModelStatus, RiskScore } from "../../api/scoringApi";
import { ErrorBanner } from "../common/ErrorBanner";

type RiskForm = {
  vendor: string;
  amount: string;
  line_count: string;
  has_po: string;
  days_to_due: string;
  origin: string;
};

const INITIAL_FORM: RiskForm = {
  vendor: "",
  amount: "",
  line_count: "",
  has_po: "unknown",
  days_to_due: "",
  origin: "unknown",
};

export function RiskModelCard() {
  const [status, setStatus] = useState<RiskModelStatus | null>(null);
  const [result, setResult] = useState<RiskScore | null>(null);
  const [form, setForm] = useState<RiskForm>(INITIAL_FORM);
  const [loadingStatus, setLoadingStatus] = useState(true);
  const [scoring, setScoring] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let active = true;
    scoringApi
      .status()
      .then((modelStatus) => {
        if (active) setStatus(modelStatus);
      })
      .catch((err: unknown) => {
        if (active) setError(err);
      })
      .finally(() => {
        if (active) setLoadingStatus(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const updateForm = (key: keyof RiskForm, value: string) => {
    setForm((current) => ({ ...current, [key]: value }));
  };

  const handleScore = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setResult(null);
    setScoring(true);
    try {
      const score = await scoringApi.score({
        vendor: form.vendor.trim(),
        amount: Number(form.amount),
        line_count: form.line_count ? Number(form.line_count) : undefined,
        has_po: form.has_po === "unknown" ? undefined : form.has_po === "1" ? 1 : 0,
        days_to_due: form.days_to_due ? Number(form.days_to_due) : undefined,
        origin: form.origin,
      });
      setResult(score);
    } catch (err) {
      setError(err);
    } finally {
      setScoring(false);
    }
  };

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">Pre-Match Invoice Risk</h3>
          <p className="card-subtitle">Advisory exception-risk ranking; deterministic reconciliation stays in control.</p>
        </div>
        {status?.deployed && (
          <span className="badge badge-matched">
            <ShieldCheck size={12} /> Model deployed
          </span>
        )}
      </div>

      {error !== null && <ErrorBanner error={error} onDismiss={() => setError(null)} />}

      {loadingStatus ? (
        <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Checking risk model status...</p>
      ) : status && !status.deployed ? (
        <div className="banner info" role="status">
          <div>
            <strong>Model Not Deployed · Rule-based Only</strong>
            <div style={{ marginTop: 4 }}>
              Advisory scoring is unavailable until a model passes the holdout promotion gates.
              Deterministic reconciliation remains active.
            </div>
          </div>
        </div>
      ) : status?.deployed ? (
        <>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 12, fontSize: 12 }}>
            <span className="badge badge-slate">Model: {status.model || "unknown"}</span>
            <span className="badge badge-slate">Target: {status.target_mode || "any"}</span>
            <span className="badge badge-slate">Threshold: {status.threshold.toFixed(2)}</span>
            {status.trained_at && (
              <span className="badge badge-slate">
                Trained: {new Date(status.trained_at).toLocaleString()}
              </span>
            )}
          </div>

          {status.calibrated ? (
            <div className="badge badge-matched" style={{ marginBottom: 10 }}>Calibrated score</div>
          ) : (
            <div className="banner info" role="note" style={{ marginBottom: 10 }}>
              {status.score_warning || "Scores are advisory rankings, not calibrated probabilities."}
            </div>
          )}

          <form onSubmit={handleScore}>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
                gap: 10,
              }}
            >
              <label className="field-group">
                <span className="field-label">Vendor</span>
                <input
                  className="input"
                  required
                  maxLength={100}
                  value={form.vendor}
                  onChange={(event) => updateForm("vendor", event.target.value)}
                />
              </label>
              <label className="field-group">
                <span className="field-label">Invoice amount</span>
                <input
                  className="input"
                  type="number"
                  min="0"
                  step="0.01"
                  required
                  value={form.amount}
                  onChange={(event) => updateForm("amount", event.target.value)}
                />
              </label>
              <label className="field-group">
                <span className="field-label">Line count</span>
                <input
                  className="input"
                  type="number"
                  min="1"
                  step="1"
                  value={form.line_count}
                  onChange={(event) => updateForm("line_count", event.target.value)}
                />
              </label>
              <label className="field-group">
                <span className="field-label">Purchase order</span>
                <select
                  className="select"
                  value={form.has_po}
                  onChange={(event) => updateForm("has_po", event.target.value)}
                >
                  <option value="unknown">Unknown</option>
                  <option value="1">Yes</option>
                  <option value="0">No</option>
                </select>
              </label>
              <label className="field-group">
                <span className="field-label">Days to due</span>
                <input
                  className="input"
                  type="number"
                  step="1"
                  value={form.days_to_due}
                  onChange={(event) => updateForm("days_to_due", event.target.value)}
                />
              </label>
              <label className="field-group">
                <span className="field-label">Origin</span>
                <select
                  className="select"
                  value={form.origin}
                  onChange={(event) => updateForm("origin", event.target.value)}
                >
                  <option value="unknown">Unknown</option>
                  <option value="nyc_hpd">NYC HPD</option>
                  <option value="montgomery_md">Montgomery MD</option>
                  <option value="college_station_tx">College Station TX</option>
                  <option value="cook_county_il">Cook County IL</option>
                  <option value="domestic">Domestic</option>
                  <option value="import">Import</option>
                </select>
              </label>
            </div>
            <button type="submit" className="btn btn-primary" disabled={scoring} style={{ marginTop: 12 }}>
              <Activity size={14} />
              {scoring ? "Scoring..." : "Run Advisory Risk Check"}
            </button>
          </form>

          {result && (
            <div className="banner info" role="status" style={{ marginTop: 12 }}>
              <div>
                <strong>Advisory risk ranking: {result.score.toFixed(2)} / 1.00</strong>
                <span className={`badge ${result.flag ? "badge-high" : "badge-matched"}`} style={{ marginLeft: 8 }}>
                  {result.flag ? "Flag for Review" : "Low Priority"}
                </span>
                <div style={{ marginTop: 5 }}>
                  {result.calibrated
                    ? "This score is calibrated for the deployed model."
                    : result.score_warning || "This score is an uncalibrated ranking, not a probability."}
                </div>
              </div>
            </div>
          )}
          <p style={{ color: "var(--text-muted)", fontSize: 12, margin: "10px 0 0" }}>
            <AlertTriangle size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
            Advisory only — does not replace deterministic matching rules.
          </p>
        </>
      ) : null}
    </div>
  );
}
