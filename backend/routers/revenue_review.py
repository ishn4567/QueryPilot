"""Stateless CSV review. Nothing is added to chat history or the source store."""
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import ValidationError

from services.revenue_review import MAX_BYTES, Rule, review

router = APIRouter()
SAMPLE = Path(__file__).resolve().parents[2] / "sample_data" / "monthly_revenue.csv"


@router.post("/api/revenue-review")
def check_revenue(
    response: Response,
    rule: str = Form("{}"),
    file: UploadFile | None = File(None),
):
    response.headers["Cache-Control"] = "no-store"
    if len(rule) > 65536:
        raise HTTPException(422, "The saved rule is too large.")
    try:
        spec = Rule.model_validate_json(rule)
    except ValidationError as exc:
        raise HTTPException(422, "Check the rule version, quarter order, group names and reported amounts.") from exc

    if file is None:
        if not SAMPLE.is_file():
            raise HTTPException(503, "Sample unavailable. Select a monthly revenue CSV.")
        raw = SAMPLE.read_bytes()
    else:
        if not (file.filename or "").lower().endswith(".csv"):
            raise HTTPException(422, "Select a CSV file.")
        raw = file.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Choose a CSV no larger than 2 MiB.")
    try:
        report = review(raw, spec)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {**report, "source": file.filename if file else SAMPLE.name, "sample": file is None}
