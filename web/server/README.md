# OpenEternal Web 服务端

<a id="webserver"></a>

[English](README.en.md)

FastAPI 后端，为 React/Vite 前端提供 Web API。下表按 HTTP 方法与路径去重，共列出 86 项；实际运行的接口定义和请求参数可查阅本机的 [OpenAPI 文档](http://127.0.0.1:8000/docs)。Web API SSE 不等同于 MCP 服务的传输协议。

<a id="启动"></a>
<a id="前端代理"></a>

## 本地开发

从仓库根目录运行：

```bash
uv sync --locked --extra web
uv run --no-sync uvicorn web.server.main:app --reload --host 127.0.0.1 --port 8000
```

前端开发另开一个终端，在 `web/` 下运行 `npm ci` 和 `npm run dev`。[`vite.config.ts`](../vite.config.ts) 将 `/api` 代理至 `http://localhost:8000`，可通过 `VITE_API_TARGET` 改写。

## 认证与权限

- `/api/health` 可直接访问。普通 API 路由在生产模式下要求 Bearer 鉴权，开发模式（`OPENETERNAL_ENV=development`）会跳过这项检查。
- `POST /api/upload` 和 `GET /api/files/{filename}` 在两种模式下都需要有效的 Bearer token。可设置 `OPENETERNAL_API_KEY` 以使用固定密钥，并通过 `Authorization: Bearer <key>` 请求头发送。浏览器应用目前不支持输入 API 密钥，这些文件接口以及生产模式下的所有受保护接口都需要使用能够发送 Bearer token 的 API 客户端。
- 标为「是」的路由还需要单独的管理鉴权。设置 `OPENETERNAL_ADMIN_TOKEN`，并通过 `X-Admin-Token` 请求头发送。仅当未配置管理 token 时，开发模式才会跳过该检查。生产模式必须配置管理 token。
- 开发模式请仅绑定回环地址，在独立的数据库和数据目录中使用示例数据。参见[使用指南](../../docs/USAGE.md)。

## API 端点

<a id="health"></a>

### 健康检查

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| GET | `/api/health` | 健康检查 | — |

<a id="recall--person"></a>

### 召回与人物

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| GET | `/api/persons/{name}/card` | 查询人物记忆卡片 | — |
| POST | `/api/recall/feedback` | 记录用户反馈以改善召回质量 | — |
| POST | `/api/ingest` | 以 JSON 提交服务器数据目录内的文件，将它导入 Evidence 库 | 是 |
| POST | `/api/ingest/batch` | 批量导入服务器文件到 Evidence 库（最多 20 个） | 是 |
| POST | `/api/tag` | 标注/取消标注 evidence 与 person 关联 | — |

<a id="evidence"></a>

### Evidence（证据）

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| GET | `/api/evidence/search` | 搜索 Evidence（支持 source_type 过滤） | — |
| GET | `/api/evidence/list` | 分页列出 Evidence（支持 source_type / since / until 过滤） | — |
| GET | `/api/evidence/export` | 导出 Evidence 为 JSON | — |
| POST | `/api/evidence/text` | 添加文本内容为 Evidence | — |
| GET | `/api/evidence/batch` | 按 IDs 批量获取 Evidence（最多 100 条） | — |
| POST | `/api/evidence/batch-delete` | 批量软删除 Evidence | 是 |
| POST | `/api/evidence/vector-search` | 向量语义搜索 Evidence | — |
| GET | `/api/evidence/{evidence_id}` | 获取单条 Evidence 详情 | — |
| DELETE | `/api/evidence/{evidence_id}` | 软删除 Evidence | 是 |

<a id="claims"></a>

### Claim（记忆结论）

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| GET | `/api/claims` | 列出 Claims（支持过滤） | — |
| GET | `/api/claims/flagged` | 列出被标记（flagged）的 Claims，含关联 Evidence | — |
| GET | `/api/claims/search` | 全文搜索 Claim（FTS5，不可用时回退） | — |
| GET | `/api/claims/stats` | 聚合 Claim 统计（按 state/type/namespace/memory_level） | — |
| GET | `/api/claims/batch` | 批量获取 Claims（按 IDs） | — |
| GET | `/api/claims/entities` | 列出 distinct entity_keys（自动补全） | — |
| POST | `/api/claims/batch-update-state` | 批量更新 Claim 状态 | 是 |
| POST | `/api/claims/batch-delete` | 批量软删除 Claims | 是 |
| GET | `/api/claims/audit` | Claim 审计信息 | — |
| POST | `/api/claims/review-flags` | 审核标记的 Claims | 是 |
| POST | `/api/claims` | 手动创建 Claim | 是 |
| GET | `/api/claims/{claim_id}` | 获取单条 Claim 详情（含 evidence_ids、metadata） | — |
| PATCH | `/api/claims/{claim_id}/state` | 更新 Claim 状态（active/superseded/flagged/incorrect/outdated） | 是 |
| DELETE | `/api/claims/{claim_id}` | 软删除 Claim | 是 |

<a id="graph"></a>

### 图谱

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| GET | `/api/graph/neighbors` | 查询 Claim 图谱邻居 | — |
| GET | `/api/graph/explain` | 解释 Claim 图谱关系 | — |
| GET | `/api/graph/conflicts` | 解释 Claim 冲突关系 | — |
| GET | `/api/graph/paths` | 查找两个 Claim 之间的图路径 | — |
| POST | `/api/graph/relations` | 创建 Claim 间图关系 | — |
| POST | `/api/graph/prune` | 清理低置信度/过期图关系 | 是 |
| GET | `/api/graph/stats` | 图谱统计信息 | — |
| GET | `/api/graph/audit` | 图谱健康审计 | — |

<a id="extraction"></a>

### 抽取

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| POST | `/api/extract` | 同步执行 extraction | 是 |
| GET | `/api/extract/persons` | 列出可用于 extraction 的 persons | — |
| POST | `/api/extract/preview` | 预览 extraction 结果（不写入数据库） | 是 |
| POST | `/api/extract/stream` | SSE 流式 extraction（实时进度） | 是 |

<a id="conversations"></a>

### 对话

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| GET | `/api/conversations` | 列出对话 | — |
| POST | `/api/conversations` | 创建对话 | 是 |
| GET | `/api/conversations/{conversation_id}` | 获取对话详情 | — |
| DELETE | `/api/conversations/{conversation_id}` | 删除对话 | 是 |
| PATCH | `/api/conversations/{conversation_id}` | 更新对话 | 是 |
| POST | `/api/conversations/{conversation_id}/messages` | 发送消息 | — |
| POST | `/api/conversations/{conversation_id}/stream` | SSE 流式对话 | — |
| GET | `/api/conversations/{conversation_id}/messages` | 获取消息列表 | — |

<a id="settings"></a>

### 设置

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| GET | `/api/settings/llm` | 获取 LLM 配置 | — |
| PUT | `/api/settings/llm` | 更新 LLM 配置 | 是 |
| GET | `/api/settings/llm/health` | 检查 LLM provider 是否已配置（不发起实际连接） | — |
| POST | `/api/settings/llm/test` | 测试 LLM provider 连通性 | 是 |
| GET | `/api/settings/dream` | 获取 Dream 配置 | — |
| PUT | `/api/settings/dream` | 更新 Dream 配置 | 是 |
| GET | `/api/settings/toml` | 获取 config.toml 原始内容 | — |
| PUT | `/api/settings/toml` | 写入 config.toml 原始内容 | 是 |
| POST | `/api/settings/open-file` | 在系统文件管理器中打开文件 | 是 |
| GET | `/api/settings/data-dir` | 获取数据目录路径与存在状态 | — |

<a id="logs"></a>

### 日志

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| GET | `/api/logs` | 读取应用日志（支持级别过滤） | 是 |
| GET | `/api/logs/list` | 列出所有日志文件 | 是 |
| POST | `/api/logs/clear` | 清空日志 | 是 |
| DELETE | `/api/logs/{filename}` | 删除指定日志文件 | 是 |

<a id="identity"></a>

### 身份

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| POST | `/api/identity/set-self` | 设置当前用户身份 | 是 |
| GET | `/api/identity/persons` | 列出所有已知人物 | — |
| POST | `/api/identity/resolve-wechat` | 解析微信联系人身份 | 是 |

<a id="memory"></a>

### 分层记忆

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| GET | `/api/memory/stats` | 多层记忆统计 | — |
| GET | `/api/memory/list` | 按记忆层级列出 Claims | — |
| POST | `/api/memory/promote` | 将 Claim 提升到更高层级 | 是 |
| POST | `/api/memory/demote` | 将 Claim 降级到更低层级 | 是 |
| POST | `/api/memory/maintain` | 执行记忆维护（过期降级等） | 是 |
| GET | `/api/memory/candidates` | 列出可提升的候选 Claims | — |
| POST | `/api/memory/promote-candidates` | 批量提升候选 Claims | 是 |
| GET | `/api/memory/inspect/{claim_id}` | 查看 Claim 的记忆层级详情 | — |
| GET | `/api/memory/transitions` | 查看记忆层级变迁历史 | — |
| POST | `/api/memory/cleanup` | 清理过期/低置信度记忆 | 是 |
| POST | `/api/memory/dream` | 执行 Dream 记忆整合 | 是 |

<a id="database"></a>

### 数据库

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| POST | `/api/db/backup` | 备份数据库 | 是 |
| POST | `/api/db/restore` | 从备份目录内的路径恢复数据库；需提交 `confirm: "RESTORE"` | 是 |
| GET | `/api/db/doctor` | 数据库健康检查 | 是 |
| GET | `/api/db/doctor/history` | 最近的数据库 doctor 运行记录 | 是 |
| GET | `/api/db/dashboard` | 数据库仪表盘概览 | 是 |
| POST | `/api/db/cleanup` | 清理数据库 | 是 |
| GET | `/api/db/status` | 数据库路径、schema 版本、表计数与完整性状态 | — |

<a id="upload"></a>

### 上传

| 方法 | 路径 | 说明 | 管理权限 |
|---|---|---|---|
| POST | `/api/upload` | 上传文件到导入队列 | — |
| GET | `/api/files/{filename}` | 获取已上传的文件 | — |

数据库状态路由在源码中有两处注册，表中只计一次。运行时先匹配已挂载的数据库 router；对应返回值以该路由及其服务为准。

## 架构

路由在适用时复用核心逻辑。多数通过 `ServiceContext`，包括轻量健康检查在内的少数端点直接使用基础设施依赖。请求和响应模型主要位于 [`schemas.py`](schemas.py)，部分定义在各自路由中。数据契约见 [API 与 Schema 参考](../../docs/api-schema.md)。
