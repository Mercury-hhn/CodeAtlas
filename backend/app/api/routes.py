from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse

from app.models import (
    AnnotateRequest,
    AskRequest,
    CreateWorkspaceRequest,
    CustomDrillRequest,
    DrillEvaluateRequest,
    ExplainRequest,
    ExportContextRequest,
    IndexRepoRequest,
    LlmSettingsUpdateRequest,
    LlmTestRequest,
    StarScriptRequest,
)
from app.services.source_service import PathSecurityError


def build_api_router() -> APIRouter:
    router = APIRouter(prefix="/api", tags=["codeatlas"])

    # ------------------------------------------------------------------
    # Health & Runtime LLM Settings
    # ------------------------------------------------------------------
    @router.get("/health")
    def health(request: Request) -> dict[str, object]:
        llm_pub = request.app.state.settings_service.get_public_llm_settings()
        return {
            "status": "ok",
            "version": "1.0.0",
            "engine": "sqlite+networkx+tree-sitter",
            "llm_configured": bool(llm_pub["configured"]),
            "llm_model": llm_pub["chat_model"] if llm_pub["configured"] else None,
        }

    @router.get("/settings/llm")
    def get_llm_settings(request: Request) -> dict[str, object]:
        return request.app.state.settings_service.get_public_llm_settings()

    @router.put("/settings/llm")
    def update_llm_settings(payload: LlmSettingsUpdateRequest, request: Request) -> dict[str, object]:
        updated = request.app.state.settings_service.update_llm_settings(
            provider_preset=payload.provider_preset,
            base_url=payload.base_url,
            api_key=payload.api_key,
            clear_api_key=payload.clear_api_key,
            chat_model=payload.chat_model,
            fast_model=payload.fast_model,
            enabled=payload.enabled,
        )
        request.app.state.llm_configured = bool(updated["configured"])
        return updated

    @router.post("/settings/llm/test")
    def test_llm_settings(payload: LlmTestRequest, request: Request) -> dict[str, object]:
        return request.app.state.settings_service.test_llm_connection(
            provider_preset=payload.provider_preset,
            base_url=payload.base_url,
            api_key=payload.api_key,
            chat_model=payload.chat_model,
        )

    @router.delete("/settings/cache")
    def clear_ai_cache(request: Request, repo_id: str | None = Query(default=None)) -> dict[str, object]:
        cleared = request.app.state.repo.clear_ai_cache(repo_id=repo_id)
        return {"cleared": cleared}

    # ------------------------------------------------------------------
    # Repositories & Indexing
    # ------------------------------------------------------------------
    @router.post("/repos/index")
    def index_repo(payload: IndexRepoRequest, request: Request) -> dict[str, object]:
        index_svc = request.app.state.index_service
        try:
            return index_svc.start_indexing(payload.root_path, payload.name)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/repos")
    def list_repos(request: Request) -> dict[str, object]:
        repos = request.app.state.repo.list_repos()
        return {"repos": repos, "total": len(repos)}

    @router.delete("/repos/{repo_id}")
    def delete_repo(repo_id: str, request: Request) -> dict[str, object]:
        deleted = request.app.state.repo.delete_repo(repo_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Repository not found")
        request.app.state.graph_service.invalidate_cache(repo_id)
        return {"deleted": True, "repo_id": repo_id}

    @router.get("/repos/{repo_id}/status")
    def repo_status(repo_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.index_service.get_status(repo_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # Hierarchical Graph, Impact, Source (with Click-to-Trace call_links)
    # ------------------------------------------------------------------
    @router.get("/repos/{repo_id}/graph")
    def repo_graph(
        repo_id: str,
        request: Request,
        level: str = Query(default="L1", pattern="^(L1|L2|L3|L1_MODULE|L2_FILE|L3_SYMBOL)$"),
        focus_id: str | None = Query(default=None),
        depth: int = Query(default=2, ge=1, le=3),
        include_heuristic: bool = Query(default=False),
        include_tests: bool = Query(default=False),
    ) -> dict[str, object]:
        try:
            return request.app.state.graph_service.get_graph(
                repo_id=repo_id,
                level=level,
                focus_id=focus_id,
                depth=depth,
                include_heuristic=include_heuristic,
                include_tests=include_tests,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/impact")
    def repo_impact(
        repo_id: str,
        request: Request,
        node_id: str = Query(..., min_length=1),
        depth: int = Query(default=3, ge=1, le=5),
        include_heuristic: bool = Query(default=False),
    ) -> dict[str, object]:
        try:
            return request.app.state.impact_service.analyze_impact(
                repo_id=repo_id,
                node_id=node_id,
                depth=depth,
                include_heuristic=include_heuristic,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/impact/git")
    def repo_git_impact(
        repo_id: str,
        request: Request,
        target: str = Query(default="working_tree", pattern="^(working_tree|staged|head_prev)$"),
        base: str | None = Query(default=None),
        head: str | None = Query(default=None),
        depth: int = Query(default=3, ge=1, le=5),
        include_heuristic: bool = Query(default=False),
    ) -> dict[str, object]:
        try:
            return request.app.state.git_impact_service.analyze_git_diff(
                repo_id=repo_id,
                target=target,
                base=base,
                head=head,
                depth=depth,
                include_heuristic=include_heuristic,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/file")
    def read_source_file(
        repo_id: str,
        request: Request,
        path: str = Query(..., min_length=1),
        start_line: int | None = Query(default=None, ge=1),
        end_line: int | None = Query(default=None, ge=1),
    ) -> dict[str, object]:
        repo_meta = request.app.state.repo.get_repo(repo_id)
        if not repo_meta:
            raise HTTPException(status_code=404, detail="Repository not found")
        try:
            data = request.app.state.source_service.read_file(
                repo_meta["root_path"],
                path,
                start_line=start_line,
                end_line=end_line,
            )
            file_nodes = request.app.state.repo.get_nodes_by_file(repo_id, data["path"])
            l2_file = next((n for n in file_nodes if n["level"] == "L2_FILE"), None)
            symbols = [n for n in file_nodes if n["level"] == "L3_SYMBOL"]
            data["file_node"] = l2_file
            data["symbols"] = symbols

            # V0.3 Click-to-Trace inside CodeViewer: attach resolved outgoing call targets per line!
            win_s, win_e = data["window"]
            ev_edges = request.app.state.repo.get_edges_by_evidence_file(
                repo_id, data["path"], include_heuristic=False
            )
            l3_edges = [
                e
                for e in ev_edges
                if e["level"] == "L3_SYMBOL"
                and e.get("evidence_line")
                and win_s <= int(e["evidence_line"]) <= win_e
            ]
            target_ids = {e["target_id"] for e in l3_edges}
            target_map = {
                n["id"]: n for n in request.app.state.repo.get_nodes_by_ids(repo_id, target_ids)
            }
            call_links = []
            seen_ln_tgt: set[tuple[int, str]] = set()
            for e in l3_edges:
                t = target_map.get(e["target_id"])
                if not t:
                    continue
                ln = int(e["evidence_line"])
                raw_tname = t["name"].split("(")[0]
                if (ln, raw_tname) in seen_ln_tgt:
                    continue
                seen_ln_tgt.add((ln, raw_tname))
                call_links.append(
                    {
                        "line": ln,
                        "token": raw_tname,
                        "target_id": t["id"],
                        "target_name": t["name"],
                        "target_kind": t["kind"],
                        "target_file": t.get("file_path"),
                        "target_start_line": t.get("start_line") or 1,
                        "edge_kind": e["kind"],
                    }
                )
            data["call_links"] = call_links
            return data
        except PathSecurityError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/search")
    def search_repo(
        repo_id: str,
        request: Request,
        q: str = Query(default=""),
        limit: int = Query(default=30, ge=1, le=100),
    ) -> dict[str, object]:
        repo_meta = request.app.state.repo.get_repo(repo_id)
        if not repo_meta:
            raise HTTPException(status_code=404, detail="Repository not found")
        items = request.app.state.repo.search_nodes(repo_id, q, limit=limit)
        return {"query": q, "items": items, "total": len(items)}

    @router.post("/repos/{repo_id}/explain")
    def explain_node(repo_id: str, payload: ExplainRequest, request: Request) -> StreamingResponse:
        if not request.app.state.repo.get_repo(repo_id):
            raise HTTPException(status_code=404, detail="Repository not found")
        if not request.app.state.repo.get_node(repo_id, payload.node_id):
            raise HTTPException(status_code=404, detail="Node not found")

        stream = request.app.state.explain_service.stream_explain_sse(
            repo_id=repo_id,
            node_id=payload.node_id,
            mode=payload.mode,
            persona=payload.persona,
            force_refresh=payload.force_refresh,
        )
        return StreamingResponse(
            stream,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.post("/repos/{repo_id}/annotate")
    def annotate_source(repo_id: str, payload: AnnotateRequest, request: Request) -> dict[str, object]:
        try:
            return request.app.state.annotate_service.annotate(
                repo_id=repo_id,
                path=payload.path,
                start_line=payload.start_line,
                end_line=payload.end_line,
                node_id=payload.node_id,
                persona=payload.persona,
                force_refresh=payload.force_refresh,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PathSecurityError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # Guided Tours, Multi-Turn Ask GPS, Data Lineage, Living Wiki, Drill & X-Ray
    # ------------------------------------------------------------------
    @router.get("/repos/{repo_id}/tours")
    def get_repo_tours(
        repo_id: str,
        request: Request,
        refresh: bool = Query(default=False),
    ) -> dict[str, object]:
        try:
            tours = request.app.state.tour_service.get_or_build_tours(repo_id, force_refresh=refresh)
            return {"repo_id": repo_id, "tours": tours, "total": len(tours)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/repos/{repo_id}/ask")
    def ask_atlas(repo_id: str, payload: AskRequest, request: Request) -> StreamingResponse:
        if not request.app.state.repo.get_repo(repo_id):
            raise HTTPException(status_code=404, detail="Repository not found")
        stream = request.app.state.ask_service.stream_ask_sse(
            repo_id=repo_id,
            question=payload.question,
            persona=payload.persona,
            history=payload.history,
            pinned_node_ids=payload.pinned_node_ids,
        )
        return StreamingResponse(
            stream,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.get("/repos/{repo_id}/data/tables")
    def list_data_tables(repo_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.data_lineage_service.list_data_assets(repo_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/data/lineage")
    def get_data_lineage(
        repo_id: str,
        request: Request,
        table_id: str | None = Query(default=None),
    ) -> dict[str, object]:
        try:
            return request.app.state.data_lineage_service.get_table_lineage(repo_id, table_id=table_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/wiki")
    def get_repo_wiki(
        repo_id: str,
        request: Request,
        refresh: bool = Query(default=False),
    ) -> dict[str, object]:
        try:
            return request.app.state.wiki_service.get_or_build_wiki(repo_id, force_refresh=refresh)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/drill/topics")
    def list_drill_topics(repo_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.drill_service.list_drill_topics(repo_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/repos/{repo_id}/drill/evaluate")
    def evaluate_drill_answer(repo_id: str, payload: DrillEvaluateRequest, request: Request) -> dict[str, object]:
        try:
            return request.app.state.drill_service.evaluate_answer(
                repo_id,
                topic_id=payload.topic_id,
                round_level=payload.round_level,
                user_answer=payload.user_answer,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/audit")
    def audit_repo(
        repo_id: str,
        request: Request,
        refresh: bool = Query(default=False),
    ) -> dict[str, object]:
        try:
            return request.app.state.audit_service.run_or_get_audit(repo_id, force_refresh=refresh)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/audit/{finding_id}/graph")
    def audit_finding_graph(repo_id: str, finding_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.audit_service.get_finding_subgraph(repo_id, finding_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/repos/{repo_id}/audit/{finding_id}/fix-prompt")
    def audit_fix_prompt(repo_id: str, finding_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.audit_service.generate_fix_prompt(repo_id, finding_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # V0.4 Git Commit Comparison (Architecture Diff), PR Gate & Evolution Hotspots
    # ------------------------------------------------------------------
    @router.get("/repos/{repo_id}/git/commits")
    def list_git_commits(
        repo_id: str,
        request: Request,
        limit: int = Query(default=40, ge=1, le=120),
    ) -> dict[str, object]:
        try:
            return request.app.state.git_evolution_service.list_commits(repo_id, limit=limit)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/git/compare")
    def compare_git_commits(
        repo_id: str,
        request: Request,
        base: str = Query(..., min_length=1),
        head: str = Query(default="HEAD", min_length=1),
    ) -> dict[str, object]:
        try:
            return request.app.state.git_evolution_service.compare_commits(
                repo_id, base_ref=base, head_ref=head
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/git/compare/file")
    def compare_git_file_diff(
        repo_id: str,
        request: Request,
        base: str = Query(..., min_length=1),
        head: str = Query(default="HEAD", min_length=1),
        path: str = Query(..., min_length=1),
    ) -> dict[str, object]:
        try:
            return request.app.state.git_evolution_service.get_commit_file_diff(
                repo_id, base_ref=base, head_ref=head, rel_path=path
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/git/hotspots")
    def git_evolution_hotspots(
        repo_id: str,
        request: Request,
        days: int = Query(default=180, ge=7, le=1825),
        max_commits: int = Query(default=300, ge=10, le=1000),
    ) -> dict[str, object]:
        try:
            return request.app.state.git_evolution_service.get_git_hotspots(
                repo_id, days=days, max_commits=max_commits
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/repos/{repo_id}/export/context")
    def export_context(repo_id: str, payload: ExportContextRequest, request: Request) -> dict[str, object]:
        try:
            return request.app.state.export_service.export_context(
                repo_id=repo_id,
                mode=payload.mode,
                node_ids=payload.node_ids,
                fmt=payload.format,
                title=payload.title,
                git_target=payload.git_target,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # V1.0: State-Machine Lineage, Incremental Watch, Custom Drill & STAR,
    #       Multi-Repo Federation & Single-File Offline Interactive HTML Report
    # ------------------------------------------------------------------
    @router.get("/repos/{repo_id}/data/states")
    def list_state_fields(repo_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.data_lineage_service.list_state_fields(repo_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/data/state-machine")
    def get_state_machine(
        repo_id: str,
        request: Request,
        field: str | None = Query(default=None),
    ) -> dict[str, object]:
        try:
            return request.app.state.data_lineage_service.get_state_machine_lineage(repo_id, field=field)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/repos/{repo_id}/sync")
    def incremental_sync_repo(repo_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.index_service.incremental_sync(repo_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/repos/{repo_id}/watch/start")
    def start_watch_repo(repo_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.index_service.start_watch(repo_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/repos/{repo_id}/watch/stop")
    def stop_watch_repo(repo_id: str, request: Request) -> dict[str, object]:
        return request.app.state.index_service.stop_watch(repo_id)

    @router.get("/repos/{repo_id}/watch/status")
    def watch_status_repo(repo_id: str, request: Request) -> dict[str, object]:
        return request.app.state.index_service.get_watch_status(repo_id)

    @router.post("/repos/{repo_id}/drill/custom")
    def create_custom_drill(repo_id: str, payload: CustomDrillRequest, request: Request) -> dict[str, object]:
        try:
            return request.app.state.drill_service.create_custom_topic(repo_id, payload.node_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/drill/history")
    def get_drill_history(repo_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.drill_service.get_drill_history(repo_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/repos/{repo_id}/drill/star-script")
    def generate_star_script(repo_id: str, payload: StarScriptRequest, request: Request) -> dict[str, object]:
        try:
            return request.app.state.drill_service.generate_star_script(repo_id, topic_id=payload.topic_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/repos/{repo_id}/export/html-report")
    def export_standalone_html_report(
        repo_id: str,
        request: Request,
        download: bool = Query(default=False),
    ):
        try:
            res = request.app.state.report_export_service.build_standalone_html(repo_id)
            if download:
                return HTMLResponse(
                    content=res["html"],
                    headers={"Content-Disposition": f'attachment; filename="{res["filename"]}"'},
                )
            return res
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/workspaces")
    def list_workspaces(request: Request) -> dict[str, object]:
        items = request.app.state.federation_service.list_workspaces()
        return {"workspaces": items, "total": len(items)}

    @router.post("/workspaces")
    def create_workspace(payload: CreateWorkspaceRequest, request: Request) -> dict[str, object]:
        try:
            return request.app.state.federation_service.create_workspace(
                name=payload.name, repo_ids=payload.repo_ids, description=payload.description
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/workspaces/{workspace_id}/graph")
    def get_workspace_graph(workspace_id: str, request: Request) -> dict[str, object]:
        try:
            return request.app.state.federation_service.get_federated_graph(workspace_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.delete("/workspaces/{workspace_id}")
    def delete_workspace(workspace_id: str, request: Request) -> dict[str, object]:
        deleted = request.app.state.federation_service.delete_workspace(workspace_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Workspace not found")
        return {"deleted": True, "workspace_id": workspace_id}

    return router
