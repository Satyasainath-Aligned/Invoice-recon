import React from "react";

export function KpiCard({
  title,
  value,
  subtitle,
  icon,
  progressPercent,
  footer,
  onClick,
}: {
  title: string;
  value: string | number;
  subtitle?: string;
  icon?: React.ReactNode;
  progressPercent?: number;
  footer?: React.ReactNode;
  onClick?: () => void;
}) {
  const text = String(value);

  return (
    <div
      className="kpi-card"
      style={onClick ? { cursor: "pointer" } : undefined}
      onClick={onClick}
    >
      <div className="kpi-top">
        <span>{title}</span>
        {icon}
      </div>
      <div className="kpi-value tabular" title={text}>
        {value}
      </div>
      {progressPercent !== undefined && (
        <div className="progress-track">
          <div
            className="progress-fill"
            style={{ width: `${Math.min(100, Math.max(0, progressPercent))}%` }}
          />
        </div>
      )}
      {footer ? footer : subtitle ? <div className="kpi-foot">{subtitle}</div> : null}
    </div>
  );
}
