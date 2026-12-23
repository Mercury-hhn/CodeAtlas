class RiskScorer:
    """Computes risk scores for incoming order requests."""

    def score(self, amount: float, retries: int) -> float:
        base = amount * 0.01
        return min(100.0, base + retries * 15.0)


def compute_risk_score(amount: float, retries: int = 0) -> float:
    scorer = RiskScorer()
    return scorer.score(amount, retries)
