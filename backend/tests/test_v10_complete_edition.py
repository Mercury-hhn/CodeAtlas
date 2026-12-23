from __future__ import annotations

import shutil
import time
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import create_app

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "sample_polyglot"


def _index_repo(client: TestClient, root: Path, name: str) -> str:
    res = client.post("/api/repos/index", json={"root_path": str(root), "name": name})
    assert res.status_code == 200
    rid = res.json()["repo_id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        st = client.get(f"/api/repos/{rid}/status").json()
        if st["status"] == "ready":
            return rid
        assert st["status"] != "failed", st.get("error_message")
        time.sleep(0.05)
    raise AssertionError("Indexing timed out")


def test_v10_implicit_edges_state_machine_incremental_sync_drill_star_html_and_federation(tmp_path: Path):
    # Prepare Repo A with Spring @Async, @EventListener, @Aspect, @Scheduled, Outbox, and orderStatus transitions
    repo_a = tmp_path / "service_orders"
    shutil.copytree(FIXTURE_ROOT, repo_a)

    extra_dir = repo_a / "backend-java/src/main/java/com/atlas/order"
    (extra_dir / "OrderEventFlow.java").write_text(
        """package com.atlas.order;

import org.springframework.context.ApplicationEventPublisher;
import org.springframework.context.event.EventListener;
import org.springframework.scheduling.annotation.Async;
import org.springframework.scheduling.annotation.Scheduled;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;

@Aspect
public class OrderEventFlow {
    private ApplicationEventPublisher publisher;

    @AuditTrace
    public void confirmBooking(OrderEntity order) {
        order.setOrderStatus("CONFIRMED");
        publisher.publishEvent(new Object());
        sendAsyncNotification(order);
    }

    @Async
    public void sendAsyncNotification(OrderEntity order) {
        if (order.orderStatus == "CONFIRMED") {
            order.setOrderStatus("NOTIFIED");
        }
    }

    @EventListener
    public void onBookingEvent(Object ev) {
        enqueueOutbox();
    }

    public void enqueueOutbox() {}

    @Scheduled(fixedDelay = 60000)
    public void processOutbox() {}

    @Around("@annotation(AuditTrace)")
    public void traceAdvice() {}
}
""",
        encoding="utf-8",
    )

    # Prepare Repo B (separate frontend/reporting repo sharing t_order SQL table & OrderService contract!)
    repo_b = tmp_path / "service_billing"
    (repo_b / "src/main/java/com/billing").mkdir(parents=True)
    (repo_b / "src/main/java/com/billing/OrderService.java").write_text(
        "package com.billing;\npublic interface OrderService { String submitOrder(String id); }\n",
        encoding="utf-8",
    )
    (repo_b / "src/main/java/com/billing/BillingDao.xml").write_text(
        '<mapper namespace="com.billing.OrderService"><select id="submitOrder">SELECT * FROM t_order WHERE order_status = \'CONFIRMED\'</select></mapper>',
        encoding="utf-8",
    )

    app = create_app(tmp_path / "v10.db")
    client = TestClient(app)

    rid_a = _index_repo(client, repo_a, "Orders Service")
    rid_b = _index_repo(client, repo_b, "Billing Service")

    # 1. Verify Implicit Framework Edges in Repo A
    edges_a = app.state.repo.get_all_edges(rid_a, include_heuristic=True)
    edge_kinds = {e["kind"] for e in edges_a}
    assert "ASYNC_DISPATCH" in edge_kinds
    assert "PUBLISHES_EVENT" in edge_kinds
    assert "AOP_INTERCEPTS" in edge_kinds
    assert "OUTBOX_RELAYS" in edge_kinds

    # 2. Verify Column / State-Machine Lineage (order_status)
    st_fields = client.get(f"/api/repos/{rid_a}/data/states").json()
    assert st_fields["total"] >= 1
    assert any(f["field"] == "order_status" for f in st_fields["fields"])
    sm = client.get(f"/api/repos/{rid_a}/data/state-machine", params={"field": "order_status"}).json()
    assert sm["field"] == "order_status"
    assert len(sm["nodes"]) >= 2
    assert len(sm["edges"]) >= 1

    # 3. Verify SHA-256 Incremental Sync (0 changes -> fast noop; modify 1 file -> detects modified & bumps revision!)
    sync0 = client.post(f"/api/repos/{rid_a}/sync").json()
    assert sync0["changed"] is False
    flow_file = extra_dir / "OrderEventFlow.java"
    flow_file.write_text(flow_file.read_text(encoding="utf-8") + "\n// v10 touch\n", encoding="utf-8")
    sync1 = client.post(f"/api/repos/{rid_a}/sync").json()
    assert sync1["changed"] is True
    assert any("OrderEventFlow.java" in p for p in sync1["modified"])
    assert sync1["revision"] >= 1

    # Watch start/status/stop lifecycle
    ws_on = client.post(f"/api/repos/{rid_a}/watch/start").json()
    assert ws_on["active"] is True
    ws_off = client.post(f"/api/repos/{rid_a}/watch/stop").json()
    assert ws_off["active"] is False

    # 4. Verify Custom On-Demand Drill + SQLite Attempt Persistence + STAR Defense Script
    sym_hits = client.get(f"/api/repos/{rid_a}/search", params={"q": "confirmBooking"}).json()["items"]
    cb = next(n for n in sym_hits if n["level"] == "L3_SYMBOL" and n["name"] == "confirmBooking")
    custom_topic = client.post(f"/api/repos/{rid_a}/drill/custom", json={"node_id": cb["id"]}).json()
    assert custom_topic["is_custom"] is True
    assert len(custom_topic["rounds"]) == 4

    ev = client.post(
        f"/api/repos/{rid_a}/drill/evaluate",
        json={
            "topic_id": custom_topic["id"],
            "round_level": 1,
            "user_answer": "confirmBooking 负责状态更新为 CONFIRMED 后发布领域事件并异步通知，拆分职责边界并通过 Outbox 保证最终一致性。",
        },
    ).json()
    assert ev["attempt_id"]

    hist = client.get(f"/api/repos/{rid_a}/drill/history").json()
    assert hist["total_attempts"] == 1
    assert f"{custom_topic['id']}:1" in hist["latest_evaluations"]

    star = client.post(f"/api/repos/{rid_a}/drill/star-script", json={"topic_id": custom_topic["id"]}).json()
    assert "STAR" in star["markdown"]
    assert len(star["resume_bullets"]) >= 3

    # 5. Verify Single-File Offline Interactive HTML Report
    rep = client.get(f"/api/repos/{rid_a}/export/html-report").json()
    assert rep["filename"].endswith(".html")
    assert "<!doctype html>" in rep["html"].lower()
    assert "Orders Service" in rep["html"]
    assert "http://" not in rep["html"] and "https://" not in rep["html"]  # 100% zero external CDN dependencies!

    # 6. Verify Multi-Repo Federated Workspace stitching SHARED_TABLE (t_order) & CROSS_REPO_RPC (OrderService)
    fed = client.post(
        "/api/workspaces",
        json={"name": "Order + Billing Federation", "repo_ids": [rid_a, rid_b]},
    ).json()
    assert fed["stats"]["repos_count"] == 2
    assert fed["stats"]["shared_tables"] >= 1
    assert fed["stats"]["cross_rpc"] >= 1
    assert any(e["kind"] == "SHARED_TABLE" and e["label"] == "t_order" for e in fed["edges"])


def test_v10_security_hardening(tmp_path: Path):
    """Verify CORS restricts untrusted origins, Git ref injection is blocked, and HTML export redacts absolute paths."""
    app = create_app(tmp_path / "sec_v10.db")
    client = TestClient(app)

    # 1. Untrusted external origin must NOT receive Access-Control-Allow-Origin
    r_evil = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert r_evil.status_code == 200
    assert "access-control-allow-origin" not in {k.lower() for k in r_evil.headers}

    # Trusted localhost frontend origin IS allowed
    r_ok = client.get("/api/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert r_ok.status_code == 200
    assert r_ok.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

    # 2. Offline HTML report must redact full absolute disk path (only keep basename)
    import subprocess
    sample_copy = tmp_path / "secret_user_workspace" / "demo_repo"
    shutil.copytree(FIXTURE_ROOT, sample_copy)
    subprocess.run(["git", "-C", str(sample_copy), "init", "-q"], check=True)
    rid = _index_repo(client, sample_copy, "DemoRepo")
    rep = client.get(f"/api/repos/{rid}/export/html-report")
    assert rep.status_code == 200
    assert "secret_user_workspace" not in rep.text
    assert "demo_repo" in rep.text

    # 3. Git ref flag injection (leading '-') must be rejected even on a real git repo
    r_inj = client.get(f"/api/repos/{rid}/git/compare", params={"base": "--output=/tmp/pwn", "head": "HEAD"})
    assert r_inj.status_code == 400
    assert "非法的 Git 引用" in r_inj.text

