from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from app.db.repository import AtlasRepository, utc_now_iso
from app.services.audit_service import AuditService
from app.services.data_lineage_service import DataLineageService
from app.services.git_evolution_service import GitEvolutionService
from app.services.tour_service import TourService
from app.services.wiki_service import WikiService

HTML_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>__TITLE__</title>
<style>
:root,[data-theme="light"]{--bg:#f5f6f8;--dot:#d5dae3;--sf:#ffffff;--sub:#f9fafb;--bd:#e4e7ec;--t1:#101828;--t2:#475467;--t3:#98a2b3;--ac:#1d4ed8;--ac-s:#eff6ff;--ac-b:#bfdbfe;--ok:#059669;--ok-s:#ecfdf5;--wn:#d97706;--wn-s:#fffbeb;--dg:#dc2626;--dg-s:#fef2f2}
[data-theme="dark"]{--bg:#0c0d10;--dot:#23262e;--sf:#13151a;--sub:#181b22;--bd:#252932;--t1:#f3f4f6;--t2:#9ca3af;--t3:#6b7280;--ac:#3b82f6;--ac-s:rgba(59,130,246,.14);--ac-b:rgba(59,130,246,.35);--ok:#34d399;--ok-s:rgba(52,211,153,.12);--wn:#fbbf24;--wn-s:rgba(251,191,36,.12);--dg:#f87171;--dg-s:rgba(248,113,113,.12)}
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei UI",Inter,sans-serif;background-color:var(--bg);background-image:radial-gradient(var(--dot) 1px,transparent 1px);background-size:20px 20px;color:var(--t1);font-size:13px;line-height:1.6}
code,.mono{font-family:"JetBrains Mono",Consolas,monospace;font-size:11.5px}
header{position:sticky;top:0;z-index:20;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 24px;background:var(--sf);border-bottom:1px solid var(--bd)}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:15px}
.badge{padding:2px 8px;border-radius:99px;font-size:11px;font-weight:600;background:var(--ac-s);color:var(--ac);border:1px solid var(--ac-b)}
.tabs{display:flex;gap:4px;background:var(--sub);padding:3px;border-radius:9px;border:1px solid var(--bd);flex-wrap:wrap}
.tab{border:0;background:transparent;color:var(--t2);padding:5px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:500}
.tab.active{background:var(--sf);color:var(--t1);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.06)}
.wrap{max-width:1120px;margin:24px auto;padding:0 20px 64px}
.card{background:var(--sf);border:1px solid var(--bd);border-radius:12px;padding:20px;margin-bottom:16px;box-shadow:0 1px 3px rgba(16,24,40,.05)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:10px;margin-top:14px}
.kpi{background:var(--sub);border:1px solid var(--bd);border-radius:9px;padding:10px 12px}
.kpi .l{font-size:11px;color:var(--t3)}.kpi .v{font-size:18px;font-weight:700;margin-top:2px}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px}
.pill{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:6px;font-size:11px;background:var(--sub);border:1px solid var(--bd);color:var(--t2);margin:2px}
.pill.ac{background:var(--ac-s);border-color:var(--ac-b);color:var(--ac)}
.pill.ok{background:var(--ok-s);color:var(--ok);border-color:transparent}
.pill.wn{background:var(--wn-s);color:var(--wn);border-color:transparent}
.pill.dg{background:var(--dg-s);color:var(--dg);border-color:transparent}
.step{display:flex;gap:12px;padding:10px 12px;border:1px solid var(--bd);border-radius:9px;background:var(--sub);margin-bottom:8px}
.step-n{width:22px;height:22px;border-radius:99px;background:var(--ac);color:#fff;font-size:11px;font-weight:700;display:grid;place-items:center;flex-shrink:0}
table{width:100%;border-collapse:collapse;font-size:12px}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--bd)}th{color:var(--t3);font-weight:600;background:var(--sub)}
.btn{border:1px solid var(--bd);background:var(--sf);color:var(--t1);padding:5px 10px;border-radius:7px;cursor:pointer;font-size:12px}
</style>
</head>
<body>
<header>
  <div class="brand">
    <span>CodeAtlas</span>
    <span class="badge">离线交互报告 v1.0</span>
    <span id="repoTitle" style="font-weight:600;color:var(--t2);font-size:13px"></span>
  </div>
  <nav class="tabs" id="navTabs"></nav>
  <button class="btn" id="themeBtn" type="button">切换暗色</button>
</header>
<main class="wrap" id="app"></main>
<script>
const DATA = __DATA_JSON__;
document.getElementById('repoTitle').textContent = DATA.repo.name + ' · 生成于 ' + DATA.generated_at;
const TABS = [
  ['overview','架构百科'],
  ['tours','核心业务主链路 (' + DATA.tours.length + ')'],
  ['data','数据表与状态机 (' + DATA.assets.length + ')'],
  ['audit','X-Ray 体检 (' + DATA.audit.health_score + '/100)'],
  ['hotspots','Git 演化热点 (' + DATA.hotspots.items.length + ')']
];
let activeTab = 'overview';
let activeTourIdx = 0;

function esc(s){return String(s??'').replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}

function renderNav(){
  const nav = document.getElementById('navTabs');
  nav.innerHTML = TABS.map(([k,l])=>`<button class="tab ${activeTab===k?'active':''}" onclick="setTab('${k}')">${esc(l)}</button>`).join('');
}
window.setTab = function(k){ activeTab = k; renderNav(); renderBody(); };
window.setTour = function(i){ activeTourIdx = i; renderBody(); };

function renderBody(){
  const root = document.getElementById('app');
  const w = DATA.wiki;
  if(activeTab === 'overview'){
    root.innerHTML = `
      <div class="card">
        <h2 style="margin:0 0 8px">${esc(w.repo_name)} · 项目架构总览</h2>
        <div class="mono" style="color:var(--t3);margin-bottom:10px">${esc(w.root_path)}</div>
        <p style="margin:0 0 12px;color:var(--t2)">${esc(w.overview)}</p>
        <div>${(w.tech_stack||[]).map(t=>`<span class="pill ac">${esc(t)}</span>`).join('')}</div>
        <div class="kpis">
          <div class="kpi"><div class="l">业务域模块</div><div class="v mono">${w.stats.modules}</div></div>
          <div class="kpi"><div class="l">源码文件</div><div class="v mono">${w.stats.files}</div></div>
          <div class="kpi"><div class="l">对外接口</div><div class="v mono">${w.stats.endpoints}</div></div>
          <div class="kpi"><div class="l">SQL 数据表</div><div class="v mono">${w.stats.tables}</div></div>
          <div class="kpi"><div class="l">Redis 原语</div><div class="v mono">${w.stats.caches}</div></div>
          <div class="kpi"><div class="l">X-Ray 健康分</div><div class="v mono" style="color:${w.stats.health_score>=80?'var(--ok)':w.stats.health_score>=60?'var(--wn)':'var(--dg)'}">${w.stats.health_score}/100</div></div>
        </div>
      </div>
      <div class="card">
        <h3 style="margin:0 0 12px">子系统职责矩阵 (${w.subsystems.length})</h3>
        <div class="grid2">
          ${w.subsystems.map(s=>`<div style="border:1px solid var(--bd);border-radius:10px;padding:12px;background:var(--sub)">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong class="mono">${esc(s.name)}</strong>
              <span class="pill">${esc(s.language.toUpperCase())} · ${s.file_count} 文件</span>
            </div>
            <p style="margin:6px 0 8px;color:var(--t2);font-size:12px">${esc(s.summary)}</p>
            <div>${(s.key_files||[]).map(kf=>`<span class="pill ac mono">${esc(kf.label)}</span>`).join('')}</div>
          </div>`).join('')}
        </div>
      </div>
      <div class="card">
        <h3 style="margin:0 0 12px">关键工程机制与必读源码锚点</h3>
        ${(w.mechanisms||[]).map(m=>`<div style="margin-bottom:10px;padding:12px;border:1px solid var(--bd);border-radius:9px;background:var(--sub)">
          <div style="display:flex;justify-content:space-between"><strong>${esc(m.title)}</strong><span class="mono" style="color:var(--t3)">命中 ${m.hit_count} 符号</span></div>
          <div style="color:var(--t2);font-size:12px;margin:4px 0 6px">${esc(m.description)}</div>
          <div>${(m.citations||[]).map(c=>`<span class="pill ac mono">${esc(c.label)}</span>`).join('')}</div>
        </div>`).join('')}
      </div>`;
  } else if(activeTab === 'tours'){
    const t = DATA.tours[activeTourIdx] || DATA.tours[0];
    root.innerHTML = `
      <div class="card">
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px">
          ${DATA.tours.map((tr,idx)=>`<button class="btn" style="${idx===activeTourIdx?'border-color:var(--ac);background:var(--ac-s);color:var(--ac);font-weight:600':''}" onclick="setTour(${idx})">${esc(tr.title)} (${tr.steps.length}步)</button>`).join('')}
        </div>
        ${t ? `<h3 style="margin:0 0 4px">${esc(t.title)}</h3><p style="margin:0 0 14px;color:var(--t2)">${esc(t.description)}</p>
          ${t.steps.map(st=>`<div class="step">
            <div class="step-n mono">${st.step}</div>
            <div style="flex:1;min-width:0">
              <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap">
                <strong>${esc(st.title)}</strong>
                <span class="mono" style="color:var(--ac)">${esc(st.file_path||st.kind)}${st.start_line?':L'+st.start_line:''}</span>
              </div>
              <div style="color:var(--t2);margin-top:4px">${esc(st.narrative_beginner)}</div>
              <div style="color:var(--t3);font-size:12px;margin-top:3px">工程师视角：${esc(st.narrative_engineer)}</div>
            </div>
          </div>`).join('')}` : '<p>暂无主链路导览</p>'}
      </div>`;
  } else if(activeTab === 'data'){
    root.innerHTML = `
      <div class="card">
        <h3 style="margin:0 0 10px">核心 SQL 数据表与 Redis 资产 (Top ${DATA.assets.length})</h3>
        <table><thead><tr><th>资产名</th><th>类型</th><th>写入方 (W)</th><th>读取方 (R)</th><th>总触点</th></tr></thead><tbody>
          ${DATA.assets.map(a=>`<tr><td class="mono"><strong>${esc(a.name)}</strong></td><td><span class="pill ${a.kind==='table'?'wn':'ok'}">${a.kind.toUpperCase()}</span></td><td class="mono">${a.writers_count}</td><td class="mono">${a.readers_count}</td><td class="mono">${a.total_touchpoints}</td></tr>`).join('')}
        </tbody></table>
      </div>
      <div class="card">
        <h3 style="margin:0 0 10px">字段级状态机流转发现 (${DATA.state_fields.length} 个状态字段)</h3>
        <div class="grid2">
          ${DATA.state_fields.map(sf=>`<div style="border:1px solid var(--bd);border-radius:10px;padding:12px;background:var(--sub)">
            <div style="display:flex;justify-content:space-between"><strong class="mono">${esc(sf.field)}</strong><span class="mono" style="color:var(--t3)">W:${sf.writers_count} / R:${sf.readers_count}</span></div>
            <div style="margin-top:6px">${(sf.states||[]).map(v=>`<span class="pill ac mono">${esc(v)}</span>`).join('')}</div>
          </div>`).join('')}
        </div>
      </div>`;
  } else if(activeTab === 'audit'){
    const a = DATA.audit;
    root.innerHTML = `
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px">
          <div><h3 style="margin:0">Architecture X-Ray 静态体检报告</h3><div style="color:var(--t2)">共发现 ${a.total_findings} 条零误报风险项</div></div>
          <div class="mono" style="font-size:26px;font-weight:800;color:${a.health_score>=80?'var(--ok)':a.health_score>=60?'var(--wn)':'var(--dg)'}">${a.health_score}/100</div>
        </div>
        <div style="margin-top:14px">
          ${a.findings.map(f=>`<div style="border:1px solid var(--bd);border-radius:10px;padding:12px;margin-bottom:8px;background:var(--sub)">
            <div style="display:flex;justify-content:space-between;gap:8px"><strong>${esc(f.title)}</strong><span class="pill ${f.severity==='high'?'dg':f.severity==='medium'?'wn':''} mono">${f.severity.toUpperCase()}</span></div>
            <div style="color:var(--t2);margin:4px 0 6px">${esc(f.summary)}</div>
            <div>${(f.evidence||[]).map(e=>`<span class="pill ac mono">${esc(e.label)}</span>`).join('')}</div>
          </div>`).join('')}
        </div>
      </div>`;
  } else {
    const h = DATA.hotspots;
    root.innerHTML = `
      <div class="card">
        <h3 style="margin:0 0 6px">Git 演化热点：改频 (Churn) × 扇入 (Fan-in)</h3>
        <div style="color:var(--t3);margin-bottom:12px">${esc(h.window_label)} · 扫描 ${h.commits_scanned} 次提交</div>
        <table><thead><tr><th>源码文件</th><th>修改次数</th><th>扇入入度</th><th>代码行数</th><th>风险指数</th><th>最近修改</th></tr></thead><tbody>
          ${h.items.map(it=>`<tr><td class="mono"><strong>${esc(it.name)}</strong><div style="color:var(--t3);font-size:10.5px">${esc(it.file_path)}</div></td><td class="mono">${it.churn_commits}</td><td class="mono">${it.fan_in}</td><td class="mono">${it.loc}</td><td class="mono"><span class="pill ${it.quadrant==='critical_hotspot'?'dg':it.quadrant==='active_feature'?'wn':'ac'}">${it.hotspot_score}</span></td><td class="mono">${esc(it.last_modified)}</td></tr>`).join('')}
        </tbody></table>
      </div>`;
  }
}

document.getElementById('themeBtn').onclick = function(){
  const cur = document.documentElement.getAttribute('data-theme');
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  this.textContent = next === 'dark' ? '切换浅色' : '切换暗色';
};
renderNav();
renderBody();
</script>
</body>
</html>
"""


class ReportExportService:
    """
    V1.0 Self-Contained Interactive Single-File HTML Architecture Report Generator.
    Produces a zero-dependency `.html` artifact that works offline in any browser.
    """

    def __init__(
        self,
        repo: AtlasRepository,
        wiki_service: WikiService,
        tour_service: TourService,
        data_lineage_service: DataLineageService,
        audit_service: AuditService,
        git_evolution_service: GitEvolutionService,
    ) -> None:
        self.repo = repo
        self.wiki_service = wiki_service
        self.tour_service = tour_service
        self.data_lineage_service = data_lineage_service
        self.audit_service = audit_service
        self.git_evolution_service = git_evolution_service

    def build_standalone_html(self, repo_id: str) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        wiki = self.wiki_service.get_or_build_wiki(repo_id, force_refresh=False)
        tours = self.tour_service.get_or_build_tours(repo_id, force_refresh=False)
        assets = self.data_lineage_service.list_data_assets(repo_id)
        state_fields = self.data_lineage_service.list_state_fields(repo_id)
        audit = self.audit_service.run_or_get_audit(repo_id, force_refresh=False)
        try:
            hotspots = self.git_evolution_service.get_git_hotspots(repo_id, days=180)
        except Exception:
            hotspots = {"window_label": "非 Git 仓库", "commits_scanned": 0, "items": []}

        safe_repo_dir = Path(repo_meta["root_path"]).name or repo_meta["name"]
        wiki_sanitized = {**wiki, "root_path": safe_repo_dir}

        payload = {
            "generated_at": utc_now_iso()[:19].replace("T", " ") + " UTC",
            "repo": {
                "name": repo_meta["name"],
                "root_path": safe_repo_dir,
                "file_count": repo_meta["file_count"],
                "node_count": repo_meta["node_count"],
                "edge_count": repo_meta["edge_count"],
                "languages": repo_meta.get("languages") or {},
            },
            "wiki": wiki_sanitized,
            "tours": tours[:6],
            "assets": assets["assets"][:30],
            "state_fields": state_fields["fields"][:12],
            "audit": audit,
            "hotspots": {
                "window_label": hotspots.get("window_label", ""),
                "commits_scanned": hotspots.get("commits_scanned", 0),
                "items": hotspots.get("items", [])[:20],
            },
        }

        safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
        title = html.escape(f"CodeAtlas 架构交互报告 — {repo_meta['name']}")
        slug = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in repo_meta["name"]).strip("_") or "repo"
        filename = f"CodeAtlas_Report_{slug}.html"

        html_doc = HTML_TEMPLATE.replace("__TITLE__", title).replace("__DATA_JSON__", safe_json)
        return {
            "repo_id": repo_id,
            "filename": filename,
            "html": html_doc,
            "byte_size": len(html_doc.encode("utf-8")),
        }
