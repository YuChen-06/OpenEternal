# Agent Integration Boundary

[简体中文](agent-integration-boundary.md) · English

> This document defines the intended boundary between the CLI, Web API, MCP, Chat, and the business layer. It also records where the current implementation still differs.

## Shared architecture

```text
Domain models and policies
          |
Application services / ServiceContext
     |          |          |          |
    CLI      FastAPI    MCP STDIO   Internal Chat
  adapter    adapter     adapter    orchestration
```

Rules:

- The service/domain layer owns business validation, transactions, and data access. CLI, FastAPI, and MCP adapters handle input boundaries, permissions, protocols, and error mapping.
- MCP must not duplicate FastAPI routes, access the database or ORM directly, or return ORM objects.
- Internal Chat calls the same service layer directly; it does not call its own MCP server over a loopback connection.
- API keys stay within the backend provider boundary; the frontend does not receive them.

Current gaps:

- The primary business paths of the 11 MCP tools use `ServiceContext`, but the audit decorator writes to `operation_log` directly.
- Some FastAPI routes still use the session, store, or ORM directly and have not fully migrated to the service layer.
- The diagram is the architectural direction to maintain, not a claim that every current path already conforms.

## Available today

- The package provides a local STDIO MCP server.
- The clean-wheel smoke test covers initialization, `tools/list`, and one read-only tool call.
- The MCP ingest adapter reads a regular file under the allowed roots once as UTF-8. It passes the same Evidence object to the safety gate and, if allowed, to `ServiceContext.ingest_evidence` for storage. Write approval remains the responsibility of the MCP host. The STDIO server does not enforce host approval. See the [MCP tool contract matrix](../mcp/tool-contract-matrix.en.md).
- Public tools must have stable input, output, error, safety, and limit contracts.
- Codex and Claude Code configurations should use public commands from the installed package, not repository source paths.
- Live client smoke tests are opt-in. CI uses protocol contracts and mocks/fakes without an API key.

## Not available yet

- Codex and Claude Code plugins, skill distribution, and installers.
- Remote Streamable HTTP, OAuth, multi-user isolation, and public hosting.
- Additional Chat providers: `OpenAIResponsesProvider` and `AnthropicMessagesProvider`.
- Unified Chat streaming events: `message_start`, `text_delta`, `tool_call`, `tool_result`, `citation`, `usage`, `message_end`, and `error`.

## Known Chat limitations

Chat has not unified provider coupling, stream protocol, conversation state, tool loops, citation format, usage/cost reporting, or provider contract tests. Codex CLI and Claude Code CLI are not used as subprocesses for the regular Chat backend.
