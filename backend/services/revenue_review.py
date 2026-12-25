"""A repeatable comparison of two calendar quarters in a monthly revenue export.

Only the original CSV and an explicit rule are inputs. No chat previews, generated
SQL, inferred currency, or model verdicts participate in the calculation.
"""
from collections import defaultdict
import csv
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import StringIO
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 20_000
MAX_GROUPS = 120
REQUIRED = {"year_month", "region", "product_line", "revenue"}
Quarter = Annotated[str, Field(pattern=r"^[1-9][0-9]{3}-Q[1-4]$")]
Label = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")]
Amount = Annotated[str, Field(pattern=r"^-?[0-9]{1,18}(?:\.[0-9]{1,2})?$")]


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    regions: list[Label] = Field(min_length=1, max_length=MAX_GROUPS)
    products: list[Label] = Field(min_length=1, max_length=MAX_GROUPS)

    @model_validator(mode="after")
    def validate_grid(self):
        if len(self.regions) * len(self.products) > MAX_GROUPS:
            raise ValueError("Too many region/product combinations")
        for labels in (self.regions, self.products):
            if len(set(labels)) != len(labels) or any(s != s.strip() for s in labels):
                raise ValueError("Duplicate or untrimmed labels")
        return self


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal["quarterly-revenue-v1"] = "quarterly-revenue-v1"
    baseline: Quarter | None = None
    comparison: Quarter | None = None
    scope: Scope | None = None
    reported_baseline: Amount | None = None
    reported_comparison: Amount | None = None

    @model_validator(mode="after")
    def validate_periods(self):
        if (self.baseline is None) != (self.comparison is None):
            raise ValueError("Select both quarters")
        if self.baseline and self.baseline >= self.comparison:
            raise ValueError("The comparison must be later than the baseline")
        return self


def _quarter(month: str) -> str:
    return f"{month[:4]}-Q{(int(month[5:]) - 1) // 3 + 1}"


def _months(quarter: str) -> list[str]:
    start = (int(quarter[-1]) - 1) * 3 + 1
    return [f"{quarter[:4]}-{month:02d}" for month in range(start, start + 3)]


def _previous(quarter: str) -> str:
    if quarter.endswith("Q1"):
        return f"{int(quarter[:4]) - 1}-Q4"
    return f"{quarter[:4]}-Q{int(quarter[-1]) - 1}"


def _cents(value: str) -> int:
    return int(Decimal(value) * 100)


def _amount(cents: int) -> str:
    return f"{Decimal(cents) / 100:.2f}"


def _read(raw: bytes) -> dict:
    if len(raw) > MAX_BYTES:
        raise ValueError("Choose a CSV no larger than 2 MiB.")
    try:
        reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        headers = [h.strip() for h in next(reader, [])]
        if len(headers) != len(set(headers)) or not all(headers):
            raise ValueError("Use distinct, non-empty column names.")
        missing = REQUIRED - set(headers)
        if missing:
            raise ValueError(f"Missing columns: {', '.join(sorted(missing))}.")
        observations = defaultdict(list)
        for index, values in enumerate(reader, 1):
            line = reader.line_num
            if index > MAX_ROWS:
                raise ValueError("Use at most 20,000 data rows.")
            if len(values) != len(headers):
                raise ValueError(f"Line {line}: column count differs from the header.")
            row = dict(zip(headers, (value.strip() for value in values)))
            month = row["year_month"]
            if not re.fullmatch(r"[1-9][0-9]{3}-(?:0[1-9]|1[0-2])", month):
                raise ValueError(f"Line {line}: use YYYY-MM in year_month.")
            if ("year" in row and row["year"] != month[:4]) or (
                "month" in row and row["month"] not in (month[5:], str(int(month[5:])))
            ):
                raise ValueError(f"Line {line}: year or month conflicts with year_month.")
            region, product = row["region"], row["product_line"]
            if any(not re.fullmatch(r"[^\x00-\x1f\x7f]{1,80}", label) for label in (region, product)):
                raise ValueError(f"Line {line}: provide a region and product line (1–80 characters).")
            if not re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,2})?", row["revenue"]):
                raise ValueError(f"Line {line}: revenue must be a number with at most two decimal places.")
            observations[month, region, product].append((line, _cents(row["revenue"])))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError("Use a well-formed UTF-8 CSV with a header.") from exc
    if not observations:
        raise ValueError("The file has no data rows.")
    return observations


def _change(a: int, b: int) -> dict:
    return {"baseline": _amount(a), "comparison": _amount(b), "delta": _amount(b - a)}


def _breakdown(groups: dict[str, list[int]], totals: list[int]) -> list[dict]:
    if [sum(pair[i] for pair in groups.values()) for i in (0, 1)] != totals:
        raise ArithmeticError("Breakdown does not reconcile")
    ordered = sorted(groups.items(), key=lambda item: (-abs(item[1][1] - item[1][0]), item[0]))
    return [{"label": label, **_change(*pair)} for label, pair in ordered]


def review(raw: bytes, rule: Rule) -> dict:
    observations = _read(raw)
    quarters = sorted({_quarter(key[0]) for key in observations})
    latest = rule.comparison or quarters[-1]
    baseline = rule.baseline or _previous(latest)
    if not rule.baseline and not re.fullmatch(r"[1-9][0-9]{3}-Q[1-4]", baseline):
        raise ValueError("Choose a file with two supported calendar quarters.")
    scope = rule.scope or Scope(
        regions=sorted({key[1] for key in observations}),
        products=sorted({key[2] for key in observations}),
    )
    periods = [_months(baseline), _months(latest)]
    keys = {(month, region, product) for months in periods for month in months
            for region in scope.regions for product in scope.products}
    selected = {key for key in observations if key[0] in periods[0] or key[0] in periods[1]}
    issues = []
    for key in sorted(keys | selected):
        rows = observations.get(key, [])
        kind = ("unexpected" if key not in keys else "missing" if not rows
                else "duplicate" if len(rows) > 1 else None)
        if kind:
            month, region, product = key
            issues.append({"kind": kind, "month": month, "region": region, "product": product,
                           "lines": [line for line, _ in rows[:5]], "count": len(rows)})

    result = {
        "source_sha256": sha256(raw).hexdigest(),
        "file_rows": sum(map(len, observations.values())),
        "selected_rows": sum(len(observations[key]) for key in selected),
        "expected_rows": len(keys),
        "quarters": sorted({*quarters, baseline, latest}),
        "scope_origin": "pinned" if rule.scope else "observed",
        "rule": rule.model_copy(update={"baseline": baseline, "comparison": latest, "scope": scope}).model_dump(),
        "issue_count": len(issues),
        "issues": issues[:50],
    }
    if issues:
        # Never return partial numbers that could be copied into a report.
        return {**result, "status": "blocked"}

    totals = [0, 0]
    regions = defaultdict(lambda: [0, 0])
    products = defaultdict(lambda: [0, 0])
    evidence = []
    for month, region, product in sorted(keys):
        line, cents = observations[month, region, product][0]
        period = int(month in periods[1])
        totals[period] += cents
        regions[region][period] += cents
        products[product][period] += cents
        evidence.append({"line": line, "month": month, "region": region,
                         "product": product, "revenue": _amount(cents)})

    a, b = totals
    growth = None
    if a > 0:
        pct = (Decimal(b - a) * 100 / a).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        growth = str(pct if pct else abs(pct))
    differences = {
        period: _amount(actual - _cents(reported))
        for period, actual, reported in zip(
            ("baseline", "comparison"), totals, (rule.reported_baseline, rule.reported_comparison)
        ) if reported is not None
    }
    mismatch = any(Decimal(value) != 0 for value in differences.values())
    return {
        **result,
        "status": "mismatch" if mismatch else "complete",
        "totals": {**_change(a, b), "growth_pct": growth},
        "reported_differences": differences,
        "regions": _breakdown(regions, totals),
        "products": _breakdown(products, totals),
        "evidence": evidence,
    }
