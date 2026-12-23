from __future__ import annotations

from pathlib import Path

from app.parser.java_parser import parse_java
from app.parser.python_parser import parse_python
from app.parser.scanner import scan_repository
from app.parser.ts_vue_parser import parse_ts_js, parse_vue_sfc

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "sample_polyglot"


def test_scanner_respects_gitignore_and_excludes_vendor():
    files = scan_repository(FIXTURE_ROOT)
    rel_paths = {f.rel_path for f in files}

    assert "ignored_dir/skip_me.py" not in rel_paths
    assert "node_modules/fake_pkg/index.js" not in rel_paths
    assert "backend-java/src/main/java/com/atlas/order/OrderController.java" in rel_paths
    assert "service-python/app/routes.py" in rel_paths
    assert "web-ts/src/api/orderApi.ts" in rel_paths
    assert "web-vue/src/views/OrderDashboard.vue" in rel_paths


def test_java_parser_extracts_spring_endpoints_and_calls():
    ctrl_rel = "backend-java/src/main/java/com/atlas/order/OrderController.java"
    ctrl_text = (FIXTURE_ROOT / ctrl_rel).read_text(encoding="utf-8")
    parsed = parse_java(ctrl_rel, ctrl_text)

    assert parsed.package_name == "com.atlas.order"
    endpoints = [s for s in parsed.symbols if s.kind == "endpoint"]
    assert len(endpoints) == 1
    ep = endpoints[0]
    assert ep.name == "createOrder"
    assert ep.http_method == "POST"
    assert ep.route == "/api/orders/submit"
    assert ep.param_count == 2

    # Check field-typed receiver call
    submit_calls = [c for c in parsed.calls if c.callee_name == "submitOrder"]
    assert len(submit_calls) == 1
    assert submit_calls[0].receiver == "orderService"
    assert submit_calls[0].receiver_type == "OrderService"

    impl_rel = "backend-java/src/main/java/com/atlas/order/OrderServiceImpl.java"
    impl_parsed = parse_java(impl_rel, (FIXTURE_ROOT / impl_rel).read_text(encoding="utf-8"))
    cls = next(s for s in impl_parsed.symbols if s.name == "OrderServiceImpl")
    assert "OrderService" in cls.interfaces
    assert any(c.callee_name == "reserveSlot" and c.receiver_type == "InventoryGuard" for c in impl_parsed.calls)


def test_python_parser_extracts_fastapi_routes_and_calls():
    routes_rel = "service-python/app/routes.py"
    parsed = parse_python(routes_rel, (FIXTURE_ROOT / routes_rel).read_text(encoding="utf-8"))

    endpoints = [s for s in parsed.symbols if s.kind == "endpoint"]
    assert len(endpoints) == 1
    assert endpoints[0].name == "evaluate_order_risk"
    assert endpoints[0].http_method == "POST"
    assert endpoints[0].route == "/api/risk/evaluate"
    assert any(c.callee_name == "compute_risk_score" for c in parsed.calls)

    analytics_rel = "service-python/app/analytics.py"
    a_parsed = parse_python(analytics_rel, (FIXTURE_ROOT / analytics_rel).read_text(encoding="utf-8"))
    assert any(s.kind == "class" and s.name == "RiskScorer" for s in a_parsed.symbols)
    assert any(c.callee_name == "score" and c.receiver_type == "RiskScorer" for c in a_parsed.calls)


def test_ts_parser_extracts_imports_functions_arrows_and_urls():
    api_rel = "web-ts/src/api/orderApi.ts"
    parsed = parse_ts_js(api_rel, (FIXTURE_ROOT / api_rel).read_text(encoding="utf-8"))

    assert any(i.module == "../utils/orderHelpers" and i.imported_name == "validateOrderPayload" for i in parsed.imports)
    assert any(s.name == "submitOrderApi" and s.is_exported for s in parsed.symbols)
    assert any(s.name == "fetchRisk" for s in parsed.symbols)
    assert any(u.url_path == "/api/orders/submit" for u in parsed.url_references)
    assert any(u.url_path == "/api/risk/evaluate" for u in parsed.url_references)

    helper_rel = "web-ts/src/utils/orderHelpers.ts"
    h_parsed = parse_ts_js(helper_rel, (FIXTURE_ROOT / helper_rel).read_text(encoding="utf-8"))
    names = {s.name for s in h_parsed.symbols}
    assert {"OrderPayload", "validateOrderPayload", "formatAmount"}.issubset(names)


def test_vue_sfc_parser_exact_line_offset_calibration():
    vue_rel = "web-vue/src/views/OrderDashboard.vue"
    vue_text = (FIXTURE_ROOT / vue_rel).read_text(encoding="utf-8")
    lines = vue_text.splitlines()
    parsed = parse_vue_sfc(vue_rel, vue_text)

    # Commented fake <script> inside HTML comment must be ignored
    assert not any(s.name == "fakeCommentedScript" for s in parsed.symbols)

    # Verify exact 1-based line numbers against actual source text
    fn_sym = next(s for s in parsed.symbols if s.name == "handleCreateOrder")
    assert "async function handleCreateOrder" in lines[fn_sym.start_line - 1]
    assert lines[fn_sym.end_line - 1].strip() == "}"

    imp_submit = next(i for i in parsed.imports if i.imported_name == "submitOrderApi")
    assert "submitOrderApi" in lines[imp_submit.line - 1]

    call_validate = next(c for c in parsed.calls if c.callee_name == "validateOrderPayload")
    assert "validateOrderPayload" in lines[call_validate.line - 1]

    call_submit = next(c for c in parsed.calls if c.callee_name == "submitOrderApi")
    assert "submitOrderApi" in lines[call_submit.line - 1]
