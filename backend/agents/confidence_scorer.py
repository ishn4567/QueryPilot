"""Deterministic audit score for Deep and Compare. This is not a probability."""
from datetime import datetime, timezone


def run(state: dict) -> dict:
    result = state.get("execution_result") or {}
    deductions = []
    if state.get("execution_error") or result.get("error") or not result:
        deductions.append({"reason": "No successful query", "points": 100})
    elif state.get("is_verified") is not True:
        deductions.append({"reason": "Semantic verification did not pass", "points": 100})
    else:
        for index, assumption in enumerate(state.get("assumptions") or [], 1):
            risk = assumption.get("risk") if isinstance(assumption, dict) else None
            if risk != "SAFE":
                level = "RISKY" if risk == "RISKY" else "UNKNOWN"
                deductions.append({"reason": f"Assumption {index} ({level})",
                                   "points": 15 if level == "RISKY" else 10})
        if state.get("retry_count", 0) > 0:
            deductions.append({"reason": "Query retried", "points": 10})
        if result.get("row_count", 0) < 5:
            deductions.append({"reason": "Fewer than five rows", "points": 5})

    score = max(0, 100 - sum(item["points"] for item in deductions))
    reasoning = "; ".join(f"{d['reason']} (-{d['points']})" for d in deductions)
    state["confidence_score"] = score
    state["confidence_reasoning"] = reasoning or "No deductions."
    if not isinstance(state.get("trust_trace"), list):
        state["trust_trace"] = []
    state["trust_trace"].append({
        "agent": "Confidence Scorer",
        "action": f"Audit score: {score}/100",
        "output": state["confidence_reasoning"],
        "details": {"deductions": deductions},
        "color": "agent-critic",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    return state
