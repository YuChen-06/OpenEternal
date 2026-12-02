# API and Schema Reference

[简体中文（原文）](api-schema.md)

The [canonical reference](api-schema.md) defines the Claim, Evidence and Identity domain contracts, along with the runtime data layout and per-message chat settings. Plans, code and tests should stay aligned with these contracts. For HTTP request and response details, use the [Web API reference](../web/server/README.en.md) and the running server's OpenAPI schema. The final mem0 appendix is adapter and PoC material, not part of the core product contract.

## 0. Terms

- **Evidence** is the original material that a conclusion can be traced to, such as a conversation, file or media metadata.
- **Claim** is a structured memory conclusion that cites at least one Evidence record.
- **mem0** is an optional external memory engine used by the experimental `Mem0Adapter`. It does not replace the Evidence-first constraint.

## 1. Claim

### 1.1 Semantics

A Claim is a structured memory unit that can be stored, retrieved, reviewed for conflicts and rolled back.

### 1.2 Fields

The following is a logical field reference, not a REST response schema or a literal database declaration.

```yaml
Claim:
  id: string                 # UUIDv7-based ID
  claim_type: string         # event|preference|boundary|opinion|identity|relation
  entity_key: string         # Conflict key; dot notation for general claims, person:<slug> for person claims
  content: string            # Natural language or serialized structured content
  confidence: number         # 0.0 - 1.0
  evidence_ids: string[]     # Must not be empty
  state: string              # active|superseded|flagged|incorrect|outdated
  created_at: string         # UTC ISO-8601
  superseded_by: string|null
  metadata_json: object|null      # Extension fields (JSON object when present)
  memory_level: string       # session|working|long_term
  last_accessed_at: string|null
  access_count: integer
  expires_at: string|null
  promoted_from: string|null
  last_dream_at: string|null
```

Persistence details and temporal validity fields (`valid_from`, `valid_to`) are documented by the [database model](../src/openeternal/infrastructure/db/models.py). The [domain object](../src/openeternal/core/memory/model.py) uses an empty string as the default for `last_accessed_at`, while persistence permits null.

### 1.3 Invariants

- `evidence_ids.length >= 1`.
- `0.0 <= confidence <= 1.0`.
- Group comparable facts using the same `entity_key` namespace so conflict detection can find them.
- Use dotted keys for general user-scoped claims, for example `user.preference.food.pizza`. Use `person:<slug>` for person-scoped claims, for example `person:mother`. Treat `person.<slug>` as historical; normalize new extraction writes to `person:<slug>`.

## 2. Evidence and Identity

### 2.1 Evidence semantics

Evidence locates original material and makes Claims traceable. It does not contain inferred conclusions.

### 2.2 Evidence fields

```yaml
Evidence:
  id: string
  content: string
  source: string             # Globally unique source key
  captured_at: string        # UTC ISO-8601
  ingested_at: string|null   # UTC ISO-8601
  type: string               # text|chat_text|image|video|...
  metadata_json: object
  is_deleted: boolean
  deleted_at: string|null
```

### 2.3 WeChat and person metadata

`metadata_json` is extensible. The WeChat ingestion and identity workflows depend on the following conventions:

```yaml
Evidence.metadata_json:
  sender: object|null        # canonical nested sender metadata
  people: string[]|null      # IDs of people linked to this Evidence
```

- `sender.platform`: typically `wechat`.
- `sender.platform_user_id`: stable key for sender/contact resolution.
- `sender.account_name`: optional display name. Only add it to `person_alias` when safe.
- `sender.is_self`: marks the sender as the current user.
- `people`: people linked to this Evidence; updated by `tag evidence` or `identity resolve-wechat-senders`.

### 2.4 Identity source of truth

The following records are canonical in SQLite:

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

- `user.default_person_id` anchors the current user's identity.
- `(platform, platform_user_id)` is the stable identity key for an external contact.
- A `person_alias.alias` is intended to be unambiguous. `db doctor` audits collisions.
- `identity resolve-wechat-senders` writes `person` and `platform_identity` first and adds an alias only when safe.

## 3. Chat settings override

`send_message` and `stream_message` accept optional per-message LLM overrides from the frontend Chat Settings panel.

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
  files: string[]|null          # Optional attached file paths or identifiers
  settings: ChatSettingsOverride|null  # Optional per-message LLM overrides
```

### 3.3 Endpoint contract

| Endpoint | Method | Settings support |
|---|---|---|
| `/api/conversations/{conversation_id}/messages` | POST | `settings` |
| `/api/conversations/{conversation_id}/stream` | POST | `settings` |

Both endpoints share `_build_settings_override()`. When `settings` is `null`, the conversation's default LLM configuration is used.

<a id="data-root"></a>

## 4. Runtime data layout

The default data root is `~/.openeternal/`. Paths below are relative to that root unless configured otherwise.

| Path | Purpose |
|---|---|
| `db/openeternal.db` | Canonical SQLite database. |
| `db/openeternal_extract_*.db` | Temporary probe or shadow databases. Keep only for an active audit window, never as production truth. |
| `state/local_media_cursor.json` | Incremental local media cursor only. Keep pytest temporary paths out of operator state. |
| `state/wechat_ingest_state.json` | Incremental changed-file WeChat sync state only. Do not reuse the media cursor. |
| `exports/backups/` | Backups. Under the documented retention policy, keep snapshots referenced by active/completed checkpoints or the latest rollback point before a high-risk real write. |
| `vector/` | Local vector path. |
| `exports/legacy-archive/` | Historical archive only, not runtime truth. |

Configuration overrides: `OPENETERNAL_DATA_DIR` changes the root, `OPENETERNAL_DB_PATH` changes SQLite, `OPENETERNAL_QDRANT_PATH` changes the local vector path, and `OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH` changes the media cursor path. For SQLite, an explicit CLI database argument takes precedence over the environment. See [architecture](architecture/overview.md) and the [path resolver](../src/openeternal/infrastructure/paths.py).

## 5. Change protocol

When adding, renaming or changing the meaning of a contract field:

1. Update the canonical [`docs/api-schema.md`](api-schema.md) and sync this translation.
2. Update affected plans to reference the contract rather than redefining it.
3. Align code and tests with the contract.

<a id="mem0-appendix"></a>

## 6. Appendix: mem0 adapter and historical PoC

These examples are retained as historical reference. They are not part of the normal OpenEternal setup and have not been revalidated against current provider APIs. Hosted LLMs and embedding services can receive the supplied content. Use synthetic input when evaluating these examples, and never commit an API key.

### 6.1 Upstream mem0 interface

The recorded OSS interface requires at least one of `user_id`, `agent_id` or `run_id` for `Memory.add`, `Memory.search` and `Memory.get_all`; otherwise it can produce `VALIDATION_001`. Signatures and results vary by version. This was the earlier `Memory.add` example, not a statement about the installed version:

```python
memory.add(messages, user_id=..., agent_id=..., run_id=..., metadata=..., infer=True, memory_type=None, prompt=None)
```

An illustrative v1.1+ response has this form:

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

`Memory.search` looks up memories with vector search and optional reranking; `results[].memory` holds the text in the earlier response format.

### 6.2 OpenEternal adapter boundary

The [adapter](../src/openeternal/adapters/mem0_adapter.py) keeps the Evidence-first schema while using mem0 to extract or update candidate memories. `extract_claims(evidence, *, user_id=None, infer=True)` reads a domain Evidence object and returns Claims with provenance.

- Resolve session scope from explicit `user_id`, then `evidence.metadata_json["user_id"]`, then `"default"`. The adapter sends this user scope, an `openeternal` agent ID and a per-call run ID.
- In current source, the adapter first passes `enable_infer`, then retries without that keyword on `TypeError` for compatibility.
- For each non-empty `results[].memory`, set Claim content, use the item timestamp when present and link `evidence_ids` to the input Evidence. Record upstream metadata (including available ID, event, score and update time) and evaluate confidence locally.
- Derive a stable topic key such as `user.preference.<anchor>`, `user.identity.<anchor>`, `user.relation.<anchor>`, `user.boundary.<anchor>` or `user.opinion.<anchor>`. If no stable anchor can be derived, use the relevant `*.generic` key.
- Normalize the event. `DELETE` maps to `superseded`; other events map to `active`.
- The adapter's separate search helper is not evidence ingestion and must not be treated as durable provenance.

### 6.3 Qdrant server with Ollama

The earlier Docker-based PoC used Qdrant over HTTP to avoid differences in local Windows paths.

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

### 6.4 Local Qdrant with LM Studio

For a Docker-free PoC, run Qdrant in local path mode with LM Studio's OpenAI-compatible API (the example uses `http://localhost:1234/v1`). Local `path` and remote `host`/`port` are alternatives, not a combined configuration.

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

### 6.5 Local Qdrant with OpenRouter

The earlier setup used the OpenAI-compatible provider for OpenRouter. Verify the provider and embedding model before use. OpenEternal-prefixed variables such as `OPENETERNAL_OPENROUTER_API_KEY` are not automatically recognized by mem0; the placeholder illustrates passing an API key explicitly at runtime, not hard-coding one.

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

### 6.6 Local Qdrant with DeepSeek and fastembed

The earlier PoC used DeepSeek for chat and fastembed for embeddings because the inspected mem0 implementation did not offer a DeepSeek embedder. Set the vector store dimension to match the embedding model (384 for the example); update both if switching to a different model.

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

The historical flow could call a paid LLM during extraction or updates, so confirm service availability and billing. A `402 Insufficient Balance` is a provider issue. The PoC alternative was to keep local Qdrant and fastembed while changing only the LLM provider, for example to LM Studio. No provider mode is required for normal OpenEternal setup.
