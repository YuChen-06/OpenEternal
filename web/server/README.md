# web/server

FastAPI 后端，提供 OpenEternal Web API（86 个端点，按 path+method 去重统计）。

前端页面：Home、PersonCard、EvidenceSearch、Claims、Chat、Graph、Settings、Logs、Extract（React/Vite/Tailwind/shadcn/ui）。

## 启动

```bash
uv pip install -e ".[web]"
uvicorn web.server.main:app --reload --port 8000
```

## API 端点

### Health

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/health` | 健康检查 |

### Recall / Person

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/persons/{name}/card` | 查询人物记忆卡片 |
| POST | `/api/recall/feedback` | 记录用户反馈以改善召回质量 |
| POST | `/api/ingest` | 导入文件到 Evidence 库 |
| POST | `/api/ingest/batch` | 批量导入文件到 Evidence 库（需 admin token） |
| POST | `/api/tag` | 标注/取消标注 evidence 与 person 关联 |

### Evidence

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/evidence/search` | 搜索 Evidence（支持 source_type 过滤） |
| GET | `/api/evidence/list` | 分页列出 Evidence（支持 source_type / since / until 过滤） |
| GET | `/api/evidence/export` | 导出 Evidence 为 JSON |
| POST | `/api/evidence/text` | 添加文本内容为 Evidence |
| GET | `/api/evidence/batch` | 按 IDs 批量获取 Evidence（最多 100 条） |
| POST | `/api/evidence/batch-delete` | 批量软删除 Evidence |
| POST | `/api/evidence/vector-search` | 向量语义搜索 Evidence |
| GET | `/api/evidence/{evidence_id}` | 获取单条 Evidence 详情 |
| DELETE | `/api/evidence/{evidence_id}` | 软删除 Evidence |

### Claims

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/claims` | 列出 Claims（支持过滤） |
| GET | `/api/claims/flagged` | 列出被标记（flagged）的 Claims，含关联 Evidence |
| GET | `/api/claims/search` | 全文搜索 Claims（FTS5 with ILIKE fallback） |
| GET | `/api/claims/stats` | 聚合 Claim 统计（按 state/type/namespace/memory_level） |
| GET | `/api/claims/batch` | 批量获取 Claims（按 IDs） |
| GET | `/api/claims/entities` | 列出 distinct entity_keys（自动补全） |
| POST | `/api/claims/batch-update-state` | 批量更新 Claim 状态 |
| POST | `/api/claims/batch-delete` | 批量软删除 Claims |
| GET | `/api/claims/audit` | Claim 审计信息 |
| POST | `/api/claims/review-flags` | 审核标记的 Claims |
| POST | `/api/claims` | 手动创建 Claim |
| GET | `/api/claims/{claim_id}` | 获取单条 Claim 详情（含 evidence_ids、metadata） |
| PATCH | `/api/claims/{claim_id}/state` | 更新 Claim 状态（active/superseded/flagged/incorrect/outdated） |
| DELETE | `/api/claims/{claim_id}` | 软删除 Claim |

### Graph

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/graph/neighbors` | 查询 Claim 图谱邻居 |
| GET | `/api/graph/explain` | 解释 Claim 图谱关系 |
| GET | `/api/graph/conflicts` | 解释 Claim 冲突关系 |
| GET | `/api/graph/paths` | 查找两个 Claim 之间的图路径 |
| POST | `/api/graph/relations` | 创建 Claim 间图关系 |
| POST | `/api/graph/prune` | 清理低置信度/过期图关系 |
| GET | `/api/graph/stats` | 图谱统计信息 |
| GET | `/api/graph/audit` | 图谱健康审计 |

### Extraction

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/extract` | 同步执行 extraction |
| GET | `/api/extract/persons` | 列出可用于 extraction 的 persons |
| POST | `/api/extract/preview` | 预览 extraction 结果（不写入数据库） |
| POST | `/api/extract/stream` | SSE 流式 extraction（实时进度） |

### Conversations

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/conversations` | 列出对话 |
| POST | `/api/conversations` | 创建对话 |
| GET | `/api/conversations/{conversation_id}` | 获取对话详情 |
| DELETE | `/api/conversations/{conversation_id}` | 删除对话 |
| PATCH | `/api/conversations/{conversation_id}` | 更新对话 |
| POST | `/api/conversations/{conversation_id}/messages` | 发送消息 |
| POST | `/api/conversations/{conversation_id}/stream` | SSE 流式对话 |
| GET | `/api/conversations/{conversation_id}/messages` | 获取消息列表 |

### Settings

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/settings/llm` | 获取 LLM 配置 |
| PUT | `/api/settings/llm` | 更新 LLM 配置 |
| GET | `/api/settings/llm/health` | 检查 LLM provider 是否已配置（不发起实际连接） |
| POST | `/api/settings/llm/test` | 测试 LLM provider 连通性（需 admin token） |
| GET | `/api/settings/dream` | 获取 Dream 配置 |
| PUT | `/api/settings/dream` | 更新 Dream 配置 |
| GET | `/api/settings/toml` | 获取 config.toml 原始内容 |
| PUT | `/api/settings/toml` | 写入 config.toml 原始内容 |
| POST | `/api/settings/open-file` | 在系统文件管理器中打开文件 |
| GET | `/api/settings/data-dir` | 获取数据目录路径与存在状态 |

### Logs

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/logs` | 读取应用日志（支持级别过滤） |
| GET | `/api/logs/list` | 列出所有日志文件 |
| POST | `/api/logs/clear` | 清空日志 |
| DELETE | `/api/logs/{filename}` | 删除指定日志文件 |

### Identity

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/identity/set-self` | 设置当前用户身份 |
| GET | `/api/identity/persons` | 列出所有已知人物 |
| POST | `/api/identity/resolve-wechat` | 解析微信联系人身份 |

### Memory

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/memory/stats` | 多层记忆统计 |
| GET | `/api/memory/list` | 按记忆层级列出 Claims |
| POST | `/api/memory/promote` | 将 Claim 提升到更高层级 |
| POST | `/api/memory/demote` | 将 Claim 降级到更低层级 |
| POST | `/api/memory/maintain` | 执行记忆维护（过期降级等） |
| GET | `/api/memory/candidates` | 列出可提升的候选 Claims |
| POST | `/api/memory/promote-candidates` | 批量提升候选 Claims |
| GET | `/api/memory/inspect/{claim_id}` | 查看 Claim 的记忆层级详情 |
| GET | `/api/memory/transitions` | 查看记忆层级变迁历史 |
| POST | `/api/memory/cleanup` | 清理过期/低置信度记忆 |
| POST | `/api/memory/dream` | 执行 Dream 记忆整合 |

### Database

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/db/backup` | 备份数据库 |
| POST | `/api/db/restore` | 恢复数据库；需 admin token、备份目录内路径及 `confirm: "RESTORE"` |
| GET | `/api/db/doctor` | 数据库健康检查 |
| GET | `/api/db/doctor/history` | 最近 doctor 运行历史（需 admin token） |
| GET | `/api/db/dashboard` | 数据库仪表盘概览 |
| POST | `/api/db/cleanup` | 清理数据库 |
| GET | `/api/db/status` | 数据库状态（计数、覆盖率、表大小、最近错误） |

### Upload

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/upload` | 上传文件到导入队列 |
| GET | `/api/files/{filename}` | 获取已上传的文件 |

## 前端代理

`vite.config.ts` 已配置 `/api` 代理到 `localhost:8000`。
开发时前端 `npm run dev` + 后端 `uvicorn` 同时运行即可。

## 架构

所有路由通过 `ServiceContext` 访问数据层，与 MCP / CLI 共享同一套 core 逻辑。
请求/响应模型定义在 `schemas.py`。
