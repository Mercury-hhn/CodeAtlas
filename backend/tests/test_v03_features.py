from __future__ import annotations

import json
import time
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import create_app

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "sample_polyglot"


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_event = "message"
    cur_data: list[str] = []
    for line in raw_text.splitlines():
        if line.startswith("event:"):
            cur_event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            cur_data.append(line.split(":", 1)[1].strip())
        elif line.strip() == "":
            if cur_data:
                events.append((cur_event, json.loads("\n".join(cur_data))))
                cur_event = "message"
                cur_data = []
    if cur_data:
        events.append((cur_event, json.loads("\n".join(cur_data))))
    return events


def _index_repo(client: TestClient, root: Path, name: str = "Sample V0.3") -> str:
    res = client.post("/api/repos/index", json={"root_path": str(root), "name": name})
    assert res.status_code == 200
    repo_id = res.json()["repo_id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        st = client.get(f"/api/repos/{repo_id}/status").json()
        if st["status"] == "ready":
            return repo_id
        assert st["status"] != "failed", st.get("error_message")
        time.sleep(0.05)
    raise AssertionError("Indexing timed out")


def test_v03_data_lineage_click_to_trace_and_test_filter(tmp_path: Path):
    app = create_app(tmp_path / "v03_lineage.db")
    client = TestClient(app)
    repo_id = _index_repo(client, FIXTURE_ROOT)

    # 1. /file returns resolved Click-to-Trace call_links
    file_resp = client.get(
        f"/api/repos/{repo_id}/file",
        params={"path": "backend-java/src/main/java/com/atlas/order/OrderServiceImpl.java"},
    )
    assert file_resp.status_code == 200
    fdata = file_resp.json()
    assert isinstance(fdata.get("call_links"), list)
    assert len(fdata["call_links"]) >= 1
    assert any(cl["token"] == "reserveSlot" for cl in fdata["call_links"])

    # 2. /graph?level=L3&include_tests=false hides test symbols and reports hidden_test_count
    search_items = client.get(f"/api/repos/{repo_id}/search", params={"q": "reserveSlot"}).json()["items"]
    reserve_node = next(n for n in search_items if n["level"] == "L3_SYMBOL" and n["name"] == "reserveSlot")

    g_no_test = client.get(
        f"/api/repos/{repo_id}/graph",
        params={"level": "L3", "focus_id": reserve_node["id"], "depth": 2, "include_tests": False},
    ).json()
    assert all(not n["is_test"] for n in g_no_test["nodes"])
    assert "hidden_test_count" in g_no_test["stats"]

    g_with_test = client.get(
        f"/api/repos/{repo_id}/graph",
        params={"level": "L3", "focus_id": reserve_node["id"], "depth": 2, "include_tests": True},
    ).json()
    assert len(g_with_test["nodes"]) >= len(g_no_test["nodes"])

    # 3. /data/tables & /data/lineage trace SQL table t_order writers/readers/endpoints
    tables_resp = client.get(f"/api/repos/{repo_id}/data/tables")
    assert tables_resp.status_code == 200
    tdata = tables_resp.json()
    assert tdata["tables_count"] >= 1
    order_tbl = next(a for a in tdata["assets"] if a["name"] == "t_order")
    assert order_tbl["writers_count"] >= 1

    lin_resp = client.get(
        f"/api/repos/{repo_id}/data/lineage",
        params={"table_id": order_tbl["id"]},
    )
    assert lin_resp.status_code == 200
    lin = lin_resp.json()
    assert lin["center"]["name"] == "t_order"
    assert len(lin["writers"]) >= 1
    assert any(e["kind"] == "WRITES" for e in lin["edges"])


def test_v03_living_wiki_multi_turn_ask_drill_and_xray_fix_prompt(tmp_path: Path):
    app = create_app(tmp_path / "v03_studio.db")
    client = TestClient(app)
    repo_id = _index_repo(client, FIXTURE_ROOT)

    # 1. Living Architecture Wiki with verified citations
    wiki_resp = client.get(f"/api/repos/{repo_id}/wiki")
    assert wiki_resp.status_code == 200
    wiki = wiki_resp.json()
    assert wiki["overview"]
    assert len(wiki["subsystems"]) >= 2
    assert len(wiki["top_tables"]) >= 1
    assert len(wiki["must_read_files"]) >= 2
    for sub in wiki["subsystems"]:
        assert all(c["verified"] is True for c in sub["key_files"])

    # 2. Multi-turn Ask-the-Atlas with pinned_node_ids & history
    ask1 = client.post(
        f"/api/repos/{repo_id}/ask",
        json={"question": "预约下单如何防超卖？", "persona": "engineer"},
    )
    assert ask1.status_code == 200
    ev1 = dict(_parse_sse(ask1.text))
    pinned = [n["id"] for n in ev1["subgraph"]["nodes"][:3]]

    ask2 = client.post(
        f"/api/repos/{repo_id}/ask",
        json={
            "question": "如果数据库写入失败会怎么回滚？",
            "persona": "engineer",
            "history": [
                {"role": "user", "content": "预约下单如何防超卖？"},
                {"role": "assistant", "content": ev1["answer"]["answer"]},
            ],
            "pinned_node_ids": pinned,
        },
    )
    assert ask2.status_code == 200
    ev2 = dict(_parse_sse(ask2.text))
    sub2_ids = {n["id"] for n in ev2["subgraph"]["nodes"]}
    assert any(pid in sub2_ids for pid in pinned)
    assert ev2["answer"]["answer"]

    # 3. 4-Level Source Interview Drill & live rubric grading
    drill_resp = client.get(f"/api/repos/{repo_id}/drill/topics")
    assert drill_resp.status_code == 200
    topics = drill_resp.json()["topics"]
    assert len(topics) >= 1
    first_topic = topics[0]
    assert len(first_topic["rounds"]) == 4
    assert first_topic["rounds"][0]["stage"].startswith("L1")
    assert first_topic["rounds"][3]["stage"].startswith("L4")

    eval_resp = client.post(
        f"/api/repos/{repo_id}/drill/evaluate",
        json={
            "topic_id": first_topic["id"],
            "round_level": 1,
            "user_answer": "该方法在控制层与下游服务之间解耦职责边界，通过上游入口调用并委托下游组件执行核心校验与持久化。",
        },
    )
    assert eval_resp.status_code == 200
    ev_data = eval_resp.json()
    assert 0 <= ev_data["overall_score"] <= 100
    assert set(ev_data["dimensions"].keys()) == {"architecture", "exception_handling", "code_grounding"}
    assert ev_data["feedback"]

    # 4. X-Ray Audit subgraph & Codex/Cursor Fix Prompt (and verify GET endpoints are NOT flagged as write API)
    audit = client.get(f"/api/repos/{repo_id}/audit", params={"refresh": True}).json()
    assert 35 <= audit["health_score"] <= 100
    for f in audit["findings"]:
        if f["category"] == "untested_write_api":
            assert not f["title"].startswith("零测试写库接口：GET ")

    if audit["findings"]:
        fid = audit["findings"][0]["id"]
        sub_resp = client.get(f"/api/repos/{repo_id}/audit/{fid}/graph")
        assert sub_resp.status_code == 200
        assert len(sub_resp.json()["nodes"]) >= 1

        fix_resp = client.post(f"/api/repos/{repo_id}/audit/{fid}/fix-prompt")
        assert fix_resp.status_code == 200
        assert "# CodeAtlas X-Ray 重构修复任务单" in fix_resp.json()["content"]
