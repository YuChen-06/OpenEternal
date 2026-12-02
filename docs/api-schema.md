# API 与 Schema 参考（契约原文）

<a id="api--schema-reference-single-source-of-truth"></a>

[English](api-schema.en.md)

本文定义 Claim、Evidence 和 Identity 的领域契约、运行时数据目录，以及聊天的逐条参数覆盖。计划、代码和测试以此对齐。HTTP 请求和响应以[接口说明](../web/server/README.md)及运行中服务的 OpenAPI 为准。文末的 mem0 仅为适配器与历史 PoC 参考，不属于主产品契约。

## 0. 术语

- **Evidence**：可回溯的原始材料，例如对话、文件和媒体元数据。
- **Claim**：结构化记忆结论，至少引用一条 Evidence。
- **mem0**：实验性 `Mem0Adapter` 可使用的外部记忆引擎，不改变 Evidence-first 原则。

<a id="1-claimopeneternal"></a>

## 1. Claim

### 1.1 目标语义

Claim 是可长期存储、检索、审查冲突并回滚的结构化记忆单元。

<a id="12-字段定义mvp--当前实现"></a>

### 1.2 字段定义

下表为逻辑字段参考，不等同于某个 REST 返回对象或数据库建表声明。

```yaml
Claim:
  id: string                 # 基于 UUIDv7 的 ID
  claim_type: string         # event|preference|boundary|opinion|identity|relation
  entity_key: string         # 冲突检测键；通用 claim 用 dot-notation，person claim 用 person:<slug>
  content: string            # 自然语言或序列化的结构化内容
  confidence: number         # 0.0 - 1.0
  evidence_ids: string[]     # 必须非空
  state: string              # active|superseded|flagged|incorrect|outdated
  created_at: string         # UTC ISO-8601
  superseded_by: string|null
  metadata_json: object|null # 扩展字段；非空时为 JSON object
  memory_level: string       # session|working|long_term
  last_accessed_at: string|null
  access_count: integer
  expires_at: string|null
  promoted_from: string|null
  last_dream_at: string|null
```

持久化细节及时间有效期字段（`valid_from`、`valid_to`）见[数据库模型](../src/openeternal/infrastructure/db/models.py)。[`Claim` 领域对象](../src/openeternal/core/memory/model.py)的 `last_accessed_at` 默认为空字符串，数据库允许存 null。

<a id="13-不变量硬约束"></a>

### 1.3 不变量

- `evidence_ids.length >= 1`。
- `0.0 <= confidence <= 1.0`。
- 同类事实应使用同一个 `entity_key` 命名空间，便于检测冲突。
- 通用 user-scoped 键使用点分式，如 `user.preference.food.pizza`；person-scoped 键使用 `person:<slug>`，如 `person:mother`。`person.<slug>` 属于历史形式，新抽取写入应规范为 `person:<slug>`。

<a id="2-evidenceopeneternal"></a>

## 2. Evidence 与 Identity

### 2.1 目标语义

Evidence 定位原始材料，保证 Claim 能追溯；它不承载推理结论。

<a id="22-当前字段与当前实现对齐"></a>

### 2.2 Evidence 字段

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

<a id="23-wechat--people-相关-metadata-约定当前实现"></a>

### 2.3 微信与人物元数据

`metadata_json` 可扩展；微信导入与身份流程依赖以下约定：

```yaml
Evidence.metadata_json:
  sender: object|null        # canonical nested sender metadata
  people: string[]|null      # 绑定到 evidence 的 person ids
```

- `sender.platform`：目前主要为 `wechat`。
- `sender.platform_user_id`：解析发送方与联系人的稳定身份键。
- `sender.account_name`：可选显示名；仅在安全时写入 `person_alias`。
- `sender.is_self`：发送方是否是当前用户。
- `people`：Evidence 关联的人物，由 `tag evidence` 或 `identity resolve-wechat-senders` 写入。

<a id="24-identity-真相源当前实现"></a>

### 2.4 身份数据的真相源

SQLite 中以下记录为准：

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

- `user.default_person_id` 是当前用户的身份锚点。
- `(platform, platform_user_id)` 是外部联系人的稳定身份键。
- `person_alias.alias` 设计上应保持不歧义；使用 `db doctor` 审计冲突。
- `identity resolve-wechat-senders` 优先写入 `person` 与 `platform_identity`，仅在安全时加入别名。

<a id="3-chat-settings-override"></a>

## 3. 聊天参数覆盖

`send_message` 和 `stream_message` 接受前端聊天设置面板提供的可选逐条 LLM 参数。

<a id="31-chatsettingsoverride-schema"></a>

### 3.1 `ChatSettingsOverride` 结构

```yaml
ChatSettingsOverride:
  model: string|null           # LLM model override
  system_prompt: string|null   # System prompt override
  temperature: float|null      # Sampling temperature (0.0 - 2.0)
  max_tokens: int|null         # Max tokens for response (256 - 128000)
```

<a id="32-sendmessagerequest-schema"></a>

### 3.2 `SendMessageRequest` 结构

```yaml
SendMessageRequest:
  content: string              # Message text (1 - 10000 chars), required
  files: string[]|null          # Optional attached file paths or identifiers
  settings: ChatSettingsOverride|null  # Optional per-message LLM overrides
```

<a id="33-endpoint-contract"></a>

### 3.3 端点契约

| 端点 | 方法 | 参数支持 |
|---|---|---|
| `/api/conversations/{conversation_id}/messages` | POST | `settings` |
| `/api/conversations/{conversation_id}/stream` | POST | `settings` |

两者通过同一个 `_build_settings_override()` 转换请求。若 `settings` 为 `null`，则采用该对话的默认 LLM 配置。

<a id="7-运行时落盘布局data-root"></a>

<a id="data-root"></a>

## 4. 运行时数据目录

默认数据根目录是 `~/.openeternal/`。未另行配置时，以下路径均相对于数据根目录。

| 路径 | 用途 |
|---|---|
| `db/openeternal.db` | 正式 SQLite 数据库。 |
| `db/openeternal_extract_*.db` | 审计期间使用的临时探测或影子库；不作为生产真相源。 |
| `state/local_media_cursor.json` | 本地媒体增量导入游标；操作环境的状态文件不应包含 pytest 临时路径。 |
| `state/wechat_ingest_state.json` | 只用于微信变更文件同步，不与本地媒体游标混用。 |
| `exports/backups/` | 备份。按当前保留约定，留存活动或已完成检查点引用的快照，或最近一次高风险真实写入前的回滚点。 |
| `vector/` | 本地向量存储路径。 |
| `exports/legacy-archive/` | 只供历史归档，不参与当前运行。 |

`OPENETERNAL_DATA_DIR` 覆盖数据根目录，`OPENETERNAL_DB_PATH` 覆盖 SQLite，`OPENETERNAL_QDRANT_PATH` 覆盖本地向量路径，`OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH` 覆盖媒体游标路径。SQLite 的显式 CLI 数据库参数优先于环境变量。参见[架构说明](architecture/overview.md)和[路径解析实现](../src/openeternal/infrastructure/paths.py)。

<a id="5-变更协议必须遵守"></a>

## 5. 契约变更流程

新增、重命名或变更契约字段的语义时：

1. 先改本原文 `docs/api-schema.md`，并同步[英文版](api-schema.en.md)。
2. 对应计划引用本契约，不再各自定义。
3. 同步代码与测试。

<a id="4-mem0oss接口要点用于适配避免误用"></a>

<a id="6-附录mem0-qdrant-配置poc-推荐"></a>

<a id="mem0-appendix"></a>

## 6. 附录：mem0 适配器与历史 PoC

这些示例供查阅历史方案，并非 OpenEternal 常规安装步骤；本次未重新验证当前 provider API。由外部 LLM 或 embedding 服务处理时，所提供的内容可能发往该服务。试验请用合成数据，不要提交 API 密钥。

<a id="31-session-scope-硬约束"></a>

<a id="32-memoryaddoss"></a>

<a id="33-memorysearchoss"></a>

### 6.1 上游 mem0 接口

历史 OSS 接口的 `Memory.add`、`Memory.search` 与 `Memory.get_all` 至少需要 `user_id`、`agent_id` 或 `run_id` 之一，否则可能报 `VALIDATION_001`。签名和返回值随版本变化。以下为先前记录的 `Memory.add` 示例，不作为安装版本的保证：

```python
memory.add(messages, user_id=..., agent_id=..., run_id=..., metadata=..., infer=True, memory_type=None, prompt=None)
```

历史 v1.1+ 返回示例：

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

`Memory.search` 通过向量检索（可选重排）查询记忆；在上述历史格式中，`results[].memory` 承载记忆文本。

<a id="4-mem0adapteropeneternal-adapter-boundary"></a>

<a id="41-目标"></a>

<a id="42-输入输出协议"></a>

<a id="extract_claimsevidence---listclaim"></a>

<a id="映射规则"></a>

### 6.2 OpenEternal 适配边界

[适配器](../src/openeternal/adapters/mem0_adapter.py)仍以 Evidence 为先，使用 mem0 抽取或更新候选记忆。`extract_claims(evidence, *, user_id=None, infer=True)` 接受领域 Evidence 对象并返回保留出处的 Claim。

- 会话作用域按显式 `user_id`、`evidence.metadata_json["user_id"]`、`"default"` 的顺序选取；适配器同时提供 `openeternal` agent ID 和每次调用的 run ID。
- 当前实现先传递 `enable_infer`，如出现 `TypeError`，为兼容旧版去掉该关键字再调用。
- 对每条非空 `results[].memory`，转换为 Claim 内容；有上游时间戳则采用它，`evidence_ids` 指向输入 Evidence。记录可用的上游元数据（ID、事件、分数和更新时间），并在本地评估置信度。
- 能找到稳定主题时，采用 `user.preference.<anchor>`、`user.identity.<anchor>`、`user.relation.<anchor>`、`user.boundary.<anchor>` 或 `user.opinion.<anchor>` 等键；没有稳定主题则回退到相应的 `*.generic`。
- 事件名规范化后，`DELETE` 对应 `superseded`，其他事件对应 `active`。
- 适配器单独的检索辅助方法不是证据入库，不应把它当作长期证据出处。

### 6.3 Qdrant 服务端与 Ollama

早期 Docker PoC 通过 HTTP 访问 Qdrant，以减小 Windows 本地路径差异。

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

<a id="61-无-docker-路径qdrant-local-modepath--lm-studio"></a>

### 6.4 本地 Qdrant 与 LM Studio

无需 Docker 的历史 PoC 采用 Qdrant 本地路径模式，并让 LM Studio 启用 OpenAI-compatible API（示例为 `http://localhost:1234/v1`）。本地 `path` 与远端 `host`/`port` 二选一，不可混用。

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

<a id="62-无-docker-路径qdrant-local-modepath--openrouter推荐-poc-启动"></a>

### 6.5 本地 Qdrant 与 OpenRouter

历史配置通过 OpenAI 兼容 provider 访问 OpenRouter；用前应核对实际 provider 与 embedding 模型。mem0 不会自动读取 `OPENETERNAL_OPENROUTER_API_KEY` 等项目专用变量名。占位符表示运行时传入密钥，不要硬编码。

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

<a id="63-无-docker-路径deepseekchat-llm-fastembed本地-embedding-qdrant-local-modepath"></a>

### 6.6 本地 Qdrant、DeepSeek 与 fastembed

历史 PoC 只用 DeepSeek 做聊天，用 fastembed 做向量化，因为当时核对的 mem0 实现没有 DeepSeek embedder。向量库与模型维数必须一致，例如下例的 384；换模型时两处一并核对。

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

早期 PoC 的抽取和更新可能调用付费 LLM，需要确认服务可用及计费。`402 Insufficient Balance` 是 provider 侧问题。PoC 的替代路径是保留本地 Qdrant 与 fastembed，只把 LLM provider 改成例如 LM Studio。正常安装 OpenEternal 并不需要这些组合。
