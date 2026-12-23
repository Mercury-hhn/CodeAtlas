from app.analytics import compute_risk_score


def test_compute_risk_score():
    val = compute_risk_score(500.0, retries=2)
    assert val > 0


def simulate_order_submit(client):
    return client.post("/api/orders/submit", json={"userId": "u1"})
