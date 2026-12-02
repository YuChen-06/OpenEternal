# 基础设施模块（L2）

简体中文 · [English](README.md) · [文档索引](../../../docs/README.md)

为以 CLI 为主的 MVP 提供持久化、外部服务网关、MCP 基础设施和共享数据路径。

## 子模块

- `db/`
  - `models.py`：ORM 实体（Evidence、Claim、ClaimRelation、ConflictAudit、SessionMemory、MemoryLevelTransition、User/Person/Identity/Alias）
  - `session.py`：数据库引擎工厂，连接时应用 PRAGMA（外键、WAL、超时、同步模式）
  - `migrations.py`：轻量版本化迁移与模式版本表
  - `diagnostics.py`：`db status/doctor/backup/restore/import-legacy` 所用的诊断和维护逻辑；审计证据表结构和 PRAGMA
  - `evidence_store.py`、`claim_store.py`、`graph_store.py`：证据（插入或更新、规划、人物标记）、声明和图存储
- `llm/`：与提供方解耦的 LLM 网关（OpenRouter、Ollama 等）
- `mcp/`：客户端及其 SDK；服务端入口位于 [MCP 接口](../interfaces/mcp/server.py)
- `paths.py`：数据根目录和约定路径

## 输入和输出

- 输入：适配器载荷（证据）、CLI 参数、环境变量（`OPENETERNAL_*`）
- 输出：SQLite 记录、JSON 导出、结构化 CLI 输出（`--json`）

## 不变量

- 使用 UTC 时间戳（ISO-8601，带 `Z`）。
- 元数据字段的 JSON 序列化应保持确定性。
- Doctor 必须报告偏移及运行时 PRAGMA 状态；启用 `--strict` 时，警告也会使结果不通过。

## 契约

- 引擎创建统一经过 `create_sqlite_engine`，以确保应用 PRAGMA。
- 存储层不得绕过会话工厂。

## 运行时文件

- 主库：`.openeternal/db/openeternal.db`
- 探测库或影子库：`.openeternal/db/openeternal_extract_*.db`
  - 仅在仍用于进行中的审计或抽取期间保留。
- 备份：`.openeternal/exports/backups/openeternal-*.db`
  - 保留进行中或已完成的检查点所引用的快照，以及最近一次高风险写入的回滚点。
- 状态文件：
  - `.openeternal/state/local_media_cursor.json` 仅用于本地媒体的增量导入。
  - `.openeternal/state/wechat_ingest_state.json` 仅用于同步发生变动的微信文件。
  - 本地媒体游标的正常运行状态不得残留 pytest 临时目录。
- 旧版归档：`.openeternal/exports/legacy-archive/` 只用于归档，不代表当前运行状态。

## 边界情况

- 旧库 `.openeternal/core/main.db` 同时存在时，Doctor 发出警告，导入工具迁移选定表。
- 证据元数据存在混用的路径格式时，诊断会报告偏移并列出样例。

## 验证

- 单元测试：`uv run pytest -q`。
- `uv run openeternal db status` 和 `uv run openeternal db doctor` 会报告表、计数、证据审计和 PRAGMA 信息。
