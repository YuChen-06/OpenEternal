<a name="openeternal-使用指南user-guide"></a>

# OpenEternal 使用指南

**简体中文** · [English](USAGE.en.md)

本指南提供快速开始后的日常操作与排障参考。

其他指南和工程参考见[文档索引](README.zh-CN.md)。

**导航：** [安装](#1-安装与环境) · [数据位置](#2-数据位置data-root) · [演示](#3-快速开始quick-start) · [数据库运维](#4-数据库管理cli) · [WeChat 日常同步](#5-wechat-日常同步当前默认) · [召回、图谱、记忆与抽取](#7-召回与图谱cheatsheet) · [SOP](#8-sop-管理) · [LLM](#81-llm-调试) · [MCP](#82-mcp-使用) · [排障](#10-常见问题troubleshooting)

## 1. 安装与环境

按[简体中文快速开始](i18n/README.zh-CN.md)准备运行环境、构建前端并从源码安装。下文可在仓库根目录用 `uv run openeternal …` 执行命令。

开发依赖、测试和贡献流程见[贡献指南](../CONTRIBUTING.zh-CN.md)。

## 2. 数据位置（Data Root）

默认数据根目录是 `~/.openeternal/`。`OPENETERNAL_DATA_DIR` 可指定用户主目录或当前工作目录下的另一个位置。下文以 `.openeternal/` 展示目录结构；显式写成 `./.openeternal/` 的示例指向仓库目录，而不是用户主目录。
- 真实库：`.openeternal/db/openeternal.db`
- 影子/探针库：`.openeternal/db/openeternal_extract_*.db`
- 源数据：`.openeternal/sources/`
  - 全量 WeChat 导出：`.openeternal/sources/chat/wechat`
- 小样本/探针目录：`.openeternal/sources/chat/wechat_sample`
- 导出：`.openeternal/exports/`
- DB 备份：`.openeternal/exports/backups/`
- 状态：`.openeternal/state/`
- local media cursor：`.openeternal/state/local_media_cursor.json`
- WeChat 增量同步状态：`.openeternal/state/wechat_ingest_state.json`
- 向量：`.openeternal/vector/`
- 日志：`.openeternal/logs/openeternal-YYYY-MM-DD.log`

当前治理规则：

- canonical DB 只有 `.openeternal/db/openeternal.db`
- `openeternal_extract_*.db` 只用于当前仍在进行的影子/probe 审计窗口，不应当成生产真相源长期堆积
- `.openeternal/exports/backups/` 只应保留 active/done checkpoint 显式引用的快照，或最近一次高风险真实写前的回滚点
- `local_media_cursor.json` 只服务 local media 增量 ingest；正常 operator state 不应残留 pytest 临时根目录
- `wechat_ingest_state.json` 只服务 WeChat changed-file sync，不能与 local media cursor 混用

## 3. 快速开始（Quick Start）

第一次运行请使用[快速开始](i18n/README.zh-CN.md)中的隔离演示环境，不要在自己的正式数据库中导入样例。`init` 默认只准备数据库结构，不写入演示数据。请在隔离的演示库中用 `--demo` 加载样例；`--no-demo` 仍可显式使用。

```bash
# 初始化数据库并显式加载演示数据
openeternal init --demo

# 初始化数据库结构，不加载演示数据
openeternal init

# JSON 格式输出
openeternal init --demo --json
```

初始化完成后，试试这些命令体验核心功能：

```bash
# 查看所有 claims（JSON Lines，每行一条）
openeternal claim list --json

# 用默认 JSON 格式召回人物卡片（不调用 LLM）
openeternal recall person --name Alice

# 图谱探索：查看某条 claim 的关联
openeternal graph neighbors --claim-id demo-claim-001

# 搜索演示数据中的中文证据
openeternal evidence search --query "咖啡"
```

Demo 数据包含 5 条 evidence、12 条 claims（覆盖 preference/event/relation/identity/opinion/boundary 类型）和 3 条图谱关系，模拟了一个小型个人知识库。

## 4. 数据库管理（CLI）

- 检查数据库状态及迁移准备情况：
```
uv run openeternal db status
uv run openeternal db doctor --json --strict
uv run openeternal db preflight-claim-relations-unique --json --strict
```
- 日志与调试：
```
uv run openeternal --verbose db status          # stderr 输出 DEBUG 级别日志
uv run openeternal --log-level INFO db status   # 指定 stderr 日志级别
```
 文件日志以 DEBUG 级别写入 `.openeternal/logs/openeternal-YYYY-MM-DD.log`，每日午夜轮转，压缩轮转文件并保留 30 天。
- 如果目标是 `claim_relations` unique migration，当前真实 operator 顺序应理解为：`db backup -> （可选但推荐）db doctor --json --strict -> db preflight-claim-relations-unique --json --strict -> db migrate --claim-relations-unique`；其中 `db doctor --json --strict` 继续是 broader audit / hygiene visibility，可能会因为与 explicit migration 无关的 warning 失败退出，真正的 execution gate 仍然是 canonical DB + `preflight.ready_for_unique_migration=true`。`preflight` 只提供 execution-preparation 合同，不会改 schema 或清理数据；其中 `requires_backup` 现在只回答 canonical explicit migration path 是否需要先备份，不再把 non-canonical audit target 的状态混进同一个布尔值。如果目标 canonical DB 已经完成 explicit UNIQUE/FK migration，它现在会稳定返回 `migration_state=already_applied` / `already_applied=true`，并把 `recommended_steps` 切到 canonical no-op receipt / broader audit 语义。`db migrate --claim-relations-unique` 仍是唯一真实 UNIQUE/FK DDL 执行入口，plain runtime / plain `db migrate` 不会自动落这类高风险 migration；对已迁移 canonical DB 重跑时，它现在会返回 success no-op payload，而不是重复执行 DDL。无论是真实执行还是 no-op，该命令都会附带 `post_migration_audit`，把 migrated-schema receipt 一起返回给 operator；`db doctor --json --strict` 继续只是可选 broader audit，而不是 `already_applied` migrated-schema 的唯一 verifier。
- 数据库健康概览：
```
uv run openeternal db health
uv run openeternal db health --json
```
- 从旧版数据库导入 evidence：
```
uv run openeternal db import-legacy --from /path/to/legacy.db
```
- 最小导入：
```
uv run openeternal ingest --source text --text "hello world" --db ./.openeternal/db/openeternal.db
uv run openeternal evidence list --json --limit 5
uv run openeternal evidence list --since 2026-04-01 --until 2026-04-30 --db ./.openeternal/db/openeternal.db --json
uv run openeternal evidence search --query "hello" --db ./.openeternal/db/openeternal.db --json
uv run openeternal evidence search --query "meeting" --since 2026-04-01 --until 2026-04-30 --db ./.openeternal/db/openeternal.db --json
uv run openeternal evidence show <evidence_id> --db ./.openeternal/db/openeternal.db
```
- 身份配置：
```
uv run openeternal identity set-self --platform wechat --platform-user-id <wxid>
uv run openeternal identity import-aliases --path ./aliases.json
uv run openeternal identity resolve-wechat-senders --dry-run --offset 0 --limit 100
uv run openeternal identity resolve-wechat-senders --offset 0 --limit 100
uv run openeternal db doctor --json
```
- 建议保持 alias 不歧义：同一个 alias 不要导入到多个 `person`。当前 schema 还未强制全局唯一，但 `db doctor` 会把这种冲突标成 warning。
- `resolve-wechat-senders` 不会修改 ingest 合同；它只读取已存在的 WeChat evidence，把 canonical sender 最小物化到 `person/platform_identity/person_alias`，并回写 `metadata_json.people`。
- 当前 DB runtime 合同已经收紧：同一个 resolved DB path 在单进程内会复用 engine / session factory，并且只做一次 schema 初始化；这让 CLI 高频读取与未来长活进程的连接行为更稳定。

## 4.1 当前查询入口速查（A/B/C/D）

| 查询类型 | 目标问题 | 当前 CLI 入口 | 当前状态 |
|---|---|---|---|
| A 找东西 | 我之前记过这个吗？ | `evidence search`、`evidence show` | 已支持 |
| B 找时间段 | 我那段时间在做什么？ | `evidence list/search --since --until`，以及 `recall person` + provenance / `captured_at` | 已支持 raw evidence 时间窗口过滤 |
| C 找主题 | 和某个人/项目/课程相关的内容 | `recall person`、`tag evidence`、`claim`、`graph` | 已支持 |
| D 整理总结 | 帮我把这些碎片整理一下 | `recall person`、`recall person --timeline`、`recall person --suggest-categories`、`recall person --graph` | 部分支持 |

边界说明：

- 当前没有通用 `ask` / `summary` / standalone timeline 命令。
- B 的时间过滤返回原始 evidence，不提供语义总结。跨人物时间段回顾可另外使用第 7 节的 `recall overview`。
- D 整理总结当前承诺 person-centric、evidence-backed recall summary + timeline organization，不承诺通用自由问答总结。
- `recall person --suggest-categories` 当前只输出 read-only `category_suggestions`，只接受 claim/evidence-backed 的白名单命名空间，不会 auto-apply。

## 5. WeChat 日常同步（当前默认）

对于已经完成历史 sender 规范化（`legacy_flat_sender_count=0`）的数据库，日常工作是增量同步，而不是继续回填旧数据。请先核对自己的数据库状态。

日常流程：备份 → 增量 dry-run → 增量写入 → 对比 doctor 结果。

命令参考：
```
uv run openeternal db backup
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --dry-run --wechat-incremental
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --wechat-incremental
uv run openeternal db doctor --json --strict
```

备份/回滚说明：

- 备份默认写到 `.openeternal/exports/backups/`
- 回滚命令：`uv run openeternal db restore --from <backup.db> --force`
- 恢复前会自动生成 `pre-restore` safety backup；命令结果中的 `safety_backup_path` 是失败恢复或人工回退的依据。
- `db restore` 现在会自动失效目标数据库的 runtime cache；恢复后继续执行新的 CLI 命令即可，不需要手动重启某个额外的 DB runtime 层。
- 建议只在 doctor delta 明显异常、或 parse_errors 异常增长时执行回滚
- 建议保留“active/done plan 已引用的快照”与“最近一次高风险真实写前的快照”；已被后续验证 checkpoint 覆盖的临时快照可由用户自行归档或清理
- 回滚后重新执行：`db status`、`db doctor --json --strict`、目标批次的 `--dry-run`

微信原始导出目录持续新增或更新时，优先同步变化文件，避免每次全量重扫。写入后可以再预览一次，检查是否还有待同步文件：

```bash
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --dry-run --wechat-incremental
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --wechat-incremental
uv run openeternal ingest --source wechat --wechat-db ./.openeternal/sources/chat/wechat --dry-run --wechat-incremental
```

增量模式合同：

- 只选择 changed/new files，减少算力消耗和大批量重扫的失败面
- `--wechat-start-index` / `--wechat-max-files` 仍然有效，但只作用在 changed subset 上
- 状态签名写入 `.openeternal/state/wechat_ingest_state.json`
- `--dry-run` 不写状态；只有真实写入成功后才更新签名
- 如果当前没有 changed file，会返回 `wechat_files_selected=0` 的正常摘要，适合自动化同步或巡检
- 如果 changed files 很多，仍可继续用小窗口 batch；未处理到的 changed files 不会被提前标记为“已同步”

建议策略：

- steady-state source refresh / 日常同步：优先用 `--wechat-incremental`
- 只有再次出现明确 schema drift、parser 修复或 source replay 需求时，才把显式 `--wechat-start-index` / `--wechat-max-files` batch 当成修复工具，而不是默认主流程

## 6. 手动 / live 探针（可选）

这些脚本不属于默认测试或 CI。真实调用需要 API 密钥，缺少凭据或依赖时会跳过。仅使用你有权发送给所配置服务商的数据。

- `uv run python tests/manual/run_miniset.py 5`：小样本抽取质量评估；报告写到 `.openeternal/reports/miniset/`。
- `OPENETERNAL_RUN_MANUAL_TESTS=1 uv run python tests/manual/run_openrouter_embedder.py`：OpenRouter embedder live 探针；未设置该变量时直接返回 `skipped=true`。

边界与约束见[手动测试指南](../tests/manual/README.zh-CN.md)。

## 7. 召回与图谱（Cheatsheet）

### 查看与纠正证据和结论

查看来源并做最小纠错：
```
uv run openeternal evidence show <evidence_id>
uv run openeternal evidence search --query "关键词" --limit 20 --json
uv run openeternal evidence search --query "关键词" --since 2026-04-01 --until 2026-04-30 --limit 20 --json
uv run openeternal evidence list --since 2026-04-01 --until 2026-04-30 --limit 50 --json
uv run openeternal evidence delete <evidence_id>
uv run openeternal evidence delete <evidence_id> --restore
uv run openeternal claim show <claim_id>
uv run openeternal claim update-state <claim_id> flagged
uv run openeternal claim update-state <claim_id> incorrect
uv run openeternal tag evidence --evidence-id <id> --person-key person:mother --remove
```
- `evidence delete` 是软删除；它会保留审计链，只把记录从默认 list/search/recall 消费面移除。
- `evidence list/search --since --until` 是当前 B 类”找时间段”的最小 first-class 入口，但返回的仍是 raw evidence，不是阶段总结。
- Evidence 导出（支持时间过滤）：`uv run openeternal evidence export --out evidence.json --since 2026-04-01 --until 2026-04-30`
- `claim update-state` 适合处理“这条结论不该继续作为当前事实暴露”的场景。
- 列举 Claims：`uv run openeternal claim list --json --limit 20`
- Claim 时间窗口过滤：`uv run openeternal claim list --since 2026-04-01 --until 2026-04-30 --json`
- Claim 导出（支持时间过滤）：`uv run openeternal claim export --out claims.json --since 2026-04-01 --until 2026-04-30`
- Claim 搜索：`uv run openeternal claim search --query "关键词" --json`
- Claim 审计：`uv run openeternal claim audit`（检查 orphan claims 等数据完整性问题）；`uv run openeternal claim audit --fix-orphans --dry-run`（预览修复）；`uv run openeternal claim audit --fix-orphans`（执行修复）
- Claim 统计：`uv run openeternal claim stats`；`uv run openeternal claim stats --json`
- Claim 标记审查：`uv run openeternal claim review-flags --claim-id <id> --dismiss PII`
- Claim 去重：`uv run openeternal claim dedup --dry-run`（预览）；`uv run openeternal claim dedup --apply`（执行去重）
- Entity 列表：`uv run openeternal entity list`；`uv run openeternal entity list --namespace person --state active --limit 50 --json`
### 图谱探索

- 图邻居：`uv run openeternal graph neighbors --claim-id <claim_id>`
- 图关系解释：`uv run openeternal graph explain --claim-id <claim_id>`
- 图冲突解释：`uv run openeternal graph explain-conflicts --claim-id <claim_id>`
- 图路径解释：`uv run openeternal graph paths --from-claim-id <source> --to-claim-id <target>`
- 图剪枝（移除低置信度边）：`uv run openeternal graph prune --min-confidence 0.5 --dry-run`（预览）；`uv run openeternal graph prune --min-confidence 0.5`（执行）
- 图关系审计：`uv run openeternal graph audit --json`（查看关系质量统计）
- `graph link/add` 只接受已存在的 claim id；如果 source / target claim 不存在，命令会拒绝写入 relation，而不是落库 dangling edge。
- `graph link/add` 的失败 JSON 现在会稳定带 `reason`；当前最小 rejection contract 至少覆盖 `missing_claim_endpoint`、`invalid_relation_type` 与 `referential_integrity_lost`，只有真正异常才继续落到 generic `write_error`。
- 如果当前 DB 已完成 explicit `claim_relations` UNIQUE/FK migration，重复写同一条 directed edge 现在会先走 targeted conflict-aware insert/no-op，再复用现有应用层 merge 规则；bootstrap/legacy path 继续保留兼容模式。
- bootstrap/legacy compatibility path 现在也不会再因为极窄 recovery drift 漏出裸 `None`；该 residual 统一回到稳定 `referential_integrity_lost` rejection，而不是让 caller 落回 generic error。
- 标注 Evidence 人物：
```
uv run openeternal tag evidence --evidence-id <id> --person-key person:mother
uv run openeternal tag evidence --batch ./tags.jsonl
```
- `recall person --graph` 会优先读取 related claim 自身的 `person:*` key；如果 related claim 不是 person key，但它引用的 evidence 已绑定 `metadata_json.people`，graph 视图只会在排除 source person 后仍能收敛到唯一 fallback 人物时，才把该人物作为 related person 暴露出来；多候选 fallback 会被视为 ambiguous 并排除。
- `graph explain` 当前返回稳定的 `relation`、`direction`、`source_claim`、`target_claim`、`explanation`，适合 operator 直接查看单跳关系解释。
- `graph paths` 当前返回稳定的 `rank`、`hop_count`、`path_confidence`、`node_path`、`relation_path`、`relation_ids`、`steps`，其中每个 step 还会显式带 `traversal_direction=forward|reverse`；它适合查看两个 claim 之间的有界路径，而不是自由生成总结。
- `graph explain`、`graph explain-conflicts`、`graph paths` 当前也会显式返回 `support_mode=speculative` 与 `support_note`；这些 graph relation surfaces 属于 inferred context，不应被消费成 grounded fact。
- `recall person` 与 `recall person --graph` 当前默认只展示 `state=active` 的 claims；非 active claims 保留给 claim audit / operator 流程，不作为默认 recall 事实。
- `recall person --graph` 的 JSON `related_persons` 现在会附带 `related_claim_ids`、`relation_ids`、`evidence_ids`、`inferred_by`、`graph_distance`、`is_direct`、`used_evidence_people_fallback`、`claim_count`、`provenance_evidence_count`、`relation_count`、`summary`，以及最小 `representative_path` receipt；其中 `related_claim_ids` 是 claim-level drill-down 锚点，`claim_count` 是 relation-level canonical related-claim 计数，`evidence_count` 继续保留为同值的 compatibility alias，而真实 evidence cardinality 仍以 `provenance_evidence_count` 为准。`representative_path` 会进一步给出 `node_path`、`relation_ids`、`relation_path`、`path_confidence` 与 step anchors，供后续 `graph paths` / `graph explain` / `graph explain-conflicts` 继续排查。
- `recall person --graph` 当前也会返回 top-level `graph_overview`，用于 higher-level consumption：`related_person_count`、`direct_relation_count`、`fallback_relation_count`、`top_related_person_keys` 都是由当前排序后的 `related_persons` 稳定派生出来的只读聚合字段。
- `recall person --graph` 的 top-level `graph_stats.total_relations` / `implies` / `contradicts` / `related_to` 统计同一 filtered graph surface 中去重后的 projected stored graph relation cardinality；它与 `graph_overview.related_person_count` 分层不同，不能互相替代，也不会统计未通过 active-claim / fallback 过滤的 relation。
- `recall person --graph` 当前也会返回 top-level `conflict_spotlight`，只聚合 `related_persons` 中 `relation=CONTRADICTS` 的人物；其中 `top_conflicts[]` 与 `related_persons[]` 保持同构的 relation-level `claim_count` / `evidence_count` alias、`related_claim_ids` 与 `representative_path` receipt，用于从冲突人物继续钻取到 claim-level operator 命令。该 surface 仍然属于 speculative graph context，不是 grounded conflict judgement。
- `related_persons` 当前按稳定规则排序：更近的 `graph_distance` 优先，其次按关系类型优先级 `CONTRADICTS > IMPLIES > RELATED_TO`，再按 `used_evidence_people_fallback=false` 优先、较高 `relation_count`、更高代表置信度和 `target_person_key` 打平。
- `related_persons[].relation` 与 `summary` 当前都以最近 hop 的 relation 类型为准；`confidence` 也表示最近 hop 内的代表值，而不是跨多跳 relation 的平均值。
- `recall person --graph --format markdown` 现在会把每个 related person 的 distance / direct / fallback / provenance / summary 一并打印出来，并补一行最小 `representative_path` 提示；详细结构化字段仍以 JSON 输出为准。
### 人物召回、时间线与分类

- `recall person --timeline` 会返回按 `day`（或 `--timeline-granularity month`）聚合的结构化 timeline buckets，其中包含 `evidence_ids`、`claim_ids`、`claim_highlights` 与 `session_memory_ids`；这是确定性的组织层，不是自由生成总结。
- `recall person --timeline` 的 bucket `claim_ids` / `claim_highlights` 现在也不再受 `--limit-claims` 的 `claims[]` 展示窗口截断；timeline 继续表示完整 visible evidence support 上的组织层，而 top-level `claims[]` 仍保持 display-window 语义。
- `recall person --timeline` 的 `session_memory_ids` / `session_memory_count` 现在也不再受 `--limit-session-memories` 的 top-level `session_memories[]` 展示窗口截断；timeline 会继续保留完整 eligible session support 上的组织层，而 top-level `session_memories[]` 仍保持 display-window 语义。
- `recall person --suggest-categories` 的 `category_suggestions` 现在也不再受 `--limit-claims` 的 `claims[]` 展示窗口截断；suggestion surface 会继续基于完整 eligible active recall support 构建，而 top-level `claims[]` 仍保持 display-window 语义。
- `recall person --suggest-categories` 会返回结构化 `category_suggestions`；当前只支持 `topic:*`、`user.project.*`、`user.preference.*` 命名空间，并要求每条建议附带 `support_claim_ids`、`support_evidence_ids`、`support_claim_count`、`support_evidence_count`。
- 该建议面是 person-centric、只读、需人工复核的 suggestion surface；当前不做 auto-apply，不写回分类，不提供自由文本分类器输出。
### 记忆检查与维护

- `memory inspect --claim-id <claim_id>` 会返回单条 claim 当前的 action-keyed inspect JSON，显式区分 `promote` / `demote` 是否 eligible，以及各自的 `suggested_next_level` / `decision_basis`；它是严格 read-only 的 inspect surface。若显式传 `--now-iso`，该参数必须是有效的 ISO-8601 timestamp。
- `recall topic --query "关键词"` 按主题检索相关 claims，返回结构化结果。
- `recall overview` 跨 person 语义级时间段回顾：`uv run openeternal recall overview --since 2026-01-01 --until 2026-12-31`；`uv run openeternal recall overview --since 2026-01-01 --until 2026-12-31 --format json`
- `recall feedback --claim-id <claim_id> --signal positive|negative|neutral` 对 claim 质量提交反馈，反馈会影响 memory promotion 权重。
- `memory candidates --action promote|demote` 会返回当前 eligible candidates 列表，用于 operator 在执行 `memory promote/demote/cleanup` 之前先看清楚；该命令不会顺带修改任何 memory row。若显式传 `--now-iso`，该参数必须是有效的 ISO-8601 timestamp。
- `memory promote-candidates` 会对当前仍满足 eligibility 的 promotion candidates 执行 batch promote，并写入 transition log；如果某条 claim 同时也满足 demotion eligibility，或执行时已被其他写路径改到别的 level，当前会返回 `skipped` / `unchanged` 并附最小 action-keyed inspect 信息，避免和 stale cleanup 语义打架。若显式传 `--now-iso`，该参数必须是有效的 ISO-8601 timestamp。
- `memory cleanup --level working` 当前按真实 last-seen cutoff 选择 stale working claims，而不是只在“最近创建 rows”中近似抽样；同时会显式返回 `demoted` / `unchanged` / `skipped` 三类最小 operator 审计结果。若某条 stale row 同时也满足 promotion eligibility，或执行时已被其他写路径改到别的 level，当前会保留最小 action-keyed inspect 信息而不是静默择一写入。若显式传 `--now-iso`，该参数必须是有效的 ISO-8601 timestamp。
- `memory transitions --json` 会显式返回每次流转的 `decision_basis`；当前 first-class 覆盖 recall auto-promotion 与 stale cleanup demotion，manual CLI promote/demote 与历史 rows 保持 `decision_basis=null` 兼容。
- Memory 时间窗口过滤：
  - `uv run openeternal memory list --since 2026-04-01 --until 2026-04-30 --json`
  - `uv run openeternal memory transitions --since 2026-04-01 --until 2026-04-30 --json`
  - `uv run openeternal memory stats --since 2026-04-01 --until 2026-04-30 --json`
  - `uv run openeternal memory session-list --session-id <id> --since 2026-04-01 --until 2026-04-30`
- 添加 session memory：`uv run openeternal memory session-add --session-id demo --user-id user:default --content "用户提到喜欢咖啡"`
- 查看 session memory 详情：`uv run openeternal memory session-inspect --session-memory-id <id>`
- `memory auto-maintain --interval 3600` 适合长进程，循环执行提升、降级和过期处理；单次运行或 cron 调度使用 `memory maintain`。
- `memory dream` 运行记忆整合（batch dedup + confidence decay）：
  - 默认 dry-run 模式，只输出统计不修改数据
  - `--no-dry-run` 实际执行：合并 fuzzy duplicates（Jaccard ≥ 0.8），对陈旧 claims 应用指数衰减
  - `--halflife-days 180` 设置衰减半衰期（默认 180 天）
  - `--outdated-threshold 0.3` 设置 outdated 阈值（默认 0.3）
  - 读取 `config.toml` 的 `[dream]` 节作为默认值，CLI 参数覆盖
  - 示例：`uv run openeternal memory dream --dry-run`、`uv run openeternal memory dream --no-dry-run --halflife-days 90`
- 人物召回 CLI 中，`recall person --track-access` 才可能自动提升记忆等级，默认召回是只读的。若某条 claim 确实被提升，返回的 claim 会附带 `auto_promotion`，给出 `from_level` / `to_level` / `reason` / `triggered_by` 和最小决策依据；没发生流转时没有该字段。
- `recall person --show-memory-audit` 现在还可以在 base JSON recall 上额外返回一个 opt-in、read-only 的 `memory_audit` 面：
  - top-level `memory_audit.scope` 固定为 `visible_claims_only`
  - 会汇总当前 visible `claims[]` 的 level counts、promote/demote/mixed eligibility counts，以及本次 recall 真实发生的 `auto_promoted_claim_count`
  - 每条 visible claim 也会附带 additive `memory_audit` block，直接复用 `MemoryLevelManager.inspect_claim()` 的 `eligible_actions` / action-keyed `decision_basis` contract
  - 该字段不会扩成 scheduler 或全库 automation plan；默认关闭，且当前不支持和 `--graph` 混用
- 如果某条 claim 在本次 recall 期间被提升到了当前被排除的 memory level，它不会继续留在本次返回 payload 中。
### 召回答复的证据边界

- `recall person` 与 `recall person --graph` 当前会显式返回 `answer_contract`：
  - `grounded`：存在 active claim + 可追溯 evidence 支撑
  - `speculative`：只有部分支撑、flagged/inferred 支撑或图推断线索
  - `refused`：证据不足或冲突未解，不能安全给结论
- 这个 top-level `answer_contract` 当前基于完整 eligible active claim/evidence support 计算，不随 `--limit-claims` 的展示窗口变化；因此 `grounded_claim_ids` 可能引用未出现在当前 `claims[]` 里的支撑 claim。
- `recall person --graph` 不会因为附带 `related_persons` / `conflict_spotlight` 就改写 top-level `answer_contract`；graph inferred-context 的提示继续只留在 graph sidecar 自己的 `support_mode/support_note`。
- `recall person --graph` 的 graph sidecar 现在也不再受 `--limit-claims` 的 `claims[]` 展示窗口截断；`related_persons`、`graph_overview`、`conflict_spotlight` 会继续基于完整 eligible active recall support 构建。
- `recall person --graph` 现在继续保留 base recall 的 top-level `claim_count` / `claims[]` / `evidence_count` / `evidences[]` display-window surface；兼容字段 `claims_count` / `mentions_count` / `evidence_ids` 继续保留，不再因为 graph mode 丢失基础 JSON 面。
- `recall person --graph` 的 `first_seen` / `last_seen` 现在也不再受 `--limit-evidence` 的 `evidences[]` 展示窗口截断；时间骨架会继续基于完整 visible matched evidence 计算。graph top-level `evidence_count` 继续与 base recall 同义，表示完整 matched visible evidence 总数；`evidences[]` / `evidence_ids` 则继续保持 display-window 语义。
- `recall person --graph --show-scores` 现在也会把 rerank debug 字段透传到 top-level `claims[]`；graph mode 不再静默忽略这个显式 flag。
- `recall person` / `recall person --graph` 当前不会因为共享 evidence overlap，就把其他 `person:*` 实体的 claim 当作当前人的 top-level person facts；共享 evidence 继续只允许 topic / project / preference / relation 等 non-person side claims 进入该人的 recall surface。
- 当 `refused` 的原因是 `conflict_detected` 时，`answer_contract` 现在会附带一个代表性 `conflict_receipt`，最小返回 `grounded_claim_id`、`counterparty_claim_id`、`counterparty_claim`、`relation_ids`、`distance`、`conflict_count`、`max_confidence` 与 `summary`，便于后续用 `graph explain-conflicts` / `claim` drill-down 继续排查。
- 这个 top-level `conflict_receipt` 是 grounded refusal artifact；它和 `recall person --graph` 里的 speculative `conflict_spotlight` 不是同一语义面，不能混用。
- `recall person --graph` 的图关系默认属于 speculative context，而不是 grounded fact。

### 抽取结论与写回关系

抽取高信号记忆候选时，建议不要直接盲跑最近 evidence，而是显式收窄：
```
uv run openeternal extract run --limit 20 --source-type chat_text --self-only --min-content-length 120
```
- Extract 时间窗口过滤：`uv run openeternal extract run --since 2026-04-01 --until 2026-04-30 --limit 20`

当前默认行为还会跳过已经被 active claims 引用过的 evidence，避免重复吃同一批记录；只有明确要复查旧 evidence 时，才改用：
```
uv run openeternal extract run --limit 20 --source-type chat_text --self-only --min-content-length 120 --include-claimed-evidence
```

如果新抽出的 claim 与已有 active claim 在 `entity_key`、`claim_type` 和规范化后的 `content` 上完全一致，`extract run` 不会新增重复 row，而是把新的 `evidence_ids` 合并到已有 claim；命令输出中的 `claims_merged_exact_duplicates` 会显式报告这类命中数量。若后续开启 `--infer-relations` 或 `--write-relations`，这类 merge 后的 persisted active claim 仍会继续算作当前批触达 claim，不会因为 duplicate guard 被整体踢出 relation bridge；同时 bridge-only lookback window 也会使用本轮触达时间，而不是旧 row 的原始 `created_at`。

对于 `claim_type=relation`，relation candidate bridge 现在还会使用最小 bridge-only `relation_scope_key`：例如 `user.relation.xiaoli.history` 与 `user.relation.xiaoli.current` 会按共享 scope `user.relation.xiaoli` 进入同一 candidate / inference / optional writeback 面；这不会改写持久化 `entity_key`，也不会放宽 exact duplicate merge。

`graph_candidate_preview_json` 现在会额外返回 `left_entity_key` 与 `right_entity_key`，用于把 candidate scope 与底层 claim 的 persisted exact key 区分开。

如果开启 `--infer-relations` 或 `--write-relations`，relation candidate audit、relation inference 与 relation writeback 只会消费当前批次 `state=active` 的 claims。被 `MemorySafetyGate` 标成 `flagged` 的 claim 仍会入库用于审计，但不会参与 relation proposal / writeback。

如果 `--write-relations` 命中可判定 rejection，`relation_write_failure_preview_json` 现在会尽量透传稳定的 `failure_reason`；当前最小 contract 至少覆盖 `missing_claim_endpoint` 与 `referential_integrity_lost`，只有真正异常才继续使用 generic `write_error`。

如果当前批 active claims 的 `entity_key` 命中了库里已有的 active claims，relation candidate audit、relation inference 与 relation writeback 现在也会桥接这些已有 active claims；但候选 pair 仍严格要求至少一端来自当前批 active claim，不会顺手回填 existing-existing relations。

如果 relation writeback 命中了已有 relation，系统现在会合并旧 `evidence_ids` 与本轮 `evidence_ids`，保留稳定去重后的 provenance；不会再用新批次 evidence 直接覆盖旧支撑链。

如果已有 relation 是用户手工写入的（`inferred_by=user`），后续 rule/llm 自动 writeback 不会覆盖它的 `inferred_by` 和 `confidence`；系统只会继续合并 provenance，并更新 `updated_at`。

对非 `user` relation，重复自动 writeback 也不会再用更低 `confidence` 降级已有 relation；只有更高置信度的新结果才会提升现有 `confidence`。同时，只有真正提升了 stored `confidence` 的新自动结果，才会更新 stored `inferred_by`；较低或相同置信度的自动 writer 不会再改写已有 relation writer。

## 8. SOP 管理

- 列出 SOP：`uv run openeternal sop list --json`
- 按 SOP ID 查看执行历史，例如 `uv run openeternal sop audit db-safety --json`。

Python wheel 随附供 CLI 使用的 [SOP 英文原件](sops/README.md)。在源码检出目录中，如果没有随包副本，CLI 会读取 `docs/sops/` 中的原件。中文说明见 [SOP 索引](i18n/sops/README.zh-CN.md)。

## 8.1 LLM 调试

- 用已配置的 LLM 生成文本：`uv run openeternal llm generate --prompt "你好"`。
- 默认 JSON 人物召回不依赖 LLM；用 `recall person --format summary` 生成叙述前，请先配置服务商并确认哪些内容可能发送给它。

## 8.2 MCP 使用

OpenEternal 可以作为 MCP Server 接入 Claude Desktop、Cursor 等 MCP Host。详见 [MCP 配置](mcp_setup.md)。

**Server 模式**（供 Claude Desktop 等 Host 调用）：
- 安装后入口：`openeternal mcp serve`
- 提供 11 个工具：ingest、recall、claim、evidence search、graph、person tag
- 内置安全门禁（PII 检测、注入防护）和审计日志
- 传输协议：stdio
- 工具分类和审批策略见[工具清单](mcp_tools.zh-CN.md)与 [MCP 配置](mcp_setup.md)。

**内置 MCP client CLI**（连接配置中的外部 server）：
- 列出工具：`openeternal mcp list-tools --server <name>`
- 调用工具：`openeternal mcp call-tool --server <name> --tool <tool_name> --args '{"key": "value"}'`
- 批量调用：`openeternal mcp batch --server <name> --tools '[{"tool":"<tool_name>","args":{}}]'`
- `list-tools` 不接受 `--transport` / `--command`；transport 和 command 来自 MCP config。

## 9. 质量检查与审计日志

- 统一检查入口：`uv run python scripts/run_governance_checks.py`（ruff、mypy、pytest、coverage、临时库 smoke、影子库 `db doctor --strict`）。
- 可选 pre-commit：`uv run pre-commit install`，之后提交时自动运行 governance + gitleaks。
- Reliability smoke：`uv run python scripts/run_reliability_smoke.py --mode temp_db_mutation --no-output`（只用临时库，不读真实数据）。
- 操作审计日志：`uv run openeternal db audit-log --limit 20`
  - 按 group/status 过滤：`uv run openeternal db audit-log --group ingest --status success`
  - 时间窗口：`uv run openeternal db audit-log --since 2026-04-01 --until 2026-04-30`
  - ingest、extract run、claim 写操作、graph link、evidence delete、identity、memory、tag 等写命令自动记录审计日志
- 审计日志清理：`uv run openeternal db audit-log-cleanup --days 90 --dry-run`（预览）；去掉 `--dry-run` 实际删除。

## 10. 常见问题（Troubleshooting）

- 如果网络不允许访问价格表，且启动时 LiteLLM 提示 `Failed to fetch remote model cost map`，可在启动 OpenEternal 前给进程设置环境变量 `LITELLM_LOCAL_MODEL_COST_MAP=true`。LiteLLM 会改用随版本附带的价格表，可能落后于最新价格。该设置只跳过价格表下载；已配置的远程模型调用仍需联网。
- doctor 提示 legacy 文件：归档或清理 `.openeternal/exports/legacy-archive/` 下不再需要的历史文件。
- wechat 未配置 self identity：先执行 `identity set-self` 再进行真实写入。
- 想把 WeChat sender/contact 绑定到人物体系：先执行 `identity resolve-wechat-senders --dry-run` 看预计写入量，再执行真实命令。
- `db doctor` 提示 alias collision 或 multiple self identities：先修复 identity 真相源，再继续做 recall/contact 相关扩展，否则人物解析会带歧义。
- `db doctor` 提示 `claim_relations` duplicate directed edges 或 orphan claim endpoints：先把相关 relation 当作结构性数据 bug 处理；当前 doctor 只负责暴露风险，不代表 schema 已经有 UNIQUE/FK 兜底。
- 如果准备推进 `claim_relations` unique migration，先执行 `db preflight-claim-relations-unique --json --strict`；它现在不仅检查 readiness / blocker，还会显式返回 `migration_state`、`already_applied`、`schema_contract_enforced`、`canonical_db_path`、`resolved_db_is_canonical`、`audit_target_has_relevant_tables`、`explicit_execution`、`mutation_boundary` 与 `recommended_steps`，但仍不会真的执行 migration。non-canonical target 仍可被只读审计，但不会再被宣告为 `ready_for_unique_migration=true`。
- 迁移顺序见[数据库管理](#4-数据库管理cli)。即使非正式库已经具备迁移后的 schema，也只能用于审计：`preflight --strict` 不会把它当作成功路径，显式迁移也会拒绝。`requires_backup` 只描述正式库的迁移路径，两条正式库成功路径均返回 `post_migration_audit`。
- 想手动操作备份：直接查看 `.openeternal/exports/backups/`，选择目标 `.db` 文件传给 `db restore --from ... --force`。
- `openeternal_extract_*.db` 不要当成生产真相源：它们更适合做 claim/extract 的影子审计与 probe，真实能力判断仍应回到 `.openeternal/db/openeternal.db`。
- 如果你执行了 `db import-legacy` 或 `db restore` 这类直接改 SQLite 文件的操作，新的命令会自动拿到新的 DB runtime；不需要额外手动清 cache。
- `extract run` 如果你是要继续扩窗而不是重审旧样本，保持默认 `--skip-claimed-evidence` 即可；只有确实想重吃已处理 evidence 时才显式加 `--include-claimed-evidence`。
- 如果 `claims_extracted` 下降但 `claims_merged_exact_duplicates` 上升，这通常不是抽取失败，而是 exact duplicate guard 正在把重复 claim 合并进已有 provenance；如果同时开启了 relation audit / inference，这些被 merge 的 active claims 仍然可以继续参与当前批 relation bridge。
- mem0 探针报缺密钥：补环境变量中的 provider/API Key 或忽略（脚本自动跳过）。
- mem0 embedder 调用异常：优先检查是否重复定义了 `OPENETERNAL_MEM0_EMBEDDER_API_KEY` 环境变量，避免后部 placeholder 覆盖真实值。

## 11. 参考

- [文档索引](README.zh-CN.md)
- [架构概览](architecture/overview.zh-CN.md)
- [MCP 配置](mcp_setup.md)
