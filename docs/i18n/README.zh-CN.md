# OpenEternal

![OpenEternal](../../docs/assets/openeternal-lockup.svg)

[English](../../README.md) · **简体中文** · [日本語](README.ja.md) · [Português (Brasil)](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md)

OpenEternal 是一款本地优先的个人记忆整理工具。它能把笔记、文件和聊天导出记录整理成结构化结论（claim），保留每条结论对应的原始证据。之后，你可以通过命令行、网页应用或本地 MCP 服务检索这些内容，查看它们之间的关系。

OpenEternal 目前处于 Alpha 阶段，面向本机单用户使用。下方快速开始采用源码安装。

![OpenEternal 网页应用合成演示](../../docs/assets/openeternal-demo.png)

> **公开发布边界：**本仓库只应包含源代码、文档和合成演示资源。不要提交个人笔记、聊天导出、数据库、API 密钥、服务商凭据或其他私人记录。提交 Issue 或 Pull Request 前，请先阅读[安全政策](../../SECURITY.md)和[贡献指南](../../CONTRIBUTING.zh-CN.md)。

- **导入并追溯来源。** 支持导入文本、文件和微信导出记录，并用配置好的语言模型提取可追溯到原始材料的结论。
- **找回内容，查看关联。** 搜索原始证据、回顾与某个人相关的结论，也可以通过图谱查看关联和冲突。
- **管理自己的数据库。** 可通过命令行检查数据库状态、备份和恢复。网页应用支持简体中文和英文。

## 快速开始

在源码仓库根目录中操作。需要 Python 3.11 或以上版本和 `uv`；构建网页应用时还需要 npm 和 Node.js 24 LTS（24.x 系列中不低于 24.15.0）。

```sh
cd web
npm ci
npm run build
cd ..
uv sync --locked --extra web --extra mcp
```

先在独立目录中试用内置示例，再启动网页应用。以下命令不会导入你的个人数据：

```sh
export OPENETERNAL_DATA_DIR="$PWD/.openeternal/demo"
export OPENETERNAL_DB_PATH="$OPENETERNAL_DATA_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

最后一条命令只对这次演示关闭鉴权。请保持仅本机访问，且只用示例数据。浏览器客户端目前没有 API 密钥流程，启用鉴权时，上传和私有附件预览需要发送 Bearer token 的 API 客户端。

结论列表每行输出一个 JSON 对象（JSON Lines）。打开[网页应用](http://127.0.0.1:8000)或 [API 文档](http://127.0.0.1:8000/docs)。不需要示例数据时，执行 `uv run openeternal init` 即可。只有加上 `--demo` 才会写入示例数据；仍可显式使用 `--no-demo`。要切回平时的数据目录，请另开一个终端。

如果要接入支持 MCP 的客户端，启动命令为 `uv run openeternal mcp serve`。服务端使用本地标准输入输出（STDIO），客户端配置和审批边界见 [MCP 配置指南](../mcp_setup.md)。

## 数据与隐私

默认的 SQLite 数据库位于 `~/.openeternal/db/openeternal.db`。修改数据位置、配置抽取和召回，以及导入、备份、迁移等操作，见[使用指南](../USAGE.md)。本地存储不等于全程离线：如果某个功能使用远程语言模型，相关内容可能会发送给你配置的服务商。

## 文档

- [文档索引](../README.zh-CN.md)与[使用指南](../USAGE.md)
- [安全政策](../../SECURITY.md)与[第三方声明](../../web/public/THIRD_PARTY_NOTICES.txt)
- [架构说明](../architecture/overview.zh-CN.md)、[数据模型](../api-schema.md)与 [Web API](../../web/server/README.md)
- [MCP 配置](../mcp_setup.md)与[工具清单](../mcp_tools.zh-CN.md)
- [操作流程](../ai-workflows/README.zh-CN.md)、[更新记录](../CHANGELOG.md)与[贡献指南](../../CONTRIBUTING.zh-CN.md)

## Docker（可选）

[Docker Compose](../../docker-compose.yml) 默认只发布到 `127.0.0.1:8000`，数据写入 Docker 管理的卷，不会挂载宿主机的 `~/.openeternal`。可用 `OPENETERNAL_HTTP_PORT` 修改宿主端口，监听地址仍是本机。

通过本地 API 使用时，先设置非占位的 `OPENETERNAL_API_KEY`，再运行 `docker compose up --build`，在 [API 文档](http://127.0.0.1:8000/docs) 的 **Authorize** 中输入密钥。管理操作需要另配 `OPENETERNAL_ADMIN_TOKEN`。网页应用目前不会向受保护接口发送 Bearer token。

如只想用内置示例体验网页，先停掉占用该端口的旧实例，再用独立的 Compose 项目：

```sh
export OPENETERNAL_DOCKER_ENV=development
docker compose -p openeternal-demo build
docker compose -p openeternal-demo run --rm openeternal openeternal init --demo
docker compose -p openeternal-demo up
```

打开[演示页面](http://127.0.0.1:8000)。开发模式会关闭身份验证，请勿对外开放，也不要放入个人数据。用 `docker compose -p openeternal-demo down` 停止演示，数据卷会保留。

## 许可证

[MIT](../../LICENSE)。

网页使用的第三方组件与资源见[第三方声明](../../web/public/THIRD_PARTY_NOTICES.txt)。
