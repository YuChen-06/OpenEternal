# OpenEternal

![OpenEternal](../../docs/assets/openeternal-lockup.svg)

[English](../../README.md) · **简体中文** · [日本語](README.ja.md) · [Português (Brasil)](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md)

OpenEternal 是一款本地优先的个人记忆整理工具。它能把笔记、文件和聊天导出记录整理成结构化结论（claim），保留每条结论对应的原始证据。之后，你可以通过命令行、网页应用或本地 MCP 服务检索这些内容，查看它们之间的关系。

OpenEternal 目前处于 Alpha 阶段，面向本机单用户使用。下方快速开始采用源码安装。

![OpenEternal 网页应用合成演示](../../docs/assets/openeternal-demo.png)

> **公开发布边界：** 本仓库只应包含源代码、文档和合成演示资源。不要提交个人笔记、聊天导出、数据库、API 密钥、服务商凭据或其他私人记录。提交 Issue 或 Pull Request 前，请先阅读[安全政策](../../SECURITY.md)和[贡献指南](../../CONTRIBUTING.zh-CN.md)。

- **导入并追溯来源。** 支持导入文本、文件和微信导出记录，并用配置好的语言模型提取可追溯到原始材料的结论。
- **找回内容，查看关联。** 搜索原始证据、回顾与某个人相关的结论，也可以通过图谱查看关联和冲突。
- **管理自己的数据库。** 可通过命令行检查数据库状态、备份和恢复。网页应用支持简体中文和英文。

## 快速开始

### 安装 Alpha 发行版

从不可变的 [GitHub v0.2.0 Alpha 预发行版](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0)下载 [wheel](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/openeternal-0.2.0-py3-none-any.whl) 和 [SHA256SUMS](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/SHA256SUMS)。在下载目录中激活新建的 Python 3.11 或以上版本虚拟环境，再计算 wheel 的哈希值。

```sh
python -m pip hash openeternal-0.2.0-py3-none-any.whl
```

确认 SHA-256 与 `SHA256SUMS` 中的 wheel 条目一致（`cbcccdc8687734e1ca8412f67e94abeb0da76658f40e84dca2dfedddbcde891a`）后，安装本地 wheel。

```sh
python -m pip install "./openeternal-0.2.0-py3-none-any.whl[web,mcp]"
openeternal --help
```

仅使用命令行时可省略 `[web,mcp]`。`web` 扩展支持通过 `openeternal serve` 启动随包附带的网页应用，`mcp` 扩展支持通过 `openeternal mcp serve` 启动本地 STDIO 服务。

### 从源码安装（开发）

请在新检出的仓库根目录下，使用专门为演示打开的 shell。需要 Python 3.11 或以上版本和 `uv`，构建网页应用还需要 npm 和 Node.js 24 LTS（24.x 系列中不低于 24.15.0）。

```sh
cd web
npm ci
npm run build
cd ..
uv sync --locked --extra web --extra mcp
```

先在独立目录中试用内置示例，再启动网页应用。以下命令不会导入你的个人数据：

```sh
DEMO_DIR="$(mktemp -d "$PWD/.openeternal-demo.XXXXXX")" || exit 1
trap 'rm -rf "$DEMO_DIR"' EXIT
mkdir "$DEMO_DIR/home" || exit 1
export HOME="$DEMO_DIR/home"
unset OPENETERNAL_QDRANT_PATH OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH OPENETERNAL_MCP_CONFIG_PATH
export OPENETERNAL_DATA_DIR="$DEMO_DIR"
export OPENETERNAL_DB_PATH="$DEMO_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

开发模式会跳过普通 API 路由的 Bearer 鉴权。请只在回环地址运行演示，并仅使用示例数据。上传和访问私有文件在开发和生产模式下均需要有效的 Bearer token。浏览器应用目前不支持输入 API 密钥，这些文件接口以及生产模式下的所有受保护接口都需要使用能够发送 Bearer token 的 API 客户端。

结论列表每行输出一个 JSON 对象（JSON Lines）。打开[网页应用](http://127.0.0.1:8000)或 [API 文档](http://127.0.0.1:8000/docs)。不需要示例数据时，执行 `uv run openeternal init` 即可。只有加上 `--demo` 才会写入示例数据，仍可显式使用 `--no-demo`。按 `Ctrl+C` 停止服务器，退出演示 shell 时会删除临时目录。

如要在 Codex、Claude Code 或 Claude Desktop 中使用示例数据，请按 [MCP 配置指南](../mcp_setup.md) 配置客户端通过本地标准输入输出（STDIO）启动 `openeternal mcp serve`。将服务端的 `OPENETERNAL_DATA_DIR` 和 `OPENETERNAL_DB_PATH` 设为同一组演示路径，并在使用期间保持演示 shell 打开。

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

通过本地 API 使用时，先设置非占位的 `OPENETERNAL_API_KEY`，再运行 `docker compose up --build`，在 [API 文档](http://127.0.0.1:8000/docs) 的 **Authorize** 中输入密钥。管理操作还需要另配 `OPENETERNAL_ADMIN_TOKEN`，并通过 `X-Admin-Token` 请求头发送。网页应用目前不会向受保护接口发送 Bearer token。

如只想用内置示例体验网页，请选用未使用的 Compose 项目名，并保持默认的回环地址绑定。以下用 `openeternal-demo` 作为项目名。

```sh
export OPENETERNAL_DOCKER_ENV=development
docker compose -p openeternal-demo build
docker compose -p openeternal-demo run --rm openeternal openeternal init --demo
docker compose -p openeternal-demo up
```

打开[演示页面](http://127.0.0.1:8000)。开发模式会跳过普通 API 路由的 Bearer 鉴权，上传和访问私有文件仍需要 Bearer token。演示仅供本机使用，请只使用示例数据。用 `docker compose -p openeternal-demo down` 停止演示，数据卷会保留。

## 许可证

[MIT](../../LICENSE)。

网页使用的第三方组件与资源见[第三方声明](../../web/public/THIRD_PARTY_NOTICES.txt)。
