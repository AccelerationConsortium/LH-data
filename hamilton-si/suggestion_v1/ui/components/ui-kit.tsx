import { ReactNode } from "react";

import { formatPercent, prettyJson, titleCase } from "@/lib/format";

export function cx(...values: Array<string | false | null | undefined>) {
  return values.filter(Boolean).join(" ");
}

export function StatusBadge({ value }: { value: string }) {
  return <span className={cx("status-badge", `status-badge--${value}`)}>{titleCase(value)}</span>;
}

export function SectionCard({
  title,
  eyebrow,
  actions,
  children,
}: {
  title: string;
  eyebrow?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="section-card">
      <div className="section-card__header">
        <div>
          {eyebrow ? <p className="eyebrow">{eyebrow}</p> : null}
          <h2>{title}</h2>
        </div>
        {actions ? <div className="section-card__actions">{actions}</div> : null}
      </div>
      {children}
    </section>
  );
}

export function MetricTile({
  label,
  value,
  detail,
}: {
  label: string;
  value: ReactNode;
  detail?: ReactNode;
}) {
  return (
    <div className="metric-tile">
      <p className="metric-tile__label">{label}</p>
      <div className="metric-tile__value">{value}</div>
      {detail ? <div className="metric-tile__detail">{detail}</div> : null}
    </div>
  );
}

export function ProgressRail({ complete, total }: { complete: number; total: number }) {
  const width = total ? `${Math.max(6, Math.round((complete / total) * 100))}%` : "0%";
  return (
    <div className="progress-rail">
      <div className="progress-rail__fill" style={{ width }} />
      <span>{formatPercent(complete, total)}</span>
    </div>
  );
}

export function JsonPanel({ title, value }: { title: string; value: unknown }) {
  return (
    <div className="json-panel">
      <p className="eyebrow">{title}</p>
      <pre>{prettyJson(value)}</pre>
    </div>
  );
}

export function EmptyState({
  title,
  body,
  action,
}: {
  title: string;
  body: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <h3>{title}</h3>
      <p>{body}</p>
      {action}
    </div>
  );
}

export function DataState({
  isLoading,
  error,
  empty,
  children,
}: {
  isLoading: boolean;
  error: string | null;
  empty: boolean;
  children: ReactNode;
}) {
  if (isLoading) {
    return <div className="state-banner">Loading lab state…</div>;
  }
  if (error) {
    return <div className="state-banner state-banner--error">{error}</div>;
  }
  if (empty) {
    return <div className="state-banner">No data available yet.</div>;
  }
  return <>{children}</>;
}
