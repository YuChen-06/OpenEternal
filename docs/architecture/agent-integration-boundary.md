# Agent Integration Boundary

简体中文 · [English](agent-integration-boundary.en.md)

> 本文定义 CLI / Web API / MCP / Chat 与业务层之间的目标边界，并如实列出当前尚未对齐的差距。

## 统一架构

```text
Domain models and policies
          |
Application services / ServiceContext
     |          |          |          |
    CLI      FastAPI    MCP STDIO   Internal Chat
  adapter    adapter     adapter    orchestration
```

规则：

- 业务校验、事务、数据访问归 service/domain；CLI、FastAPI、MCP 只做输入边界、权限、协议与错误映射。
- MCP 不复制 FastAPI route，不直接操作 DB/ORM，不返回 ORM 对象。
- Internal Chat 直接调用同一 service layer；不 loopback 调用自身 MCP。
- API keys 只在后端 provider 边界；前端不接触 key。

当前差距：

- MCP 11 tools 的业务主路径经过 `ServiceContext`，但 audit decorator 会直接写 `operation_log`。
- 部分 FastAPI routes 仍直接使用 session/store/ORM，尚未全部迁到 service layer。
- 因此该图是必须维护的稳定方向，不是对当前所有调用路径的完成声明。

## 当前提供

- 发布 package 提供本地 STDIO MCP server。
- clean wheel 下完成 initialize、tools/list、一个只读 tool call。
- MCP 导入适配器对允许根目录内的普通文件只读取一次，按 UTF-8 解码。安全门检查同一个 Evidence 对象，放行后由 `ServiceContext.ingest_evidence` 存储。写操作由 MCP 主机负责审批，STDIO 服务端不强制执行主机审批。详见 [MCP 工具契约矩阵](../mcp/tool-contract-matrix.md)。
- 公开 tool 必须有稳定输入、输出、错误、安全和 limit 合同。
- Codex/Claude Code 配置只能引用已安装 package 的公开命令，不引用仓库源码路径。
- live client smoke 为 opt-in；CI 使用协议合同与 mock/fake，无 API key。

## 尚未提供（未来方向）

- Codex plugin、Claude Code plugin、skills 分发与安装器。
- Remote Streamable HTTP、OAuth、多用户隔离、公开托管。
- 多模型 Chat provider：`OpenAIResponsesProvider`、`AnthropicMessagesProvider`。
- 统一 Chat streaming events：`message_start`、`text_delta`、`tool_call`、`tool_result`、`citation`、`usage`、`message_end`、`error`。

## Chat 已知限制

当前 Chat 尚未统一的部分：provider coupling、stream protocol、conversation state、tool loop、citation shape、usage/cost、provider contract tests。Codex CLI 与 Claude Code CLI 不作为普通 Chat backend 子进程。
