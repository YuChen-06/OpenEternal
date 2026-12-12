# OpenEternal MCP 配置指南

[English](mcp_setup.en.md)

> Server 只提供本地 STDIO。内置 MCP client 的历史 transport 支持不等于 server 提供 SSE/HTTP。

## 从 v0.2.0 wheel 安装

使用已发布的 Alpha 版本时，请从 [v0.2.0 release](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0) 下载 wheel 和 `SHA256SUMS`，先核对记录的 SHA-256，再安装可选扩展：

```bash
python -m pip install './openeternal-0.2.0-py3-none-any.whl[web,mcp]'
openeternal mcp serve
```

这是已安装 wheel 的路径。只有从源码 checkout 做开发时，才使用下面的 `uv run` 命令。v0.2.0 是不可变的 Alpha tag，后续 main 分支的文档修订不会修改该 tag。

## 安装与启动

先按[源码快速开始](i18n/README.zh-CN.md#从源码安装开发)构建前端并安装 `mcp` 扩展。在仓库根目录确认本地 STDIO 可启动：

```bash
uv run --no-sync openeternal mcp serve
```

如果只想试跑，先按快速开始给示例库设置独立的数据目录，不要向现有库注入演示数据。Server 使用 STDIO，避免在同一进程向 stdout 打印额外日志。

以下 host 示例中的 `openeternal` 必须由 host 在 PATH 中找到。使用 `uv sync` 创建的环境时，可以将 `command` 换成此仓库虚拟环境中 `openeternal` 的绝对路径（macOS/Linux：`.venv/bin/openeternal`；Windows：`.venv\\Scripts\\openeternal.exe`；JSON 字符串中的反斜杠需转义）。不要假设桌面 host 会继承终端激活的虚拟环境。

默认数据库为用户主目录下的 `.openeternal/db/openeternal.db`。若要为工作区使用独立的数据目录，请在 MCP 客户端启动服务时设置 `OPENETERNAL_DATA_DIR`，指向用户主目录或服务当前工作目录下专用的新目录。默认 SQLite 文件位于该目录的 `db/openeternal.db`；`OPENETERNAL_DB_PATH` 只覆盖 SQLite 路径。若已设置 SQLite、Qdrant 或本地媒体游标路径的覆盖变量，也要检查它们没有指向其他实例的数据。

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

Windows：`%APPDATA%\\Claude\\claude_desktop_config.json`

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
- `eternal_recall_person(track_access=true)` 会产生业务写入，host 应默认拒绝，除非该次写入得到明确批准；STDIO server 不代替 host 执行审批。
- Restore/delete/purge 不通过 MCP 暴露。
- STDIO 无远程认证层；安全边界依赖本机账户、workspace trust、host approval 和数据库文件权限。

服务端当前不强制 `eternal_evidence_search(limit)` 的上限。Host/integration 必须在调用前自行 clamp `limit`；这是 host 侧安全边界，不是服务端保证。

完整工具索引见 [MCP 工具清单](mcp_tools.zh-CN.md)；风险、幂等性、测试与缺口见 [mcp/tool-contract-matrix.md](mcp/tool-contract-matrix.md)。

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

1. `openeternal mcp serve` 报依赖缺失：回到源码 checkout，按安装步骤运行 `uv sync --locked --extra web --extra mcp`。
2. Host 找不到 `openeternal`：在 host 配置中使用当前 venv 的绝对 executable 路径。
3. Tool 返回数据库错误：先运行 `openeternal db status`，确认数据目录和 DB path。
4. Tool 无权限读文件：确认路径位于允许 root；不要放宽到不受信任目录。

Source checkout 的 `fastmcp run src/openeternal/interfaces/mcp/server.py` 仅供开发调试，不是发布配置。
