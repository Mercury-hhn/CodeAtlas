# PRD：CodeAtlas V0.2 — 从「静态图谱浏览器」升级为「全栈代码认知与改动风控工作台」

> **项目代号**：`CodeAtlas`  
> **文档版本**：`V0.2`（基于 V0.1 真实大仓运行复盘的深度重构方案）  
> **项目目录**：`./CodeAtlas`  
> **核心定位**：**新手 5 分钟走通陌生大仓业务主链路，老手 10 秒看清跨栈改动影响面并喂给 AI Coding Agent**

---

## 一、V0.1 深度复盘：为什么会陷入「不会用的用不明白，会用的也不会用」？

在 V0.1 真实接入中型 Java/Vue 项目（约 460 文件）与大型多栈项目（约 1,080 文件）并实际操作后，暴露出代码图谱类工具最典型的**「产品夹心层陷阱」**：

| 痛点维度 | V0.1 实测暴露的真实问题 | 为什么导致用户流失 |
| --- | --- | --- |
| **1. 冷启动无叙事（劝退新手）** | 打开大型仓库直接丢出 14 个抽象模块盒子（含数百文件 `other` 黑洞）和密密麻麻连线；进到 L3 看到多个同名重载节点。 | 新手/刚接手项目的同学/Vibe Coder 根本不知道从哪个盒子点起，也不知道业务主流程在哪。 |
| **2. 机械静态摘要 ≠ 理解代码（劝退新手）** | 前端没有 API Key 设置入口；默认离线兜底只能输出 `"方法 chat：接收 6 个参数；被 5 处上游调用；调用 replayResponse"`。 | 这是**语法统计**不是**业务语义**；用户看不懂“为什么这样设计、核心防线在哪里”。 |
| **3. 单语言调用图干不过 IDE（劝退老手）** | 老手手里早有 IntelliJ IDEA / VS Code 的精确 `Find Usages`、`Call Hierarchy`，静态 AST 符号跳转在单语言内精度天然不如编译器。 | 如果只能看“方法 A 调方法 B”，资深开发者没有理由切出 IDE 打开一个网页。 |
| **4. 跨栈断层 & 缺少数据层（深度不够）** | V0.1 缺少 `Vue/Axios → Spring/FastAPI 路由` 的深度契约对齐，也看不到 `Mapper → MyBatis XML → SQL 表 / Redis Key` 的数据读写血缘。 | 真正让人头疼的恰恰是 **IDE 的盲区**：前端按钮到底调了哪个后端接口？改了某个 Service 会动到哪几张核心表和缓存锁？ |
| **5. 脱离真实研发工作流（用完即走）** | 影响面沙盘只能手动选“单个函数假设修改”；看完图谱后无法把结构化上下文带回 Cursor / Codex / Claude Code 或 PR 评审流程。 | 工程师不是为了“欣赏架构图”才用工具，而是在**接手项目、审查 AI 改动的 Git Diff、准备给 Agent 喂上下文、排查架构债**时才用。 |

---

## 二、V0.2 破局战略：双人群价值闭环 + 统一深度底座

V0.2 不做功能的盲目堆砌，而是围绕**「同一套深度全栈图谱引擎」**，向上长出两条高差异化、不可被普通 IDE 或聊天机器人替代的价值主线：

```text
                       ┌─────────────────────────────────────────────┐
                       │     CodeAtlas V0.2 统一交互工作台 + MCP      │
                       └───────────────┬──────────────┬──────────────┘
                                       │              │
          ┌────────────────────────────▼───┐      ┌───▼────────────────────────────┐
          │  面向「新手 / 接手者 / 面试复盘」  │      │  面向「老手 / 架构师 / Agent 用户」│
          │  1. 自动主链路步进导览 (Tour)     │      │  1. Git Diff 真实改动影响面沙盘   │
          │  2.「问图谱」自然语言 GPS 路径定位 │      │  2. 架构 X-Ray 坏味道与裸奔接口审计│
          │  3. 大白话/工程师双语级虚拟注释   │      │  3. 一键导出 Agent Context / MCP  │
          └────────────────────────────┬───┘      └───┬────────────────────────────┘
                                       │              │
                       ┌───────────────▼──────────────▼───────────────┐
                       │         全栈深度静态引擎 2.0（突破 IDE 盲区）   │
                       │  • 重载消歧 + Spring/Dubbo 跨模块 Bean 注入    │
                       │  • 前端↔后端 HTTP 契约缝合 (CALLS_API)         │
                       │  • MyBatis XML / SQL 表 / Redis 数据血缘节点   │
                       │  • 业务域语义 L1 聚类（消灭 300 文件 other 桶）│
                       └──────────────────────────────────────────────┘
```

### V0.1 → V0.2 能力代际跃迁对比

| 维度 | V0.1（已完成底座） | V0.2（深度升级目标） |
| --- | --- | --- |
| **LLM 配置体验** | 只能手改 `backend/.env`，前端无入口 | **右上角可视化「AI 模型配置中心」**：多厂商预设、一键测试连通、热生效、双模型路由（快模型注释 / 强模型问答）、Token 与缓存观测 |
| **图谱深度** | L1/L2/L3 代码符号级 | **全栈五维血缘**：`页面/组件 → API 封装 → 后端路由 → 业务 Service → SQL 表 / Redis Key`，支持方法重载参数签名消歧 |
| **新手入口** | 直接丢进 14 个模块盒子 | **项目全景导览（Auto Tour）**自动提炼 Top 3–5 条核心业务链路，支持 `Step 1 → N` 播放式步进走读 +「大白话 / 工程师」双视角 |
| **探索方式** | 靠猜目录名双击 + 关键词搜索 | **「问图谱」GraphRAG GPS**：自然语言提问，直接点亮画布真实子图路径 + 生成带行号强校验的结构化时序卡片 |
| **改动影响面** | 只能选单节点“假设修改” | **真实 Git Diff / Commit / 分支影响面**：精确映射改动行到 L3 符号，列出波及的前端页、后端接口、数据表与必跑测试 |
| **架构洞察** | 仅展示入度/出度 | **Architecture X-Ray 体检**：自动揪出循环依赖、分层越权、零测试高危写库接口、高扇入热点、前后端悬空接口 |
| **外部生态联动** | 孤立网页工具 | **一键「Copy for Codex/Cursor」上下文包** + 导出 `ARCHITECTURE.md` / Mermaid 时序图 + **本地 MCP Server** 供 Coding Agent 主动调用 |

### 明确不做（V0.2 范围护栏）
- 不做云端多租户账号、团队 SaaS 权限或代码托管；始终坚持**纯本地优先、代码零上传（LLM 仅在用户主动配置 Key 且触发 AI 能力时按最小切片调用）**。
- 不做在线 IDE 代码编辑器（坚持只读观察与分析，不与 VS Code / IDEA 抢编辑场景）。
- 不做动态 APM 链路追踪或运行时字节码插桩（保持零侵入静态 + Git 分析优势）。

---

## 三、核心功能规格明细（FR-V0.2）

### 模块 A（P0 必做）：可视化 AI 模型配置中心 & 双视角语义理解
> 彻底解决“连 API 都不能设、离线注释像机器报数”的第一观感问题。

#### FR-201：前端「AI 模型设置」弹窗与热重载
- **入口**：顶部导航栏右侧状态胶囊旁新增明确按钮（未配置时显示柔和高亮提示「配置 AI 模型」；已配置时显示当前模型名，如 `deepseek-chat`）。
- **配置项**：
  - **快捷厂商预设**：DeepSeek (`https://api.deepseek.com/v1`)、硅基流动 (`https://api.siliconflow.cn/v1`)、通义千问 DashScope、OpenRouter、OpenAI 官方、本地 Ollama (`http://127.0.0.1:11434/v1`)、自定义 OpenAI 兼容端点。
  - **核心字段**：`base_url`、`api_key`（前端掩码展示，后端持久化至 SQLite `app_settings` 表并支持环境变量兜底，绝不在 API 响应中回传明文 Key）、`chat_model`（用于架构问答/导览/深度解读）、`fast_model`（可选，用于高频行内虚拟注释降本提速）。
  - **一键「测试连通性」**：调用 `POST /api/settings/llm/test`，真实发起轻量 `models` / `1-token ping` 探测，返回延迟（ms）与明确错误诊断（如 401 Key 错误、404 模型名无效、网络超时）。
  - **热生效**：保存后立即刷新后端运行态配置，无需重启 `uvicorn`；同时提供 **「强制重新生成（绕过缓存）」** 按钮，让配置完 LLM 的用户立即刷新之前缓存的离线兜底摘要/注释。

#### FR-202：双视角语义解读与高质量只读虚拟注释
- **视角切换开关**（右侧 Inspector 顶部）：
  - **「大白话模式（新手）」**：屏蔽晦涩术语，用业务故事与类比解释「这段代码在解决什么业务问题、为什么不能删、不加锁会出什么事故」。
  - **「工程师模式（老手）」**：聚焦并发安全、事务边界、异常回滚、性能瓶颈、上下游契约与隐含假设。
- **高密度虚拟注释升级（`/annotate`）**：
  - 按代码块语义分段生成（方法职责头注释 + 关键分支/锁/写库/远程调用意图注释），过滤掉无意义的 `getter/setter` 噪音；
  - 无 LLM Key 时升级 AST 离线兜底文案：结合 Spring 注解、SQL 表读写、Redis 关键字、事务注解（`@Transactional`）和异常处理块，生成**业务可读的结构化提示**而非冰冷的参数计数。

---

### 模块 B（P1 核心壁垒）：全栈深度静态引擎 2.0（突破 IDE 盲区）
> 让资深工程师第一眼就看出“这工具能看到我 IDE 看不到的全栈真相”。

#### FR-203：方法重载消歧与跨模块 Spring / Dubbo 注入解析
- **方法签名唯一标识**：L3 节点 `qualified_name` 与展示副标题纳入参数类型简称（例如 `startTurn(TurnRequest)` vs `startTurn(String, Long, int)`），彻底消除多个同名重载方法无法区分的问题。
- **DI / RPC 实现绑定**：解析 Java `@Autowired`、`@Resource`、`@DubboReference`、Lombok `@RequiredArgsConstructor` 构造器注入，将接口调用精准穿透至实现类（如 Web 模块的 `OrderController` → 接口层的 `OrderService` → Provider 模块的 `OrderServiceImpl`），并标注边类型为 `CALLS_RPC` 或 `CALLS_IMPL`。

#### FR-204：前后端跨栈 HTTP 契约缝合（`CALLS_API`）
- **前端 API 抽取增强**：
  - 识别 `axios.create({ baseURL })` 实例与封装模块（如 `request.post('/api/ai/turns/stream')`、`api.get(\`/order/\${id}\`)`）；
  - 抽取 Vue 3 `<template>` 中事件绑定（`@click="submitOrder"`）与 `<script setup>` 函数的映射，将前端页面直接连到后端接口！
- **后端路由归一化**：自动读取 `application.yml` / `application.properties` 中的 `server.servlet.context-path`，将路径参数 `{orderId}` / `:orderId` / `${id}` 统一归一化为 `{param}` 进行精确匹配，生成 `CALLS_API` 边并记录前端发起调用的精确行号。

#### FR-205：数据持久化层与缓存血缘（`L3_TABLE` / `L3_REDIS`）
- **新增轻量化数据面解析器（无需连接真实数据库）**：
  - **MyBatis XML (`*Mapper.xml`) & `@Select/@Insert/@Update/@Delete` 注解**：提取 SQL 涉及的表名与操作类型（`READS` / `WRITES`），建立 `Mapper方法 → [数据表节点 t_order]` 边；
  - **JPA `@Entity`/`@Table(name=...)`、Python SQLAlchemy `__tablename__`**；
  - **Redis / Lua 关键模式识别**：识别 `redisTemplate`、`StringRedisTemplate`、`eval` / `.lua` 脚本调用及 Key 前缀常量，生成 `L3_REDIS` 缓存/锁节点。
- **效果**：在多模块预约服务的 `OrderServiceImpl.order()` L3 图中，用户能一眼看到 `orderInfo.html → OrderController → OrderServiceImpl → [Redis Lua 锁] + [MySQL t_ordersetting / t_order]` 完整全栈链路。

#### FR-206：语义化 L1 业务域聚类（彻底消灭 300 文件 `other` 黑洞）
- 改进 L1 分组策略：优先识别 Maven 多模块 / 前端 `src/<layer>` / Java 根包下真实二级业务包（`ai`、`course`、`learn`、`quiz`、`auth`、`order`、`report`、`member`），限制单个 `other` 兜底桶占比不超过总文件数的 15%；
- **支持用户轻量校正**：允许在 UI 中右键重命名模块展示标签或合并/展开子域，配置保存在本地 SQLite。

---

### 模块 C（P2 拯救「不会用的」）：自动主链路步进导览 +「问图谱」GraphRAG GPS
> 让零背景开发者 5 分钟内建立起整个仓库的全局心智地图。

#### FR-207：项目全景导览（Auto-Generated Architecture Tours）
- 索引完成后，后端基于图拓扑自动计算 **3–5 条「核心业务主链路」**（算法：按 `前端视图/HTTP 入口 → 核心高中心性 Service → 写库/关键下游` 的最长高置信度路径聚类去重；配置 LLM 后自动为每条链路生成中文业务标题与 1 句话导读）。
- **画布「步进导览模式（Guided Walkthrough）」**：
  - 左侧新增「核心链路导览」推荐卡片（例如在典型预约业务仓自动呈现：① *下单与防超卖扣库存链路*、② *订单改期与取消回补链路*、③ *AI 问答护栏链路*）；
  - 点击进入导览，画布自动隐藏无关噪音节点，仅保留该链路的 **4–8 个关键节点**，底部浮现步进播放器：`[上一步]  Step 2 / 6：接口鉴权与幂等令牌校验  [下一步]`；
  - 每切换一步，画布平滑聚焦当前节点，右侧代码区自动滚到精确行号并展开该步业务解读与“面试/理解思考题”。

#### FR-208：「问图谱」自然语言 GPS（GraphRAG Ask-the-Atlas）
- 顶部/画布下方提供轻量命令条（快捷键 `/` 或 `⌘J`）：*“问点具体的：例如「预约防超卖是怎么保证不超卖的？」”*。
- **后端 Hybrid GraphRAG 检索管道（`POST /api/repos/{repo_id}/ask` SSE）**：
  1. 词法 + 符号 + 路由 + 数据表名多路召回 Top-K 种子节点（支持中英文意图拆词，有 LLM 时做查询重写，无 LLM 时走本地关键词/倒排索引）；
  2. 在 NetworkX 中对种子节点做 **Steiner 连通子图扩展**（找出连接这些关键节点的真实最短调用链，限制在 6–15 个节点）；
  3. 仅将这组真实子图节点的代码切片与边证据喂给 LLM（或离线结构合成器），流式输出：
     - `event: subgraph` → **前端画布立即高亮/切换到该问题对应的真实子图路径**！
     - `event: answer` → 结构化分步解答（支持大白话/工程师模式）；
     - `event: sequence` → 交互式调用时序图（点击时序步骤直接联动源码行）；
     - `event: evidence` → 经过后端 `SourceService.validate_citation` 强校验的 `file:line` 证据胶囊。
- **防幻觉硬红线**：任何不在子图内或行号越界的引用一律在服务端剔除，并向前端透传 `verified_count / rejected_count`。

---

### 模块 D（P3 征服「会用的」）：Git Diff 影响面沙盘 + Architecture X-Ray + Agent Context Pack
> 给资深工程师和重度 Vibe Coding 用户提供“IDE 做不到、每天都用得上”的硬核工具。

#### FR-209：真实 Git Diff / Commit / 分支改动影响面沙盘
- 在「影响面沙盘」视图顶部新增 **模式切换**：`单符号假设推演` | **`当前 Git 改动分析`** | `对比分支/Commit`。
- **工作流**：
  1. 后端以**纯只读**命令执行 `git status --porcelain` 与 `git diff --unified=0`（支持 `working_tree`、`staged`、`HEAD~1..HEAD` 或指定 `base..head`）；
  2. 将每个改动文件的变更行号区间（hunk ranges）与 SQLite 中 `nodes(start_line..end_line)` 精确求交集，自动锁定**真正被改到的 L3 符号集合**；
  3. 对所有变更符号执行联合反向 BFS + 跨栈 HTTP/SQL 关联，一屏生成 **PR / 改动风控报告**：
     - 变更源符号清单（含 +/- 行数）；
     - 受影响的上游 HTTP 接口与前端页面清单；
     - 涉及的数据表写入与 Redis 键变更提醒；
     - 命中的回归测试文件与**一键可复制的定向测试命令**（如 `mvn test -Dtest=...` / `pytest ...` / `npx vitest run ...`）；
     - **零测试覆盖高危警示**：标红“改了核心写库逻辑但完全没有关联测试覆盖”的函数。

#### FR-210：Architecture X-Ray 架构健康体检模式
- 新增顶部一级视角或图谱叠加模式 **「架构体检（X-Ray）」**（100% 确定性静态图算法，零 LLM 即可运行）：
  1. **循环依赖环（Circular Dependency）**：基于 NetworkX 检测模块间 & 文件间强连通环，点击条目在画布上红色高亮闭合依赖环；
  2. **分层越权调用（Layer Violation）**：检测 `Controller → Mapper/DAO` 直连、底层公共模块反向依赖业务层；
  3. **零测试高危写库入口（Untested Write Endpoint）**：具备对外 HTTP 路由且下游 3 跳内包含 `WRITES` 数据表操作，但关联测试数为 `0`；
  4. **高扇入脆弱热点（Fragile Hotspot）**：综合 Fan-in、LOC、注释密度计算脆弱度评分（Top 10）；
  5. **跨栈悬空 API（Dangling Frontend API）**：前端请求了 `/api/...` 但后端未找到对应路由定义。

#### FR-211：一键导出「Agent Context Pack」与工程文档
- 在任意 L3 子图、导览链路、Git Diff 沙盘和 X-Ray 报告中，提供 **「导出 / 复制上下文」** 下拉菜单：
  1. **复制为 Codex / Cursor / Claude Code 上下文包（`Copy Agent Context`）**：输出精炼、无废话的结构化 Markdown（包含：目标任务锚点、上下游调用拓扑、跨栈契约、涉及的数据表与关键源码行切片、改动防回归约束清单），帮助 AI Coding Agent 少踩坑、省 Token；
  2. **导出 `ARCHITECTURE.md`**：自动生成当前仓库的模块职责、核心链路 Mermaid 图与高频热点清单；
  3. **导出 SVG / PNG 高清架构图与 Mermaid 时序图源码**（方便写毕设论文、技术方案评审或周报）。

---

### 模块 E（P4 生态升维）：CodeAtlas Local MCP Server
> 不强迫老手离开 IDE / CLI，直接把 CodeAtlas 变成 AI 编程助手的「真实图谱外挂大脑」。

#### FR-212：轻量本地 MCP Server（`codeatlas-mcp`）
- 复用同一份 SQLite 数据库与服务层，通过 stdio 提供标准 MCP 工具（仅需 5 个高价值工具）：
  1. `atlas_list_repos` — 查看本地已索引仓库与架构概览；
  2. `atlas_get_call_chain(repo, symbol, depth=2)` — 返回指定符号的精确跨栈上下游调用链（含 HTTP/SQL/Redis 节点）；
  3. `atlas_git_diff_impact(repo, diff_target="working_tree")` — 分析当前未提交改动或指定分支的真实影响面与必跑测试；
  4. `atlas_find_api_contract(repo, route_or_keyword)` — 双向查询某 API 路由的前端调用点与后端实现；
  5. `atlas_architecture_audit(repo)` — 返回循环依赖、分层越权、零测试高危接口等 X-Ray 体检报告。
- **联动价值**：开发者在 Codex / Cursor / Claude Code 里改代码前，Agent 自己调用 `atlas_git_diff_impact` 确认影响面和要跑的测试，实现 **“可视化工作台给人看，MCP 工具给 Agent 用”** 的完整闭环。

---

## 四、数据模型与接口演进设计

### 4.1 SQLite Schema 增量演进（兼容 V0.1）
```sql
-- 1. 本地应用设置（AI 模型配置、隐私安全存储）
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 2. 自动生成与用户保存的业务主链路导览
CREATE TABLE IF NOT EXISTS tours (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'auto',       -- auto | llm | custom
    steps_json TEXT NOT NULL,                  -- [{node_id, title, narrative_beginner, narrative_pro, file_path, start_line, end_line}]
    created_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
);

-- 3. Architecture X-Ray 体检发现记录
CREATE TABLE IF NOT EXISTS audit_findings (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    category TEXT NOT NULL,                    -- cycle | layer_violation | untested_write_api | fragile_hotspot | dangling_api
    severity TEXT NOT NULL,                    -- high | medium | low
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    node_ids_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,               -- [{path, start_line, end_line}]
    created_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
);
```
> 既有 `nodes` 表扩展 `kind` 枚举：`table`（SQL 数据表）、`cache`（Redis Key/Lua 脚本）；既有 `edges` 表扩展 `kind` 枚举：`CALLS_API`、`CALLS_RPC`、`READS`、`WRITES`，兼容所有 V0.1 查询。

### 4.2 V0.2 新增 API 契约

| 方法与路径 | 用途 | 核心入参 / 出参摘要 |
| --- | --- | --- |
| `GET /api/settings/llm` | 读取 AI 模型配置 | 返回 `configured`、`provider_preset`、`base_url`、`chat_model`、`fast_model`、`api_key_masked`（绝不返回明文 Key） |
| `PUT /api/settings/llm` | 保存并热更新配置 | Body: `{ provider_preset, base_url, api_key?, chat_model, fast_model }` → 立即刷新运行态 |
| `POST /api/settings/llm/test` | 测试 API 连通性 | 发起轻量探测 → `{ ok, latency_ms, model, error? }` |
| `GET /api/repos/{repo_id}/tours` | 获取业务主链路导览 | 返回自动提炼的 Top 3–5 条主链路及分步节点与解说 |
| `POST /api/repos/{repo_id}/ask` | 「问图谱」GraphRAG GPS (SSE) | Body: `{ question, persona: "beginner"\|"engineer" }` → 流式输出 `subgraph`、`answer`、`sequence`、`evidence`、`done` |
| `GET /api/repos/{repo_id}/impact/git` | Git Diff 影响面沙盘 | Query: `target=working_tree\|staged\|head_prev`, `base?`, `head?` → 返回变更符号、影响子图、受波及接口/表与回归测试命令 |
| `GET /api/repos/{repo_id}/audit` | Architecture X-Ray 体检 | 返回 5 类健康体检结果、架构健康分与可点击定位的 `node_ids / evidence` |
| `POST /api/repos/{repo_id}/export/context` | 导出 Agent Context Pack | Body: `{ mode: "subgraph"\|"impact"\|"git_diff"\|"tour", node_ids, format: "agent_md"\|"architecture_md"\|"mermaid" }` → 返回高密度 Markdown 文本 |

---

## 五、UI 信息架构升级（恪守 Studio Light / Obsidian Carbon 建筑制图桌美学）

V0.2 保持极简克制，不把界面塞满按钮，而是做清晰的职责收束：

1. **顶部导航栏（4 枚清晰分段开关 + 1 枚设置入口）**：
   - `仓库导入` | `架构图谱（含导览 & 问图谱）` | `影响面沙盘（单点 / Git Diff）` | `架构体检 X-Ray`
   - 右上角：`[AI 模型配置按钮]` + `[引擎状态胶囊]` + `[浅/暗主题切换]`
2. **「架构图谱」视图的零门槛升级**：
   - 左侧栏顶部切换 `核心导览 (Tours)` / `模块树 (L1)`，新手进门直接点「订单防超卖核心链路」即可 1 键播放 `Step 1 → 6`；
   - 画布底部居中悬浮极简 **「问图谱 GPS 命令条」**（类似 Figma / Linear Command Bar，折叠态仅一行，回车提问后在画布上点亮路径，右侧打开结构化解答）；
   - 右侧 Inspector 顶部新增 `大白话 / 工程师` 视角开关与 `复制 Agent 上下文` 快捷按钮。
3. **节点卡片的跨栈视觉语言（克制线性，拒绝花哨）**：
   - 保持纯白/碳黑极简卡片，仅通过左上角 **1.5px Lucide 线性图标 + 克制语义圆点** 区分五类架构实体：
     - 前端页面/组件（天蓝 `#0EA5E9`）
     - HTTP 接口入口（工程钴蓝 `#1D4ED8`）
     - 业务编排 / Service（靛蓝 `#6366F1`）
     - 数据表 / Redis 缓存（琥珀 `#D97706` / 翠绿 `#059669`，搭配数据库圆柱图标）
     - 回归测试（翠绿 `#059669`）

---

## 六、分阶段实施路线与硬核验收门禁

为确保每个阶段都有可演示、可实测的硬交付，V0.2 拆分为 **4 个递进 Sprint**：

### Sprint 1：AI 模型配置中心 + 语义解读/虚拟注释质变（最快见效）
- **交付**：`app_settings` 表、`/api/settings/llm`（含连通性测试与热重载）、前端右上角「AI 模型设置」弹窗、右侧「大白话/工程师」视角切换与强制刷新缓存。
- **门禁**：在页面填入真实 OpenAI 兼容 Key 测试连通成功、刷新后不丢失、API 响应不泄露明文 Key、切换真 LLM 生成语义虚拟注释且 `file:line` 100% 校验通过。

### Sprint 2：全栈深度静态引擎 2.0（突破 IDE 盲区）
- **交付**：Java 方法重载参数消歧、Spring/Dubbo 接口→实现穿透、前端↔后端 `CALLS_API` 深度缝合、MyBatis XML / SQL 表 & Redis 血缘节点、L1 业务域语义聚类优化。
- **门禁**：
  - 在多模块大仓中 `other` 兜底黑洞消除（单兜底模块文件占比 < 15%），同名重载方法清晰可辨，前端组件到后端 Controller 出现真实 `CALLS_API` 边；
  - 在 Java/MyBatis 业务仓中 `OrderServiceImpl` 向下连出真实 `t_order / t_ordersetting` 数据表节点与 Redis Lua 缓存节点；
  - 全量解析耗时仍控制在单仓 < 10 秒。

### Sprint 3：新手破冰双核（Auto Tour 主链路导览 +「问图谱」GraphRAG GPS）
- **交付**：自动主链路发现算法、画布 `Step 1 → N` 步进导览播放器、`/ask` Hybrid GraphRAG SSE 管道（含子图点亮 + 交互时序卡片 + 防幻觉校验）。
- **门禁**：
  - 在预约业务示例仓提问“下单如何防止并发超卖”，画布点亮 `OrderController → OrderServiceImpl → InventoryGuard / Redis Lua / t_ordersetting` 路径，所有引用行号 100% 校验通过；
  - Playwright E2E 验证从首页进入 → 点击自动导览 → 步进浏览 4 步 → 提问点亮子图，0 控制台报错。

### Sprint 4：专家刚需三件套（Git Diff 影响面 + X-Ray 体检 + Agent Context Pack & Local MCP）
- **交付**：`/impact/git` 真实 Git Diff 改动影响面、`/audit` 5 类架构健康体检、一键 `Copy for Codex/Cursor` 上下文包与 `ARCHITECTURE.md` 导出、独立可运行的 `codeatlas-mcp` 本地 stdio MCP Server。
- **门禁**：
  - 用临时 Git 沙盒仓库模拟修改底层 Service 2 行代码，`/impact/git` 精确命中受影响符号、上游 API、关联 SQL 表与回归测试命令；
  - 在真实多栈基准仓上跑通 X-Ray 体检并输出真实可复核的循环依赖/零测试接口/热点报告（无误报崩溃）；
  - 通过 MCP 客户端测试脚本实测调用全部 5 个 MCP 工具返回正确结构化 JSON。
