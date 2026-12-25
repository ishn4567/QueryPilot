# Revenue review: the problem, alternatives and decision tests

**User:** an analyst reconciling a quarterly report against a recurring monthly export.
**Decision:** publish the change, or ask for a corrected file? A number that looks plausible
is not enough. A missing series can change the direction of the result without breaking SQL.

This is a tested failure mode on QueryPilot's bundled sample, not a claim of customer
adoption. For one clean file, a pivot table, a SQL query or a capable agent is often enough.
The product hypothesis is that a repeatable check costs less than re-explaining the rules
each quarter and prevents silent errors. If a saved spreadsheet or existing reporting
system already enforces these checks, use it.

## Try the failure

1. Start the app as in the [README](../README.md#quick-start). Open
   [Revenue review](http://localhost:3000/review). No Groq key or login is needed.
2. The sample covers 2020–2024. Its final two quarters total **466,506,753** and
   **466,987,002**. The increase is **480,249 (0.10%)**. Corporate Banking fell by
   1,938,908 while Forex & Treasury gained 1,777,385. These are arithmetic contributions,
   not explanations of what caused the changes. No currency is assumed.
3. Under **Check reported totals**, enter `464302145` for Q4. The CSV is **2,684,857**
   higher. An exact match would only establish agreement under this definition.
4. Download the JSON report. Make a copy of the sample, delete the last data row and
   repeat the preceding row. Select the copy. The count is still 90 rows in Q4. The
   report stops, flags the missing and duplicate keys and lists the duplicate lines.
5. Choose the original CSV to rerun. **Load saved rule** takes only the rule from the
   JSON and recalculates. Changing supplied totals or source rows in the old report
   cannot substitute them for newly computed values. **Start fresh** resets the scope.

## Three questions for each tool

| Choice | 1. What failure does it address? | 2. Why this option here? | 3. When would another option win? |
|---|---|---|---|
| Next.js + React + TypeScript | A user needs to select exact periods, see exceptions and trace totals. | Keep the existing app and its route conventions. Distinct response types prevent rendering totals on a blocked result. No second frontend or new dependency. | A CLI is simpler for a technical analyst. A static site is enough for a read-only demo. A spreadsheet is better for ad hoc edits. |
| CSS bars and semantic tables | A small net change can conceal large opposing movements. | Signed bars and exact amounts share one row, with a zero line and a separate scale for each breakdown. No chart dependency for one comparison. | Use existing Recharts for interactive time series or multiple metrics. A pivot already works for a one-off. |
| FastAPI + Pydantic | Browser, tests and scripts must agree on the rule. Mistyped quarters or an invalid scope must fail before calculation. | A typed versioned rule in the existing Python service plus a single multipart POST. No new service or duplicate arithmetic in the UI. | A local script wins for one operator. A browser-only worker wins if data cannot leave the device. Django makes sense with account and admin workflows. |
| Python CSV reader + integer cents | The chat preview is capped at 500 rows. Type inference can lose exact values, and truncation can hide duplicates. | Parse original text, reject ambiguous values, keep line numbers and add exact integers. Decimal is used for conversion and percentage rounding only. This is bounded to 2 MiB / 20,000 rows. | Existing DuckDB with explicit DECIMAL columns and SQL checks is preferable for larger files or joins. A simple group-by is enough without coverage guarantees. |
| Explicit month × region × product grid | A missing record and a duplicate can cancel in a row count. A disappearing region can vanish from both quarters. | Compare the keys to the expected grid and reject missing, extra or repeated entries. Reuse the approved group list. A query or model cannot infer a completely absent group from the current file alone. | Sparse data, changing product coverage or legitimate multiple transactions per cell need a different grain or a dated roster. Use upstream data tests if already available. |
| Reusable JSON rule + SHA-256 | An analyst must reproduce a result and know which input it came from. | The rule and the original-file fingerprint travel with the result. Reimport the rule only, recalculate from raw bytes. No server-side history requirement. The hash is an identifier, not a signature. | A controlled database is better for shared approvals, access control, revocation and an immutable audit history. |
| Existing Groq and LangGraph for chat only | Open-ended phrasing and SQL retries matter in exploration. The review already has explicit fields. | No model, SQL generation, retrieval, tool calls or agent loop in the review. The chat reviewer can fail or disagree, so a model verdict is not a data check. A deterministic score replaces a separate scoring call. | A capable agent can write the checks or invoke this endpoint. Adopt a workflow engine for durable multi-step approvals only if that need emerges. Compare model choices on labeled questions, not parameter counts. |
| No Redis | A stale cached answer can survive a corrected export. No repeated-query bottleneck has been demonstrated. | Recompute from the submitted bytes. No shared state or invalidation logic. | Measure repeat rate and latency first. If a cache helps, include the input fingerprint, rule version, full scope, periods and access boundary in the key. |
| No PostgreSQL or new login for this path | The review has no shared mutable state; a demo token is not identity proof. | Local demo only. It never reads another session's connected data or stores the upload in chat history. | For a team, require real identity, authorization, tenant isolation and durable approvals before sharing data. PostgreSQL would then fit transactional records. Do not expose the current demo. |
| pytest + HTTP tests + GitHub Actions | A change could silently turn a failed check into a publishable number. | Run offline fixtures against the actual API, verify the chat stream, and build the frontend on changes. No API keys or deployments in CI. | A monitored service needs runtime metrics, alerting and release checks. A single local script need not have hosted CI. |
| Local execution; existing Docker files left alone | The immediate requirement is a reproducible demo, not a service-level objective. | Test the two existing processes without a new infrastructure dependency. No new cloud deployment, external logging, or data retention. | Containers help when host environments diverge. Add deployment and aggregate latency/error metrics only with a hosting target and a privacy plan. |

## Contract and limits

`POST /api/revenue-review` takes multipart form fields `file` (UTF-8 CSV, omitted for
the bundled sample) and `rule` (JSON string, defaults to `{}`). Example:

```bash
curl -s http://127.0.0.1:8000/api/revenue-review \
  -F 'file=@sample_data/monthly_revenue.csv' \
  -F 'rule={"baseline":"2024-Q3","comparison":"2024-Q4","reported_comparison":"464302145"}'
```

- Required columns: `year_month` (YYYY-MM), `region`, `product_line`, `revenue` (signed
  values with at most two decimal places, one consistent unit). If present, `year` and
  `month` must agree with `year_month`. Invalid rows anywhere in the file reject the input.
- Calendar quarters only. The default is the latest observed quarter and its immediate
  predecessor. Both must be complete, even if that means stopping on a partial latest
  quarter. Users can select a different, earlier baseline and later comparison.
- First run: infer regions and products from the **whole file**. A group absent across
  the entire file cannot be detected without a known roster. Check the group list before
  reusing it. Optional `scope` has `regions` and `products` arrays. At most 120 combinations.
  Every combination must have exactly one row in each selected month. No silent zero fill.
- `complete` means the declared coverage checks passed; `mismatch` means a reported total
  differed. `blocked` returns no totals and at most 50 issue examples. Bad input returns
  HTTP 422; an oversized file returns 413. An optional `reported_baseline` or
  `reported_comparison` is a decimal string. Differences are CSV minus reported.
- Growth is change divided by the baseline, rounded to two percentage decimals. It is
  omitted for zero or negative baselines. The two breakdowns reconcile separately and
  must not be summed together. The report cannot establish accurate source values, correct
  accounting policy, a currency, or causation.
- Reuse a rule only with the intended file and dimensions. This is a separate analysis
  of a newly submitted CSV, not automatic validation of chat SQL, databases or Excel.
  A report includes selected source rows. Use only non-sensitive files in this demo.

## Evidence, and a test that could disprove the product hypothesis

Run `python -m pytest -q tests/test_revenue_review.py`. The SQL control deliberately
has no coverage checks. It is **not** a benchmark of Muse, ChatGPT or any other agent.

| Input, with the sample scope pinned | Plain Q4 SQL SUM | Revenue review |
|---|---:|---|
| Original | 466,987,002 | Complete |
| Final record missing | 461,835,158 | Blocked: 1 missing |
| Final record duplicated | 472,138,846 | Blocked: 1 duplicate |
| Missing final record, duplicated preceding record | 464,302,145 | Blocked: 2 issues, same row count |
| December missing | 293,696,546 | Blocked: 30 missing |
| North missing from entire file | 372,668,493 | Blocked: 36 missing |
| Extra region in December | 472,138,846 | Blocked: 1 unexpected |

The same calculation can be expressed in a spreadsheet, SQL, or an agent-written program.
[ChatGPT's data analysis](https://help.openai.com/en/articles/8437071-data-analysis-with-chatgpt)
supports CSV analysis. [dbt data tests](https://docs.getdbt.com/docs/build/data-tests)
can enforce data quality upstream. Neither a new agent nor a new UI is required for the math.

**Next validation:** ask analysts who already reconcile recurring exports to try their
preferred tool (including Muse if that is their usual tool) and QueryPilot on the same
blinded clean and altered files, with the same approved roster. Allow each tool a saved
template or prompt. Counterbalance order and measure incorrect reports accepted, correct
reports blocked, time to locate a bad row, and repeat-run time including setup. Keep the
workflow only if it prevents errors or reduces repeat effort without extra false blocks.
No user study or live model comparison has been conducted.
