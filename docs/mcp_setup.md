# OpenEternal MCP 配置指南

> Server 只提供本地 STDIO。内置 MCP client 的历史 transport 支持不等于 server 提供 SSE/HTTP。

## 安装与启动

```bash
python -m pip install "openeternal[mcp]"
openeternal init --demo
openeternal mcp serve
```

`openeternal mcp serve` 从已安装 package 启动 11-tool FastMCP server，不依赖仓库源码路径。Server 使用 STDIO；正常情况下不要在同一终端向 stdout 打印额外内容。

默认数据库路径：`.openeternal/db/openeternal.db`。如需隔离实例，给 host 配置显式 `OPENETERNAL_DB_PATH`，并使用只属于该 workspace 的路径。

## Codex

在 Codex 配置文件（项目级 `.codex/config.toml` 或用户级 `~/.codex/config.toml`）中加入：

```toml
[mcp_servers.openeternal]
command = "openeternal"
args = ["mcp", "serve"]
```

验证：

```bash
codex mcp list
```

进入 Codex 后用 `/mcp` 查看 tools；先调用 `eternal_claim_list` 等 read tool。Write tools 应保持每次批准。

## Claude Code

项目级 `.mcp.json`：

```json
{
  "mcpServers": {
    "openeternal": {
      "command": "openeternal",
      "args": ["mcp", "serve"]
    }
  }
}
```

验证：

```bash
claude mcp list
```

进入 Claude Code 后用 `/mcp` 查看连接与 tools。首次在 workspace 使用时，先确认 workspace trust 和 executable 路径。

## Claude Desktop

macOS：`~/Library/Application Support/Claude/claude_desktop_config.json`

Windows：`%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "openeternal": {
      "command": "openeternal",
      "args": ["mcp", "serve"]
    }
  }
}
```

完全退出并重新打开 Claude Desktop 后生效。

## Tool approval policy

- 默认允许 read path：`eternal_claim_list`、`eternal_evidence_search`、四个 graph read tools、`eternal_recall_person` 且 `track_access=false`。
- 每次批准：`eternal_ingest_file`、`eternal_tag_person`、`eternal_claim_add`、`eternal_graph_add_relation`。
- `eternal_recall_person(track_access=true)` 会产生业务写入，应按 write tool 批准。
- Restore/delete/purge 不通过 MCP 暴露。
- STDIO 无远程认证层；安全边界依赖本机账户、workspace trust、host approval 和数据库文件权限。

完整工具索引见 [mcp_tools.md](mcp_tools.md)；风险、幂等性、测试与缺口见 [mcp/tool-contract-matrix.md](mcp/tool-contract-matrix.md)。

## 内置 MCP client CLI

这些命令连接 `config.toml` 中已配置的外部 MCP servers；不是调用本项目 server 的快捷别名：

```bash
openeternal mcp list-tools --server <name>
openeternal mcp list-resources --server <name>
openeternal mcp list-prompts --server <name>
openeternal mcp call-tool --server <name> --tool <tool_name> --args '{"key":"value"}'
openeternal mcp batch --server <name> --tools '[{"tool":"<tool_name>","args":{}}]'
```

## 故障排查

1. `openeternal mcp serve` 报依赖缺失：重新安装 `openeternal[mcp]`。
2. Host 找不到 `openeternal`：在 host 配置中使用当前 venv 的绝对 executable 路径。
3. Tool 返回数据库错误：先运行 `openeternal db status`，确认数据目录和 DB path。
4. Tool 无权限读文件：确认路径位于允许 root；不要放宽到不受信任目录。

Source checkout 的 `fastmcp run src/openeternal/interfaces/mcp/server.py` 仅供开发调试，不是发布配置。
