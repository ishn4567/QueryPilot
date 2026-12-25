"""Transparent deductions for reviewed Deep/Compare results, not a probability."""
from datetime import datetime, timezone


def run(state: dict) -> dict:
    if not state.get("is_verified"):
        state["confidence_score"] = None
        state["confidence_reasoning"] = "No score: the result did not pass review."
        return state

    assumptions = state.get("assumptions") or []
    risky = sum(a.get("risk") == "RISKY" for a in assumptions)
    unknown = sum(a.get("risk") not in ("SAFE", "RISKY") for a in assumptions)
    deductions = [
        ("Risky assumptions", 15 * risky),
        ("Unknown assumptions", 10 * unknown),
        ("Retry", 10 if state.get("retry_count", 0) else 0),
        ("Fewer than five result rows", 5 if state["execution_result"]["row_count"] < 5 else 0),
    ]
    score = max(0, 100 - sum(points for _, points in deductions))
    notes = [f"{label}: −{points}" for label, points in deductions if points]
    state["confidence_score"] = score
    state["confidence_reasoning"] = " · ".join(notes) or "No deductions under these rules."
    state.setdefault("trust_trace", []).append({
        "agent": "Confidence Scorer",
        "action": f"Heuristic score: {score}/100 (not a probability)",
        "output": state["confidence_reasoning"],
        "color": "agent-critic",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    return state
