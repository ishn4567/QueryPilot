'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Output, type Report, type Rule } from './report';
import styles from './review.module.css';

function download(report: Report) {
  const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = `revenue-${report.rule.baseline}-${report.rule.comparison}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export default function RevenueReview() {
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(true);
  const [draft, setDraft] = useState<Rule | null>(null);
  const active = useRef<AbortController | null>(null);

  async function run(source: File | null, rule: Partial<Rule> = {}) {
    active.current?.abort();
    const request = new AbortController();
    active.current = request;
    setFile(source);
    if (!rule.scope) setDraft(null);
    setBusy(true);
    setReport(null);
    setError('');
    try {
      if (source && source.size > 2 * 1024 * 1024) throw new Error('Choose a CSV no larger than 2 MiB.');
      const data = new FormData();
      if (source) data.append('file', source);
      data.append('rule', JSON.stringify(rule));
      const response = await fetch('/api/revenue-review', {
        method: 'POST', body: data, signal: request.signal, cache: 'no-store',
      });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Check the file and rule.');
      if (!request.signal.aborted) {
        setReport(result);
        setDraft(result.rule);
      }
    } catch (err) {
      if (!request.signal.aborted) {
        setError(err instanceof Error && !(err instanceof SyntaxError || err instanceof TypeError)
          ? err.message : 'Cannot reach the review service. Check the backend and retry.');
      }
    } finally {
      if (!request.signal.aborted) setBusy(false);
    }
  }

  useEffect(() => {
    void run(null);
    return () => active.current?.abort();
  }, []);

  async function loadRule(saved: File) {
    setBusy(true);
    try {
      if (saved.size > 2 * 1024 * 1024) throw new Error();
      const { rule } = JSON.parse(await saved.text());
      if (rule?.version !== 'quarterly-revenue-v1' || !rule.scope || !rule.baseline || !rule.comparison) {
        throw new Error();
      }
      await run(file, rule);
    } catch {
      setError('Choose a JSON report downloaded from Revenue review.');
      setBusy(false);
    }
  }

  const changed = !!report && JSON.stringify(draft) !== JSON.stringify(report.rule);
  const valid = draft && draft.baseline < draft.comparison;
  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <Link href="/" className={styles.brand}>QueryPilot</Link>
        <Link href="/chat">Back to chat</Link>
      </header>
      <div className={styles.content}>
        <h1>Revenue review</h1>
        <p>Compare two quarters and check which products and regions drove the change.</p>
        <section className={styles.panel}>
          <div className={styles.toolbar}>
            <span className={styles.filename}>{file ? file.name : 'Sample · monthly_revenue.csv'}</span>
            <label className={styles.button}>
              Choose CSV
              <input type="file" accept=".csv" disabled={busy}
                onChange={event => {
                  const next = event.target.files?.[0];
                  if (next) void run(next, file && draft ? draft : {});
                  event.target.value = '';
                }} />
            </label>
            {file && <button disabled={busy} onClick={() => run(null)}>Use sample</button>}
            {file && draft && <button disabled={busy} onClick={() => run(file)}>Start fresh</button>}
            <label className={styles.button}>
              Load saved rule
              <input type="file" accept=".json" disabled={busy}
                onChange={event => {
                  const next = event.target.files?.[0];
                  if (next) void loadRule(next);
                  event.target.value = '';
                }} />
            </label>
          </div>
          {file && draft && <p>Replacement CSVs keep the current quarters, totals to check and expected groups. Start fresh to reset them.</p>}
          <details>
            <summary>CSV format and reuse</summary>
            <p>Use a UTF-8 CSV up to 2 MiB and 20,000 rows. Required columns:
              year_month (YYYY-MM), region, product_line and revenue (up to two decimals in one unit).</p>
            <p>Loading a saved rule recalculates on the current CSV, ignoring old results.</p>
            <p>The file goes to your QueryPilot backend, not the chat model. Use only non-sensitive data in this demo.</p>
          </details>
          {report && draft && (
            <form onSubmit={event => { event.preventDefault(); if (valid) void run(file, draft); }}>
              <div className={styles.filters}>
                {(['baseline', 'comparison'] as const).map(name => (
                  <label key={name}>{name === 'baseline' ? 'Baseline quarter' : 'Comparison quarter'}
                    <select value={draft[name]} onChange={event => setDraft({
                      ...draft, [name]: event.target.value,
                      [name === 'baseline' ? 'reported_baseline' : 'reported_comparison']: null,
                    })}>
                      {report.quarters.map(q => <option key={q}>{q}</option>)}
                    </select>
                  </label>
                ))}
                <button className={styles.primary} disabled={!valid || busy} type="submit">Compare</button>
              </div>
              {!valid && <p role="alert">Choose a comparison quarter after the baseline.</p>}
              <details open={!!(draft.reported_baseline || draft.reported_comparison)}>
                <summary>Check reported totals (optional)</summary>
                <div className={styles.filters}>
                  {(['reported_baseline', 'reported_comparison'] as const).map((name, index) => (
                    <label key={name}>Reported {index === 0 ? draft.baseline : draft.comparison} revenue
                      <input value={draft[name] ?? ''} inputMode="decimal" placeholder="e.g. 12345.67"
                        pattern="-?[0-9]{1,18}(\.[0-9]{1,2})?" title="Use a number without commas, up to two decimals."
                        onChange={event => setDraft({ ...draft, [name]: event.target.value || null })} />
                    </label>
                  ))}
                  <button disabled={!valid || busy || !(draft.reported_baseline || draft.reported_comparison)} type="submit">Check totals</button>
                </div>
              </details>
            </form>
          )}
        </section>
        {busy && <p role="status">Checking the CSV…</p>}
        {error && <div className={styles.warning} role="alert">
          <p>{error}</p>
          {!report && <button onClick={() => run(file, draft ?? {})}>Retry</button>}
        </div>}
        {changed && <p role="status">Run the comparison to update the report.</p>}
        {report && !changed && (
          <>
            <Output report={report} />
            {report.status !== 'blocked' && (
              <div className={styles.toolbar}>
                <button className={styles.primary} onClick={() => download(report)}>Download report & rule</button>
                <span>JSON includes the selected source rows. Keep it private.</span>
              </div>
            )}
          </>
        )}
      </div>
    </main>
  );
}
