# 架构概览（L2）

[English](overview.md) · 简体中文

> 这是当前架构导览。路由和工具数量应从组装完成的应用或服务对象中重新计算；本页不记录历史运维计数。

## 目标

- 以本地证据库和知识库为主。
- 让证据（Evidence）、声明（Claim）与召回／图谱之间的链路可追溯。
- 默认使用 SQLite，并为备份和恢复提供明确的安全约束。
- CLI、FastAPI 和 MCP 在适用时复用同一应用服务边界。

## 运行组件

- `src/openeternal/core/`：声明抽取、图谱、召回、记忆、对话和安全等领域策略。
- `src/openeternal/interfaces/service.py`：应用服务门面 `ServiceContext`。
- `src/openeternal/cli/`：Typer 命令，包括 `openeternal serve` 和 `openeternal mcp serve`。
- `src/openeternal/interfaces/mcp/`：本地 FastMCP STDIO 适配器。
- `web/server/`：FastAPI 适配器，负责提供已打包的 SPA 静态资源。
- `web/src/`：React/Vite 前端。
- `src/openeternal/infrastructure/`：SQLite 存储与迁移、配置、LLM、MCP 客户端和日志。
- `src/openeternal/adapters/`：本地媒体、Obsidian、微信、mem0 等来源适配器。

运行时路由和工具数必须从组装完成的 FastAPI 应用和 MCP 服务重新计算；文件数或装饰器数不是接口契约。

## 数据流

```text
Source adapters
    |
    v
Evidence store -> extraction/safety -> Claims -> graph relations
       |                              |
       +------------- recall --------+

Domain + application services
       |             |              |
      CLI         FastAPI        MCP STDIO
```

目标规则：协议适配器负责解析输入、检查权限、映射错误；领域层和应用服务层负责业务校验、事务和持久化。现存差距见 [Agent 集成边界](agent-integration-boundary.md)：部分 Web 路由仍直接使用 session/store，MCP 审计日志仍写在 `ServiceContext` 之外。

## 存储

数据根目录默认为 `~/.openeternal/`，可用 `OPENETERNAL_DATA_DIR` 覆盖。

```text
~/.openeternal/
  db/openeternal.db
  exports/backups/
  logs/
  sources/
  state/
  vector/
```

- SQLite 是权威的本地数据库。
- 版本化迁移位于 [migrations.py](../../src/openeternal/infrastructure/db/migrations.py)。
- 连接启用外键、WAL、busy timeout 和 normal synchronous 模式。
- 文件级恢复或导入会先清除缓存中的数据库运行实例，再替换文件。
- 恢复时先验证临时副本，创建恢复前备份，再原子替换目标文件。
- 探测用或影子数据库与报告是运行时产物，不代表当前功能契约。

## 主要数据契约

- `evidence`：面向保留原始来源的记录，含元数据和软删除状态。
- `claim`：结构化结论，含证据引用、置信度、状态和记忆字段。
- `claim_relations`：带来源和置信度的有向图谱边。
- 身份相关：`user`、`person`、`platform_identity`、`person_alias`。
- 会话、记忆和审计表支持对话、记忆生命周期和操作历史。

Evidence／Claim 的 JSON 字段由应用校验；并非所有 JSON 结构都由 SQLite 强制约束。数据库迁移必须保持显式、版本化。

## 对外入口

### CLI

主要运维入口。安装后的命令为 `openeternal`。对外命令必须使用构建出的 wheel 验证，不能只测可编辑安装。

### Web

`openeternal serve` 启动 FastAPI 并提供打包后的前端。源码开发可以直接运行 uvicorn/Vite；发布版不能依赖仓库中的文件路径。

### MCP

`openeternal mcp serve` 仅提供本地 STDIO。工具列表、审批规则和已知风险见 [MCP 工具](../mcp_tools.zh-CN.md)、[MCP 配置](../mcp_setup.md)和[工具契约矩阵](../mcp/tool-contract-matrix.md)。

目前不提供远程 MCP、OAuth、多用户托管、插件或多供应商 Chat。

## 验证范围

- 后端与治理：`uv run pytest -q`、`uv run python scripts/run_governance_checks.py`。
- 前端：Vitest 和生产构建。
- 发布产物：检查 wheel 内容，并在干净环境中测试 CLI、Web、SPA 和 MCP。
- 数据安全：完整的备份／恢复往返测试，并模拟文件替换失败。
