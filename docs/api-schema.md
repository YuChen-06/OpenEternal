# API / Schema Reference (Single Source of Truth)

> 本文档用于避免字段漂移（plans / code / tests 必须以此为准对齐）。
> 适用范围：OpenEternal MVP（Evidence / Claim / Identity / mem0 PoC 适配）。
> 说明：`Claim / Evidence / Identity` 字段定义是当前真相源；文末的 mem0 / provider 配置内容仅是 adapter / PoC 参考，不代表 OpenEternal 当前主产品合同。

---

## 0. 术语

- `Evidence`：原始证据载体（对话、文件、媒体元数据等）。
- `Claim`：结构化记忆结论（必须引用 1+ Evidence）。
- `mem0`：第三方记忆引擎（本项目通过 `Mem0Adapter` 接入，不改变 Evidence-first 核心约束）。

---

## 1. Claim（OpenEternal）

### 1.1 目标语义

Claim 是“可长期存储、可检索、可冲突处理、可回滚”的结构化记忆单元。

### 1.2 字段定义（MVP / 当前实现）

```yaml
Claim:
  id: string                 # UUID v7
  claim_type: string         # event|preference|boundary|opinion|identity|relation
  entity_key: string         # 冲突检测键；通用 claim 用 dot-notation，person claim 用 person:<slug>
  content: string            # 自然语言内容
  confidence: number         # 0.0 - 1.0
  evidence_ids: string[]     # 必须非空
  state: string              # active|superseded|flagged|incorrect|outdated
  created_at: string         # UTC ISO-8601
  superseded_by: string|null
  metadata_json: object      # 扩展字段（JSON object）
  memory_level: string       # session|working|long_term
  last_accessed_at: string|null
  access_count: integer
  expires_at: string|null
  promoted_from: string|null
```

### 1.3 不变量（硬约束）

- `evidence_ids.length >= 1`
- `0.0 <= confidence <= 1.0`
- `entity_key` 必须可用于“同类信息”的冲突聚类（同一类事实应落到同一个 key 空间）
- 当前命名约定：
  - 通用 user-scoped keys 使用 dot-notation，例如 `user.preference.food.pizza`
  - person-scoped keys 使用 `person:<slug>`，例如 `person:mother`
  - `person.<slug>` 仅视为历史/非规范形式；新抽取写入应规范化为 `person:<slug>`

---

## 2. Evidence（OpenEternal）

### 2.1 目标语义

Evidence 只负责“定位与可追溯”，不承载推理结论。

### 2.2 当前字段（与当前实现对齐）

```yaml
Evidence:
  id: string
  content: string
  source: string             # 全局唯一 source key
  captured_at: string        # UTC ISO-8601
  ingested_at: string|null   # UTC ISO-8601
  type: string               # text|chat_text|image|video|...
  metadata_json: object
  is_deleted: boolean
  deleted_at: string|null
```

### 2.3 WeChat / people 相关 metadata 约定（当前实现）

`Evidence.metadata_json` 仍是扩展位，但当前 WeChat / identity 主线已依赖以下约定：

```yaml
Evidence.metadata_json:
  sender: object|null        # canonical nested sender metadata
  people: string[]|null      # 绑定到 evidence 的 person ids
```

其中：

- `sender.platform`：当前主要为 `wechat`
- `sender.platform_user_id`：当前 sender/contact resolution 的稳定 identity key
- `sender.account_name`：可选显示名；仅在安全时写入 `person_alias`
- `sender.is_self`：self sender 标记
- `people`：Evidence 已绑定的人物列表；由 `tag evidence` 或 `identity resolve-wechat-senders` 回写

### 2.4 Identity 真相源（当前实现）

当前身份体系只承认数据库中的以下表为真相源：

```yaml
User:
  id: string
  default_person_id: string|null
  created_at: string

Person:
  id: string
  display_name: string
  created_at: string

PlatformIdentity:
  id: string
  person_id: string
  platform: string
  platform_user_id: string
  is_self: boolean
  created_at: string

PersonAlias:
  person_id: string
  alias: string
```

当前约束摘要：

- `user.default_person_id` 是 self anchor
- `(platform, platform_user_id)` 是外部联系人的稳定 identity key
- `person_alias.alias` 逻辑上应保持不歧义；当前由 `db doctor` 审计 collision
- `identity resolve-wechat-senders` 会优先落 `person` / `platform_identity`，alias 只在安全时写入

---

## 3. Chat Settings Override

Both `send_message` and `stream_message` (conversations router) accept an optional `settings` field for per-message LLM overrides. The frontend exposes these via the Chat Settings Panel.

### 3.1 `ChatSettingsOverride` schema

```yaml
ChatSettingsOverride:
  model: string|null           # LLM model override
  system_prompt: string|null   # System prompt override
  temperature: float|null      # Sampling temperature (0.0 - 2.0)
  max_tokens: int|null         # Max tokens for response (256 - 128000)
```

### 3.2 `SendMessageRequest` schema

```yaml
SendMessageRequest:
  content: string              # Message text (1 - 10000 chars), required
  settings: ChatSettingsOverride|null  # Optional per-message LLM overrides
```

### 3.3 Endpoint contract

| Endpoint | Method | Settings support |
|----------|--------|-----------------|
| `/api/conversations/{id}/messages` | POST | `settings` (same schema as stream) |
| `/api/conversations/{id}/stream` | POST | `settings` (same schema as send) |

Both endpoints share `_build_settings_override()` to convert the request into `ChatSettingsOverride`. When `settings` is `null`, the conversation's default LLM configuration is used.

---

## 4. mem0（OSS）接口要点（用于适配，避免误用）

### 3.1 Session Scope 硬约束

mem0 OSS 的 `Memory.add/search/get_all` **至少必须提供一个**：`user_id` / `agent_id` / `run_id`。
否则会抛出验证错误（VALIDATION_001）。

### 3.2 `Memory.add`（OSS）

**签名（核心参数）**：

```python
memory.add(messages, user_id=..., agent_id=..., run_id=..., metadata=..., infer=True, memory_type=None, prompt=None)
```

**返回结构（v1.1+ 常见形态）**：

```json
{
  "results": [
    {
      "id": "...",
      "memory": "...",
      "event": "ADD",
      "created_at": "...",
      "updated_at": "...",
      "metadata": {},
      "score": 0.87
    }
  ],
  "relations": []
}
```

### 6.2 无 Docker 路径：Qdrant local mode（path） + OpenRouter（推荐 PoC 启动）

当你希望使用外部 API（OpenRouter，可选 Claude/Gemini/DeepSeek 等路由）时，可以按 OpenAI-compatible 的方式配置 `openai` provider。

```python
MEM0_LOCAL_OPENROUTER_CONFIG = {
  "vector_store": {
    "provider": "qdrant",
    "config": {
      "path": ".openeternal/vector",
      "collection_name": "openeternal_memories",
      "embedding_model_dims": 1536
    }
  },
  "llm": {
    "provider": "openai",
    "config": {
      "model": "your-openrouter-chat-model",
      "api_key": "<OPENROUTER_API_KEY>",
      "openrouter_base_url": "https://openrouter.ai/api/v1"
    }
  },
  "embedder": {
    "provider": "openai",
    "config": {
      "model": "text-embedding-3-small",
      "api_key": "<OPENROUTER_API_KEY>",
      "openrouter_base_url": "https://openrouter.ai/api/v1"
    }
  }
}
```

说明：

- mem0 OSS 的 `OpenAILLM` 会优先读取环境变量 `OPENROUTER_API_KEY`；但在 PoC 阶段更推荐**显式在 config 里传 `api_key`**，避免与你项目自定义的 `.env` 变量名冲突。
- 你的 `.env` 里使用的是 `OPENETERNAL_OPENROUTER_API_KEY` 等前缀；这对 OpenEternal 自己的配置读取是 OK 的，但 **mem0 不会自动识别这些变量名**。

### 6.3 无 Docker 路径：DeepSeek（chat LLM）+ fastembed（本地 embedding）+ Qdrant local mode（path）

结论（来自 mem0 OSS 源码）：

- mem0 支持 `llm.provider="deepseek"`（通过 OpenAI SDK 调 DeepSeek 的 chat completions）。
- mem0 **不支持** `embedder.provider="deepseek"`（EmbedderFactory 中没有 deepseek），因此 embedding 推荐走本地 `fastembed`（PoC 最稳）。

```python
MEM0_LOCAL_DEEPSEEK_FASTEMBED_CONFIG = {
  "vector_store": {
    "provider": "qdrant",
    "config": {
      "path": ".openeternal/vector",
      "collection_name": "openeternal_memories",
      "embedding_model_dims": 384
    }
  },
  "llm": {
    "provider": "deepseek",
    "config": {
      "model": "deepseek-chat",
      "api_key": "<DEEPSEEK_API_KEY>",
      "deepseek_base_url": "https://api.deepseek.com",
      "temperature": 0.1
    }
  },
  "embedder": {
    "provider": "fastembed",
    "config": {
      "model": "BAAI/bge-small-en-v1.5",
      "embedding_dims": 384
    }
  }
}
```

说明：

- `embedding_model_dims` 必须与 embedder 输出维度一致；`BAAI/bge-small-en-v1.5` 常见为 384 维。
- 若你希望中文效果更好，可后续替换 fastembed 模型，但要同步更新 dims。

DeepSeek 运行前置条件：

- mem0 的 `add/search` 流程会触发 LLM 调用（用于 memory extraction / update），因此 DeepSeek 账号必须具备可用额度。
- 若遇到 `402 Insufficient Balance`：
  - 方案 A：为 DeepSeek 充值/确保余额。
  - 方案 B（仅用于 PoC Phase 1 跑通，不改变向量侧选型）：保持 `Qdrant(path)+fastembed` 不变，把 `llm.provider` 临时切换为 `openai`（OpenRouter）或 `lmstudio`。

### 6.1 无 Docker 路径：Qdrant local mode（path） + LM Studio

当你不想安装 Docker 时，可以使用 QdrantClient 的 local mode：

```python
MEM0_LOCAL_NODOCKER_CONFIG = {
  "vector_store": {
    "provider": "qdrant",
    "config": {
      "path": ".openeternal/vector",
      "collection_name": "openeternal_memories",
      "embedding_model_dims": 1536
    }
  },
  "llm": {
    "provider": "lmstudio",
    "config": {
      "model": "your-lmstudio-chat-model",
      "lmstudio_base_url": "http://localhost:1234/v1",
      "api_key": "lm-studio"
    }
  },
  "embedder": {
    "provider": "lmstudio",
    "config": {
      "model": "your-lmstudio-embedding-model",
      "lmstudio_base_url": "http://localhost:1234/v1",
      "api_key": "lm-studio",
      "embedding_dims": 1536
    }
  }
}
```

说明：

- `lmstudio` provider 在 mem0 OSS 中是一级支持项（LLM + Embedding）。
- LM Studio 需开启 OpenAI-compatible API（默认 `http://localhost:1234/v1`）。
- `vector_store.config.path` 与 `host+port` 互斥（三选一规则）。

## 7. 运行时落盘布局（Data Root）

当前合同已经收敛到单一 Data Root：

- Data Root 默认：`.openeternal/`
- canonical SQLite DB：`{DATA_DIR}/db/openeternal.db`
- probe / shadow DB：`{DATA_DIR}/db/openeternal_extract_*.db`
  - 只在仍服务 active audit window 时保留
  - 不作为长期生产真相源
- state：
  - local media cursor：`{DATA_DIR}/state/local_media_cursor.json`
  - WeChat incremental state：`{DATA_DIR}/state/wechat_ingest_state.json`
- exports / backups：`{DATA_DIR}/exports/backups/`
  - 只保留 active/done checkpoint 显式引用的快照，或最近一次高风险真实写前的回滚点
- vector local(path)：`{DATA_DIR}/vector/`
- legacy archive：`{DATA_DIR}/exports/legacy-archive/`
  - archive only，不再参与当前运行时真相源

当前 ENV 约定（CLI 显式参数优先）：

- `OPENETERNAL_DATA_DIR`：覆盖 Data Root
- `OPENETERNAL_DB_PATH`：覆盖 SQLite DB 路径
- `OPENETERNAL_QDRANT_PATH`：覆盖 vector local(path) 落盘目录
- `OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH`：覆盖 local media cursor 路径

状态治理补充：

- `local_media_cursor.json` 只服务 local media 增量 ingest；默认 operator state 不应残留 pytest temp roots
- `wechat_ingest_state.json` 只服务 WeChat changed-file sync；不能与 local media cursor 混用

对应架构说明见：`docs/architecture/overview.md`

### 3.3 `Memory.search`（OSS）

用于检索相关 memories（向量检索 + 可选 reranker）。
返回中 `results[]` 仍以 `memory` 字段为内容载体。

---

## 4. Mem0Adapter（OpenEternal Adapter Boundary）

### 4.1 目标

- 保留 OpenEternal 的 Evidence-first 与 Claim schema。
- 使用 mem0 的“抽取 + 更新策略 + 向量检索”能力，作为底层引擎。

### 4.2 输入/输出协议

#### `extract_claims(evidence) -> list[Claim]`

- **输入**：`Evidence`（最小字段见 2.2）
- **输出**：`Claim[]`（必须满足 1.3 不变量）
- **流程约束**：
  1. 调用 `mem0.add(...)` 时必须传 `user_id = evidence.metadata.user_id`
  2. 对 `mem0_result["results"]` 逐条转换为 Claim

#### 映射规则

```yaml
mem0_item -> Claim:
  content: mem0_item.memory
  created_at: mem0_item.created_at
  metadata_json: merge(mem0_item.metadata, {"mem0": {"id": mem0_item.id, "event": mem0_item.event, "score": mem0_item.score}})
  evidence_ids: [evidence.id]
  confidence: ConfidenceEvaluator(evidence, mem0_item)
  entity_key:
    - prefer topic-scoped user keys when the adapter can derive a stable anchor
    - current minimal shapes are `user.preference.<anchor>` / `user.identity.<anchor>` / `user.relation.<anchor>` / `user.boundary.<anchor>` / `user.opinion.<anchor>`
    - fallback remains coarse `*.generic` only when no stable anchor can be derived
  state:
    - event in ("ADD", "UPDATE", "NONE") -> active
    - event == "DELETE" -> superseded
```

---

## 5. 变更协议（必须遵守）

任何对以下内容的新增/改名/语义变更，都必须：

1. 先更新本文件（`docs/api-schema.md`）
2. 再更新对应的 plan（只允许引用，不允许再定义一套）
3. 最后才允许改代码与测试

---

## 6. 附录：mem0 Qdrant 配置（PoC 推荐）

PoC 默认采用“Qdrant 服务端模式”（Docker 起 HTTP 服务），以减少 Windows 本地路径差异。

```python
MEM0_LOCAL_CONFIG = {
  "vector_store": {
    "provider": "qdrant",
    "config": {
      "host": "localhost",
      "port": 6333,
      "collection_name": "openeternal_memories",
      "embedding_model_dims": 1536
    }
  },
  "llm": {
    "provider": "ollama",
    "config": {
      "model": "llama3.1:8b",
      "ollama_base_url": "http://localhost:11434"
    }
  },
  "embedder": {
    "provider": "ollama",
    "config": {
      "model": "nomic-embed-text",
      "ollama_base_url": "http://localhost:11434"
    }
  }
}
```

