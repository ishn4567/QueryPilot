import styles from './review.module.css';

export type Rule = {
  version: 'quarterly-revenue-v1';
  baseline: string;
  comparison: string;
  scope: { regions: string[]; products: string[] };
  reported_baseline: string | null;
  reported_comparison: string | null;
};
type Change = { baseline: string; comparison: string; delta: string };
type Group = Change & { label: string };
type Issue = {
  kind: 'missing' | 'unexpected' | 'duplicate';
  month: string;
  region: string;
  product: string;
  lines: number[];
  count: number;
};
type Evidence = { line: number; month: string; region: string; product: string; revenue: string };
type BaseReport = {
  source: string;
  sample: boolean;
  source_sha256: string;
  rule: Rule;
  scope_origin: 'observed' | 'pinned';
  quarters: string[];
  selected_rows: number;
  expected_rows: number;
  file_rows: number;
  issue_count: number;
  issues: Issue[];
};
export type Report = BaseReport & (
  | { status: 'blocked' }
  | {
    status: 'complete' | 'mismatch';
    totals: Change & { growth_pct: string | null };
    reported_differences: Partial<Record<'baseline' | 'comparison', string>>;
    regions: Group[];
    products: Group[];
    evidence: Evidence[];
  }
);

// Keep the server's exact decimal strings for display, including large totals.
function amount(value: string, signed = false) {
  const [whole, fraction] = value.split('.');
  const sign = Number(value) < 0 ? '-' : signed && Number(value) > 0 ? '+' : '';
  return sign + BigInt(whole.replace('-', '')).toLocaleString('en-US') + (!fraction || fraction === '00' ? '' : '.' + fraction);
}

function Breakdown({ title, groups, rule }: { title: string; groups: Group[]; rule: Rule }) {
  const max = Math.max(...groups.map(group => Math.abs(Number(group.delta))));
  return (
    <section className={styles.panel}>
      <h2>{title}</h2>
      <table className={styles.groups}>
        <thead><tr><th scope="col">{title === 'By region' ? 'Region' : 'Product line'}</th>
          <th scope="col">{rule.baseline}</th><th scope="col">{rule.comparison}</th>
          <th scope="col">Change</th></tr></thead>
        <tbody>{groups.map(group => {
          const delta = Number(group.delta);
          const width = max ? 50 * Math.abs(delta) / max : 0;
          const color = delta < 0 ? 'var(--loss)' : 'var(--gain)';
          return (
            <tr key={group.label}>
              <th scope="row">{group.label}</th>
              <td data-label={rule.baseline}>{amount(group.baseline)}</td>
              <td data-label={rule.comparison}>{amount(group.comparison)}</td>
              <td data-label="Change" style={{ color: delta ? color : 'inherit' }}>
                <strong>{amount(group.delta, true)}</strong>
                <div className={styles.bar} aria-hidden="true">
                  <span style={{ width: width + '%', left: (delta < 0 ? 50 - width : 50) + '%', background: color }} />
                </div>
              </td>
            </tr>
          );
        })}</tbody>
      </table>
    </section>
  );
}

function Blocked({ report }: { report: BaseReport }) {
  return (
    <section className={styles.warning} role="alert">
      <h2>Comparison stopped · {report.issue_count} {report.issue_count === 1 ? 'issue' : 'issues'}</h2>
      <p>Fix the entries below and select the corrected CSV. No totals were calculated.</p>
      <ul>{report.issues.map(({ kind, month, region, product, lines, count }) => (
        <li key={JSON.stringify([month, region, product])}>
          <strong>{kind === 'duplicate' ? 'Duplicate' : kind === 'missing' ? 'Missing' : 'Outside saved scope'}</strong>
          {' · '}{month} · {region} · {product}
          {lines.length > 0 && <> · {count > 1 ? 'Lines' : 'Line'} {lines.join(', ')}{count > lines.length && ' …'}</>}
        </li>
      ))}</ul>
      {report.issue_count > report.issues.length && <p>Showing the first {report.issues.length} issues.</p>}
    </section>
  );
}

export function Output({ report }: { report: Report }) {
  const { rule, scope_origin } = report;
  return (
    <>
      {report.status === 'blocked' ? <Blocked report={report} /> : (
        <>
          <section className={styles.summary} aria-label="Quarterly revenue">
            <div><span>{rule.baseline} revenue</span><strong>{amount(report.totals.baseline)}</strong></div>
            <div><span>{rule.comparison} revenue</span><strong>{amount(report.totals.comparison)}</strong></div>
            <div><span>Change</span>
              <strong>{amount(report.totals.delta, true)}</strong>
              <span>{report.totals.growth_pct === null ? 'No growth rate for a nonpositive baseline' :
                (Number(report.totals.growth_pct) > 0 ? '+' : '') + report.totals.growth_pct + '%'}</span>
            </div>
          </section>
          {Object.keys(report.reported_differences).length > 0 && (
            <section className={report.status === 'mismatch' ? styles.warning : styles.match} role="status">
              <h2>{report.status === 'mismatch' ? 'Reported totals differ from the CSV' : 'Reported totals match the CSV'}</h2>
              {(['baseline', 'comparison'] as const).map(period => {
                const diff = report.reported_differences[period];
                const reported = period === 'baseline' ? rule.reported_baseline : rule.reported_comparison;
                return diff && reported && <p key={period}>
                  {rule[period]} · Reported {amount(reported)} · CSV minus reported: <strong>{amount(diff, true)}</strong>
                </p>;
              })}
            </section>
          )}
          <Breakdown title="By product line" groups={report.products} rule={rule} />
          <Breakdown title="By region" groups={report.regions} rule={rule} />
        </>
      )}
      <details className={styles.panel}>
        <summary>Calculation and coverage · {report.selected_rows} of {report.expected_rows} expected rows</summary>
        <p>Sum of revenue in each calendar quarter. Change is comparison minus baseline.
          Growth is change divided by a positive baseline. The two breakdowns describe the same money; don’t add them together.</p>
        <p>Expected one record per month for every region and product combination. {scope_origin === 'pinned'
          ? 'The group list came from the saved rule.' : 'The group list came from this file. A group missing from the entire file cannot be detected on a first run.'}</p>
        <p><b>Regions:</b> {rule.scope.regions.join(', ')}<br /><b>Products:</b> {rule.scope.products.join(', ')}</p>
        <p>{report.file_rows.toLocaleString('en-US')} rows in the file. No currency conversion. File SHA-256:
          <code>{report.source_sha256}</code></p>
      </details>
      {report.status !== 'blocked' && (
        <details className={styles.panel}>
          <summary>See the {report.evidence.length} source rows</summary>
          <div className={styles.scroll}>
            <table><thead><tr><th>Line</th><th>Month</th><th>Region</th><th>Product</th><th>Revenue</th></tr></thead>
              <tbody>{report.evidence.map(row => (
                <tr key={row.line}><td>{row.line}</td><td>{row.month}</td><td>{row.region}</td>
                  <td>{row.product}</td><td>{amount(row.revenue)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </details>
      )}
    </>
  );
}
