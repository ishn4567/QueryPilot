"""Offline regression tests for the actual API and the existing chat reviewer."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from main import app
from agents import critic_agent, confidence_scorer
from services import groq_client, revenue_review

SAMPLE = (ROOT / "sample_data" / "monthly_revenue.csv").read_bytes()
HEADER = b"year_month,region,product_line,revenue\n"
URL = "/api/revenue-review"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEYS", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    def fail(*args, **kwargs):
        pytest.fail("Revenue review must not call the model")

    monkeypatch.setattr(groq_client, "call_groq", fail)
    monkeypatch.setattr(groq_client, "_key_pool", fail)
    with TestClient(app) as api:
        yield api


def run(client, raw=None, rule=None):
    files = {"file": ("report.csv", raw, "text/csv")} if raw is not None else None
    response = client.post(URL, data={"rule": json.dumps(rule or {})}, files=files)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def test_sample_golden_totals_and_source_lines(client):
    result = run(client)
    assert result["status"] == "complete"
    assert result["source_sha256"] == sha256(SAMPLE).hexdigest()
    assert result["file_rows"] == 1800
    assert result["selected_rows"] == result["expected_rows"] == len(result["evidence"]) == 180
    assert result["rule"]["baseline"] == "2024-Q3"
    assert result["rule"]["comparison"] == "2024-Q4"
    assert result["totals"] == {"baseline": "466506753.00", "comparison": "466987002.00",
                                "delta": "480249.00", "growth_pct": "0.10"}
    for groups in (result["products"], result["regions"]):
        for key in ("baseline", "comparison", "delta"):
            assert sum(Decimal(group[key]) for group in groups) == Decimal(result["totals"][key])
    assert result["products"][0]["label"] == "Corporate Banking"
    assert result["products"][0]["delta"] == "-1938908.00"
    lines = SAMPLE.decode().splitlines()
    for record in result["evidence"]:
        assert Decimal(lines[record["line"] - 1].split(",")[5]) == Decimal(record["revenue"])
    again = run(client, SAMPLE, result["rule"])
    assert again["totals"] == result["totals"]
    assert again["scope_origin"] == "pinned"


@pytest.mark.parametrize("fault", ["missing", "duplicate", "month", "region", "quarter", "unexpected"])
def test_block_bad_coverage_without_partial_totals(client, fault):
    rule = run(client)["rule"]
    lines = SAMPLE.splitlines(keepends=True)
    variants = {
        "missing": lines[:-1],
        "duplicate": lines + [lines[-1]],
        "month": [row for row in lines if b"2024-12" not in row],
        "region": [row for row in lines if b",North," not in row],
        "quarter": [row for row in lines if not any(m in row for m in (b"2024-10", b"2024-11", b"2024-12"))],
        "unexpected": lines + [lines[-1].replace(b",Central,", b",Extra,")],
    }
    result = run(client, b"".join(variants[fault]), rule)
    assert result["status"] == "blocked"
    assert not {"totals", "evidence", "products", "regions"} & result.keys()
    assert result["issue_count"] == {"missing": 1, "duplicate": 1, "month": 30, "region": 36,
                                     "quarter": 90, "unexpected": 1}[fault]
    assert result["issues"][0]["kind"] == (fault if fault in {"duplicate", "unexpected"} else "missing")
    if fault == "duplicate":
        assert result["issues"][0]["lines"] == [1801, 1802]
    if fault == "region":
        # The exact same file passes a fresh run: a saved scope is necessary.
        assert run(client, b"".join(variants[fault]))["status"] == "complete"


def test_reported_numbers_are_compared_not_used_as_inputs(client):
    result = run(client, rule={"reported_baseline": "466506753", "reported_comparison": "466987002.01"})
    assert result["status"] == "mismatch"
    assert result["reported_differences"] == {"baseline": "0.00", "comparison": "-0.01"}
    assert result["totals"]["delta"] == "480249.00"
    matched = run(client, rule={"reported_comparison": "466987002.0"})
    assert matched["status"] == "complete"
    assert matched["reported_differences"] == {"comparison": "0.00"}


@pytest.mark.parametrize("baseline", ["0", "-1.20", "0.10"])
def test_cents_year_boundary_and_nonpositive_baseline(client, baseline):
    rows = [f"2023-{m},North,Card,{baseline}\n" for m in (10, 11, 12)]
    rows += [f"2024-0{m},North,Card,0.20\n" for m in (1, 2, 3)]
    result = run(client, b"\xef\xbb\xbf" + HEADER + "".join(rows).encode())
    assert result["rule"]["baseline"] == "2023-Q4"
    assert result["totals"]["comparison"] == "0.60"
    assert result["totals"]["growth_pct"] == ("100.00" if baseline == "0.10" else None)


@pytest.mark.parametrize("raw", [
    b"", HEADER, b"region,product_line,revenue\nNorth,Card,100\n",
    HEADER + b"2024-13,North,Card,1\n", HEADER + b"2024-01,North,Card,NaN\n",
    HEADER + b"2024-01,,Card,10\n", HEADER + b"2024-01,North,Card,1.101\n",
    HEADER + b"2024-01,North,Card,\n", HEADER + b"2024-01,North,Card,10,extra\n",
    HEADER + b"\xff", b"year,month," + HEADER + b"2024,2,2024-01,North,Card,5\n",
    b"revenue," + HEADER + b"10,2024-01,North,Card,10\n",
])
def test_reject_invalid_files(client, raw):
    response = client.post(URL, files={"file": ("bad.csv", raw)})
    assert response.status_code == 422
    assert "totals" not in response.json()


@pytest.mark.parametrize("rule", [
    {"baseline": "2024-Q4", "comparison": "2024-Q3"},
    {"comparison": "2024-Q4"}, {"version": "other"}, {"sql": "select 1"},
    {"reported_comparison": "1.999"}, {"scope": {"regions": [], "products": ["Card"]}},
    {"scope": {"regions": ["North", "North"], "products": ["Card"]}},
])
def test_reject_invalid_rules(client, rule):
    assert client.post(URL, data={"rule": json.dumps(rule)}).status_code == 422


def test_file_limit(client):
    assert client.post(URL, files={"file": ("big.csv", b"x" * (revenue_review.MAX_BYTES + 1))}).status_code == 413


@pytest.mark.parametrize("verdict", [None, {}, {"is_verified": True}, {
    "is_verified": True, "answers_question": False, "result_shape_correct": True,
    "value_plausible": True, "semantic_note": "Wrong period."
}])
def test_chat_does_not_label_unchecked_results_verified(monkeypatch, verdict):
    def model(*args, **kwargs):
        if verdict is None:
            raise TimeoutError
        return verdict

    monkeypatch.setattr(critic_agent, "call_groq", model)
    state = {"user_question": "Revenue?", "generated_code": "select 1",
             "execution_result": {"columns": ["revenue"], "rows": [[1]], "row_count": 1}}
    result = critic_agent.run(state)
    assert not result["is_verified"]
    assert confidence_scorer.run(result)["confidence_score"] is None


def test_chat_review_score_reproducible_without_another_call(monkeypatch):
    def review(*args, **kwargs):
        return {"is_verified": True, "answers_question": True, "value_plausible": True,
                "result_shape_correct": True, "semantic_note": "Looks consistent."}

    monkeypatch.setattr(critic_agent, "call_groq", review)
    state = {"user_question": "Revenue?", "generated_code": "select 1",
             "execution_result": {"columns": ["revenue"], "rows": [[1]], "row_count": 1},
             "retry_count": 1, "assumptions": [{"risk": "RISKY"}, {"risk": "UNKNOWN"}]}
    result = confidence_scorer.run(critic_agent.run(state))
    assert result["is_verified"]
    assert result["confidence_score"] == 60
    assert "Retry: −10" in result["confidence_reasoning"]
    state["execution_result"]["truncated"] = True
    assert not critic_agent.run(state)["is_verified"]


def test_empty_model_sql_is_not_replaced_by_a_fake_result(monkeypatch):
    from agents import coder_agent
    monkeypatch.setattr(coder_agent, "call_groq", lambda *args, **kwargs: {})
    with pytest.raises(ValueError, match="did not return a SQL query"):
        coder_agent.run({"user_question": "Revenue?", "available_sources": []})


def test_equal_row_count_can_hide_two_errors(client):
    """A plain SQL sum returns a plausible number for both files."""
    import csv
    from io import StringIO
    import sqlite3

    lines = SAMPLE.splitlines(keepends=True)
    modified = b"".join(lines[:-1] + [lines[-2]])
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE monthly (month TEXT, revenue INTEGER)")
        for data, expected in ((SAMPLE, 466987002), (modified, 464302145)):
            db.execute("DELETE FROM monthly")
            rows = csv.DictReader(StringIO(data.decode()))
            db.executemany("INSERT INTO monthly VALUES (?, ?)",
                           [(r["year_month"], int(Decimal(r["revenue"]))) for r in rows])
            assert db.execute("SELECT COUNT(*), SUM(revenue) FROM monthly "
                              "WHERE month BETWEEN '2024-10' AND '2024-12'").fetchone() == (90, expected)
    result = run(client, modified, run(client)["rule"])
    assert result["status"] == "blocked"
    assert {item["kind"] for item in result["issues"]} == {"duplicate", "missing"}
    assert "totals" not in result
