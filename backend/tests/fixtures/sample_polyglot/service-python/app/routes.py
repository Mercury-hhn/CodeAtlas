from fastapi import APIRouter
from app.analytics import compute_risk_score

router = APIRouter(prefix="/api/risk")


@router.post("/evaluate")
async def evaluate_order_risk(amount: float, retries: int = 0) -> dict:
    score = compute_risk_score(amount, retries)
    return {"score": score, "blocked": score >= 80.0}
