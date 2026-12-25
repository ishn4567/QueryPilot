"""
Critic Agent — Structural & Semantic Verification.

Runs both rule-based structural checks (null detection, empty results,
query success) and LLM-powered semantic verification (does the result
actually answer the question?). If verification fails in Deep/Compare
mode, the pipeline routes back to the Coder Agent for self-correction.
"""
from services.groq_client import call_groq, MODEL_RELIABILITY
from services.data_engine import get_result_summary
from datetime import datetime


def run(state: dict) -> dict:
    exec_result = state.get("execution_result", {}) or {}
    result_summary = get_result_summary(exec_result)

    row_count = exec_result.get("row_count", 0)
    columns = exec_result.get("columns", [])
    rows = exec_result.get("rows", [])
    has_error = bool(exec_result.get("error"))

    # Quick structural checks (no LLM needed)
    structural_checks = []

    if has_error:
        structural_checks.append({"label": "Query executed successfully", "pass": False, "note": exec_result.get("error", "")})
    else:
        structural_checks.append({"label": "Query executed successfully", "pass": True, "note": ""})

        # Null check
        null_cols = []
        if rows:
            for ci, col in enumerate(columns):
                null_count = sum(1 for r in rows if len(r) > ci and r[ci] is None)
                if null_count > 0:
                    null_cols.append(f"{col} ({null_count} nulls)")
        if null_cols:
            structural_checks.append({"label": "No null values", "pass": False, "note": f"Nulls found in: {', '.join(null_cols)}"})
        else:
            structural_checks.append({"label": "No null values", "pass": True, "note": ""})

        # Row count check
        if row_count == 0:
            structural_checks.append({"label": "Result has data", "pass": False, "note": "0 rows returned"})
        else:
            structural_checks.append({"label": "Result has data", "pass": True, "note": f"{row_count:,} row(s) returned"})

    # LLM semantic verification
    system = """You are a Data Quality Analyst doing a semantic verification.
Given a question, the SQL used, and the result summary, assess:
1. Does the result semantically answer the question asked?
2. Are the values in a plausible range for the question?
3. Is the result shape correct (e.g., single value for totals, multiple rows for rankings)?

Return ONLY valid JSON:
{
  "answers_question": true,
  "value_plausible": true,
  "result_shape_correct": true,
  "semantic_note": "one sentence explaining what was verified",
  "is_verified": true
}"""

    user = f"""Question: {state['user_question']}
SQL used: {state.get('generated_code', '')}
Result: {result_summary}"""

    semantic_checks = []
    state["is_verified"] = False
    if has_error:
        state["verification_note"] = "Query failed. No semantic review."
    elif exec_result.get("truncated"):
        state["verification_note"] = "Results were truncated. Check the full dataset before using this answer."
    elif not row_count or not all(check["pass"] for check in structural_checks):
        state["verification_note"] = "Empty or incomplete result. Review the data before using it."
    else:
        try:
            review = call_groq(system, user, temperature=0.1, max_tokens=300, model=MODEL_RELIABILITY)
            fields = {
                "answers_question": "Answers the question",
                "value_plausible": "Values in plausible range",
                "result_shape_correct": "Result shape correct",
            }
            if not isinstance(review, dict) or not all(
                isinstance(review.get(k), bool) for k in (*fields, "is_verified")
            ):
                raise ValueError("Incomplete review")
            semantic_checks = [
                {"label": label, "pass": review[key], "note": ""}
                for key, label in fields.items()
            ]
            state["is_verified"] = review["is_verified"] and all(c["pass"] for c in semantic_checks)
            note = review.get("semantic_note")
            state["verification_note"] = "AI review passed." if state["is_verified"] else "AI review flagged this result."
            if isinstance(note, str) and note.strip():
                state["verification_note"] += " " + note.strip()
        except Exception:
            state["verification_note"] = "AI review unavailable. SQL execution alone does not verify the answer."

    all_checks = structural_checks + semantic_checks
    if not isinstance(state.get("trust_trace"), list):
        state["trust_trace"] = []
    state["trust_trace"].append({
        "agent": "Critic Agent",
        "action": "Result Verification",
        "output": state["verification_note"],
        "details": {
            "checks": all_checks,
            "is_verified": state["is_verified"],
            "row_count": row_count,
            "columns": columns,
        },
        "color": "agent-critic",
        "timestamp": datetime.utcnow().isoformat(),
    })
    return state
