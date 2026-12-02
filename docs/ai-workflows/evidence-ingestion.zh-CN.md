# 证据导入工作流

[English](evidence-ingestion.md) · 简体中文

将本地文本、媒体或微信导出添加到证据库时，使用本工作流。保留原始来源，导入后先验证证据，再用于声明抽取。

## 选择输入

| 输入 | 入口 |
|---|---|
| 原始文本 | `openeternal ingest --source text --text "My note content"` |
| 文本文件 | `openeternal ingest --source text --text-file /path/to/note.txt` |
| 本地媒体目录 | `openeternal ingest --source local_media --roots /path/to/media`，需要 ExifTool |
| 微信导出 | 按[微信每日同步 SOP](../i18n/sops/wechat-daily-sync.zh-CN.md)进行备份、预览、应用和健康检查。增量同步和回滚见[使用指南](../USAGE.md)第 5 节。 |

## API 和 MCP

- [Web API 参考](../../web/server/README.md)列出文件导入、文本导入、上传和关键词搜索。向 `POST /api/ingest` 发送带有 `file_path` 的 JSON 对象，指定服务器上的文件，不是发送 multipart 上传；文件必须位于服务器的数据目录内，调用方必须有管理员权限。
- 在经授权的 MCP 客户端中，`eternal_ingest_file(file_path="/path/to/note.txt")` 可在允许的目录内导入本地文件。使用 `eternal_evidence_search(query="keyword", limit=10)` 验证。审批和结果处理见 [MCP 工具参考](../mcp_tools.zh-CN.md)。

## 验证记录

```bash
openeternal evidence list --limit 10 --json
openeternal evidence search --query "keyword" --limit 10 --json
```

检查返回的 ID、来源和类型。`evidence list` 的 JSON 输出每行一个对象，不是数组。如果导入记录缺失或看似重复，先检查来源路径和编码再重试。预期的来源信息和微信元数据见[证据 schema](../api-schema.md)第 2 节。
