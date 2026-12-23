import { CSSProperties } from "react";
import { AlertTriangle, Check, CheckCircle2 } from "lucide-react";

/** Illustrative rows for the showcase panel; labelled as sample data on screen. */
const SAMPLE_MATCHES = [
  { invoice: "INV-016", vendor: "Northwind", payment: "P-025", amount: "$2,042.09", matched: true },
  { invoice: "INV-021", vendor: "Acme Supplies", payment: "P-031", amount: "$860.00", matched: true },
  { invoice: "INV-024", vendor: "Globex", payment: "P-034", amount: "$1,315.50", matched: false },
  { invoice: "INV-027", vendor: "Initech", payment: "P-038", amount: "$4,120.75", matched: true },
];

/** Decorative panel beside the sign-in and register forms. */
export function AuthShowcase({
  headline,
  highlight,
  benefits,
}: {
  headline: string;
  highlight: string;
  benefits: string[];
}) {
  return (
    <div className="auth-showcase">
      <div className="login-ledger">
        <div className="login-ledger-head">
          <span>Bank match preview</span>
          <span className="login-ledger-tag">Sample data</span>
        </div>
        {SAMPLE_MATCHES.map((row, i) => (
          <div
            key={row.invoice}
            className={`login-match ${row.matched ? "" : "flagged"}`}
            style={{ "--delay": `${0.2 + i * 0.35}s` } as CSSProperties}
          >
            <div>
              <div className="mono">{row.invoice}</div>
              <div className="login-match-sub">{row.vendor}</div>
            </div>
            <span className="login-match-line" aria-hidden="true" />
            <div>
              <div className="mono">{row.payment}</div>
              <div className="login-match-sub mono">{row.amount}</div>
            </div>
            <span className="login-match-status">
              {row.matched ? <Check size={13} aria-hidden="true" /> : <AlertTriangle size={13} aria-hidden="true" />}
              {row.matched ? "Matched" : "Review"}
            </span>
          </div>
        ))}
      </div>

      <h2 className="login-headline">
        {headline} <span>{highlight}</span>
      </h2>

      <ul className="login-benefits">
        {benefits.map((benefit) => (
          <li key={benefit}>
            <CheckCircle2 size={18} aria-hidden="true" />
            {benefit}
          </li>
        ))}
      </ul>
    </div>
  );
}
