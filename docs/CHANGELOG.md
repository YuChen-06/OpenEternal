# Changelog

> 主要变更记录。 [English release notes](CHANGELOG.en.md) · [文档目录](README.zh-CN.md)

<a name="unreleased-v020-alpha"></a>

## v0.2.0 Alpha (2026-12-09)

首个带标签的公开 Alpha 已于 2026 年 12 月 9 日 13:24:58 UTC [发布到 GitHub](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0)。本节记录 2026 年 5 月 21 日开发里程碑以来的变更。

### Highlights

- **Install & serve**：新增 `openeternal serve`；wheel 明确包含 FastAPI server 与已构建 SPA，Windows clean venv 已验证 Web health、首页和 SPA deep link。
- **MCP packaged STDIO**：新增 `openeternal mcp serve`；clean wheel 已验证 initialize、11-tool list 和只读 `eternal_claim_list` 调用。
- **Backup/restore safety**：restore 先校验 staging DB、自动创建 pre-restore safety backup，再原子替换；CLI 需要 `--force`，Web 需要 `confirm: "RESTORE"`。
- **初始化默认不加载演示数据**：`openeternal init` 默认只准备数据库结构。使用 `--demo` 显式加载演示数据；`--no-demo` 仍然可用。
- **Demo data**：`openeternal init --demo` 固定生成 5 evidence、12 claims、3 relations，可在浏览器中完成 Evidence → Claim → 人物 recall → 纠错的完整流程。
- **Release artifact checks**：新增 wheel content、MCP STDIO、clean-install artifact smoke；GitHub Actions CI 在 Linux 上运行前端与后端检查。
- **发布流程**：新增[手动发布演练与所有者审批流程](release.zh-CN.md)。工作流校验候选版本的完整引用和 SHA，确认发布标签指向的提交位于规范 `main` 历史中，并记录具体尝试与 SHA-256 摘要。使用合成状态验证直接构建和从 sdist 重建的 wheel，随包附带 Web 依赖许可证清单。
- **Web Alpha 限制**：所有环境中的上传和附件下载均需要 Bearer 密钥。上传限制文件大小和类型，附件通过认证接口提供。请在受信任的本地回环环境中配置 API 密钥，并为生产模式的文件导入配置独立管理令牌。随包浏览器界面未内置生产请求、上传和附件预览的 API 密钥认证。详见[发布手册](release.zh-CN.md)。
- **MCP 与 Docker**：MCP 文件导入在配置的根目录内读取获批的 UTF-8 文件一次，校验与存储使用同一份内容，写操作由主机负责批准。MCP 操作日志仅保留元数据和失败代码。Docker 构建排除嵌套的隐藏运行时文件。
- **Python 3.11+**：最低 Python 版本提升到 3.11（代码使用标准库 `tomllib`）。
- **Chat Settings Panel**：新增聊天设置面板，支持配置 LLM provider、temperature、system prompt 等参数。
- **Conversation Pin**：支持置顶对话，置顶对话始终显示在列表顶部。
- **Shared CLI Hooks**：抽取共享 CLI hooks（useConversations、useConversationMessages），消除 Chat 与 Conversations 页面重复代码。
- **Chat Code Block Copy**：代码块支持一键复制功能，提升开发者体验。
- **ARIA Improvements**：Tab 组件增加 ARIA 属性（role="tablist"、aria-selected、键盘导航），提升无障碍访问。
- **Responsive Fixes**：修复 15 项 UI 审计问题 — 暗色模式、响应式布局、移动端适配。
- **Graph Direction Filter**：`/api/graph/neighbors` 新增 `direction` 参数（incoming/outgoing/both），支持按关系方向过滤邻居。
- **Empty State + Spinner**：聊天页面新增空状态提示和加载动画。
- **Person List Page**：新增 `/persons` 页面，支持搜索、排序、快速跳转到人物卡片。

- **Web API: Claims & Evidence CRUD Endpoints**：新增 `GET /api/claims/search`（全文搜索）、`GET /api/claims/stats`（聚合统计）、`GET /api/claims/{id}`（单条详情）、`PATCH /api/claims/{id}/state`（状态更新）；新增 `GET /api/evidence/list`（分页列表）、`GET /api/evidence/{id}`（单条详情）、`DELETE /api/evidence/{id}`（软删除）。
- **Web API: Database Status Endpoint**：新增 `GET /api/db/status`，返回 evidence/claims/relations/persons 计数、覆盖率、表大小、最近错误、数据库文件大小。
- **Frontend API Integration**：`api.ts` 新增 `claimSearch`、`claimStats`、`claimDetail`、`updateClaimState`、`evidenceList`、`evidenceDetail`、`deleteEvidence`、`dbStatus` 方法；`types.ts` 新增 `ClaimDetail`、`ClaimSearchResult`、`ClaimStatsResult`、`EvidenceListResult`、`EvidenceDetail`、`DeleteEvidenceResult`、`DbStatus` 等类型定义。
- **Extraction Pipeline Optimization**：system/user prompt 分离（provider-level cache 友好）；sliding window 上下文（±N 条对话语境）；`--auto-group-by-person` 自动按人编排 extraction。
- **Web API Extraction Endpoint**：新增 `POST /api/extract` REST endpoint，支持与 CLI 相同的 extraction 参数。
- **Claims Autocomplete**：前端 Claims 页面新增 entity key 自动补全（`GET /api/claims/entities`）。
- **TOML Config Editor**：Settings 页面新增原始 TOML 配置编辑器（`GET/PUT /api/settings/toml`）。
- **NumberInput Component**：通用数字输入组件，带步进按钮和单位标签。
- **Language Selector**：Settings 页面新增语言切换器（中/英）。
- **Graph Visualization Fix**：修复图谱可视化节点渲染问题。
- **Open File Endpoint**：新增 `POST /api/settings/open-file`，支持在系统文件管理器中打开文件。
- **Logs Viewer Endpoint**：新增 `GET /api/logs`，支持读取应用日志并按级别过滤。
- **Identity Management**：新增 `POST /api/identity/set-self`、`GET /api/identity/persons`、`POST /api/identity/resolve-wechat`。
- **DB Management**：新增 `POST /api/db/backup`、`POST /api/db/restore`、`GET /api/db/doctor`、`GET /api/db/status`。
- **Memory Management**：新增 `GET /api/memory/stats`、`GET /api/memory/list`、`POST /api/memory/promote`、`POST /api/memory/demote`、`POST /api/memory/maintain`、`POST /api/memory/dream`。
- **Graph Enhancements**：`GET /api/graph/stats`、`GET /api/graph/audit`、`GET /api/graph/neighbors` 新增 `direction` 参数。
- **Chat UI Improvements**：Markdown 渲染（react-markdown）、文件上传（react-dropzone）、图片显示、一键新对话、停止生成按钮、消息重试。
- **Batch Operations**：Claims/Evidence 多选 + 批量 promote/demote/delete。
- **Person List Page**：新增 `/persons` 页面，搜索/排序/跳转。
- **PersonCard Cache**：LRU 缓存（256 条目，5 分钟 TTL，线程安全）。
- **Data Lineage**：Claim→Evidence→源文件可点击链接。
- **Security Fixes**：SQL LIKE/FTS5 注入修复、ingest 文件路径限制。
- **ErrorBoundary**：新增 React ErrorBoundary 保护懒加载路由。
- **i18n Complete**：168+ 翻译键覆盖所有页面。
- **Code Simplifier**：-156 行重复代码消除。
- **Chat UI Polish**：消息气泡 + 头像、SSE 状态指示、输入提示、时间范围分组、自动增长输入框、浮动操作按钮。
- **Chat Node Detail**：图谱节点详情面板、对话导出功能。
- **Extraction Preview**：新增 `POST /api/extract/preview`，预览 extraction 结果不写入数据库。
- **Conversation Selector**：提取页面新增对话选择器下拉框。
- **Memory Enhancements**：新增 `GET /api/memory/candidates`、`POST /api/memory/promote-candidates`、`GET /api/memory/inspect/{claim_id}`、`GET /api/memory/transitions`、`POST /api/memory/cleanup`。
- **Graph Prune**：新增 `POST /api/graph/prune`，清理低置信度/过期图关系。
- **Evidence Enhancements**：新增 `GET /api/evidence/export`（JSON 导出）、`POST /api/evidence/vector-search`（向量语义搜索）。
- **Claims Batch**：新增 `GET /api/claims/batch`，批量获取 Claims。
- **Recall Feedback**：新增 `POST /api/recall/feedback`，记录用户反馈改善召回质量。
- **Upload Endpoints**：新增 `POST /api/upload`、`GET /api/files/{filename}`，支持文件上传与管理。
- **Settings Data Dir**：新增 `GET /api/settings/data-dir`，获取数据目录路径与存在状态。
- **Extraction Async Refactor**：extraction 端点从 sync + asyncio.run() 改为原生 async。
- **Frontend API Coverage**：前端 API client 覆盖主要 Web 工作流；精确 endpoint 数只按 assembled FastAPI runtime inventory 复算，不再维护手工总数。
- **Audit Fixes**：17 项审计修复 — i18n、暗色模式、安全、类型、响应格式。
- **Code Simplification**：移除死代码、提取公共工具函数。

### Detailed Changes

- 改进：`extract run` 现在默认使用 system/user prompt 分离模式。system prompt 包含静态提取指令（provider-level cacheable prefix），user prompt 仅包含 evidence 数据。可通过 `--no-system-prompt` 回退到旧模式。
- 改进：`extract run` 新增 `--context-window N` 参数。设置 N>0 时，每条 evidence 会附加上下文消息（同对话前后各 N/2 条），帮助 LLM 理解对话语境。推荐值：4。
- 改进：`extract run` 新增 `--auto-group-by-person` 参数。自动遍历数据库中所有 person，逐人运行 person-targeted extraction，无需手动指定 `--person-key`。
- 改进：`LLMGateway.generate()` 新增可选 `system` 参数，支持 OpenAI-compatible / Ollama 的 system message。DeepSeek 的 automatic prefix caching 自动生效。
- 改进：`EvidenceStore` 新增 `get_context_window()` 方法，通过 conversation source 前缀匹配 + captured_at 排序获取滑动窗口上下文。
- 改进：新增 `POST /api/extract` Web API endpoint，支持异步 extraction 任务提交。

## v0.2.0 (2026-05-21 开发里程碑)

### Highlights

- **Eval Framework (P1)**：20-case retrieval regression harness（precision@K + set-Jaccard@k）；contradiction probe CLI（LLM judge + Wilson 95% CI）；eval metric glossary。
- **Trust Context + Operations Registry (P2)**：`TrustContext`（CLI trusted / MCP untrusted）注入检测；`operations.py` 注册表（28 operations, 11 MCP tools）。
- **Search Enhancement (P3)**：FTS5 全文搜索（unicode61 tokenizer, external content + sync triggers）；1-hop 图谱增强检索；regex entity 预提取（wikilink、@-mention、中文亲属称谓、frontmatter metadata 四种模式）。
- **Recall Quality Loop**：RecallSummarizer + CLI integration；feedback 闭环 + promotion 权重；benchmark 扩展到 20 cases + precision@K；graph 质量收紧（min_shared_tokens 2→3, min_confidence 0.65→0.70）。
- **MCP Server write-path tools**：claim add、tag evidence、claim update-state 等写入工具已接入 MCP。
- **MCP Client full integration**：stdio + SSE + Streamable HTTP transport 已完成。
- **Vector retrieval integration**：mem0 adapter 集成，`extract run --vector-index` 支持增量向量索引。
- **结论抽取**：扩大了结论抽取的覆盖范围。此处不把内部运行结果当作公开基准。

### Detailed Changes

- 改进：`graph explain-conflicts` 现在会额外返回 `conflict_groups` 聚合摘要，便于从”冲突对象”而不是单条边视角排查图谱问题。
- 改进：`graph paths` 现在会额外返回稳定的 `rank`、`relation_path` 与 `relation_ids`，便于后续 recall / MCP / UI 直接消费路径元数据。
- 改进：新增 `graph paths` CLI 与 MCP `eternal_graph_paths`，现在可以直接查看两个 claim 之间的有界路径、hop 结构和逐步 explanation。
- 改进：`GraphStore` 已支持 bounded path traversal，图谱 explanation 不再只停留在单条边层面。
- 改进：`graph explain-conflicts` 现在会按距离、置信度和 relation id 做稳定排序，便于优先处理更近的冲突。
- 改进：新增 `ClaimRelationInferencer` 协议层，稳定了 relation inference 的 `proposal` / `outcome` / `audit` 输出结构，并显式区分 `unsupported_pair` / `insufficient_overlap` / `no_relation` 等失败或跳过口径。
- 改进：`extract run` 现在支持 `--infer-relations` 与 `--write-relations`；默认仍是 audit-only，只有显式 opt-in 才会把推理结果写入 `claim_relations`。
- 改进：`extract run` 现在额外支持 `--relation-inference-mode llm`；provider-backed relation inference 仍是显式 opt-in，默认模式保持 `rule`，审计字段新增 `relation_inference_mode` 用于对账。
- 改进：`extract run` 的 relation inference 审计已覆盖 `enabled`、`candidates`、`proposals`、`skipped`、`failed`、`written` 和 preview 输出，便于对账而不是盲写库。
- 改进：新增 `graph explain` / `graph explain-conflicts` CLI，以及 MCP `eternal_graph_explain` / `eternal_graph_explain_conflicts`，可以直接查看边、claim 内容和解释文本。
- 修复：`extract run` 在 conflict resolver 成功后，后续 graph 审计与 relation inference 现在使用真实持久化后的 claim，而不是旧的内存对象，避免审计和落库状态漂移。
- 改进：`extract run` 现在会输出 graph candidate 审计统计与 preview，便于在不写入 relation 的前提下验证 Claim Graph 候选对生成结果。
- 改进：`graph link` 成为 Claim Graph 的推荐写入口，`graph add` 保留兼容；graph CLI 现在会准确返回真实落库的 relation id 以及 `created` / `updated` 审计状态。
- 改进：`graph neighbors` 与 `graph conflicts` CLI 现在支持 `--depth` 多跳遍历，和已有的 recall / MCP graph depth 语义对齐。
- 改进：`memory promote` / `memory demote` 在显式传 `--to-level` 时增加方向校验，避免“promote 实际降级 / demote 实际升级”的命令语义漂移。
- 改进：`recall person --graph` 与 MCP `eternal_graph_neighbors` 现在都支持真正的多跳 `depth` 遍历，Claim Graph 的深度参数不再只是占位字段。
- 改进：`PersonCardService` / graph 读取链路补齐局部类型约束，清除了本轮 recall / memory 相关 source files 的静态类型错误。
- 修复：CLI 抽取命令中 `MemorySafetyGate` 的决策判定从字符串比较改为 `GateDecision` 枚举比较，避免拦截/统计失准。
- 修复：`--evidence-ids` 参数按 Evidence `id` 取数（新增 `EvidenceStore.get_by_id`），避免“看似指定了 evidence 实际取不到/取错”。
- 修复：冲突解决审计日志 `ConflictAuditORM` 通过 `ClaimStore.insert_conflict_audit` 写入并提交，保证冲突审计落库可追溯。
- 改进：`ingest --reset-cursor` 删除游标失败时输出路径与原因，并以非 0 退出，避免 silent 导致增量行为异常。
- 改进：`ingest` 写库失败（SQLite 锁/磁盘/Schema 等）在 CLI 层输出 `db` 路径、阶段与写入条数，便于定位。
- 改进：`EvidenceStore.upsert_many` 在 `metadata_json` 不可序列化时包含 `evidence id/source`，避免难以定位坏数据。
- 改进：`extract run` 汇总输出 `llm_failures` 计数，并对缺失的 `--evidence-ids` 给出 stderr 警告。
- 改进：新增 `GET /api/logs` Web API endpoint，支持读取 `.openeternal/logs/openeternal.log` 最后 N 行，支持按 `level` 参数过滤日志级别（DEBUG/INFO/WARNING/ERROR/CRITICAL）。
