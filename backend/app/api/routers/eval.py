import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter(tags=["evaluation"])

REPORT_PATH = Path(__file__).resolve().parents[3] / "eval" / "latest_report.json"


@router.get("/eval/latest")
def get_latest_eval_report() -> dict:
    if not REPORT_PATH.exists():
        raise HTTPException(
            status_code=404,
            detail="No evaluation report found. Run `python eval/run_eval.py --mode=offline` first.",
        )
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))
