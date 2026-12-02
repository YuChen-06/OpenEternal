# OpenEternal 文档

[English](README.md) · **简体中文**

第一次使用？先看[中文快速开始](i18n/README.zh-CN.md#快速开始)。项目 README 另有 [English](../README.md)、[日本語](i18n/README.ja.md)、[Português (Brasil)](i18n/README.pt-BR.md)、[Français](i18n/README.fr.md)和[Русский](i18n/README.ru.md) 版本。

## 使用与运维

| 想做什么 | 对应文档 |
|---|---|
| 安装、配置、导入、检索和排查问题 | [使用指南](USAGE.md) |
| 安全维护数据，或追溯一条结论的来源 | [标准操作规程](i18n/sops/README.zh-CN.md) |
| 按步骤完成导入、抽取、召回或数据库维护 | [工作流指南](ai-workflows/README.zh-CN.md) |
| 查看每个版本改了什么 | [更新记录](CHANGELOG.md) |

## 接入与参考

| 想做什么 | 对应文档 |
|---|---|
| 接入 Codex、Claude Code 或 Claude Desktop | [MCP 配置](mcp_setup.md) |
| 查询 MCP 工具及其权限、风险边界 | [MCP 工具清单](mcp_tools.zh-CN.md) · [工具契约矩阵](mcp/tool-contract-matrix.md) |
| 查证据、结论、身份的数据格式和适配边界 | [数据模型与适配器 Schema](api-schema.md) |
| 查询 Web 端点和请求示例 | [Web API 参考](../web/server/README.md) |

## 开发与验证

- [贡献指南](../CONTRIBUTING.zh-CN.md)、[架构概览](architecture/overview.zh-CN.md)、[Agent 接入边界](architecture/agent-integration-boundary.md)、[基础设施模块](../src/openeternal/infrastructure/README.zh-CN.md)。
- [评测工具与契约](../evals/README.md)、[指标术语](eval-metrics.zh-CN.md)、[手工测试工具](../tests/manual/README.zh-CN.md)。

## 语言与维护规则

以上正文优先维护简体中文和英文。日语、巴西葡萄牙语、法语和俄语只维护项目 README 和快速开始，不复制整套技术文档。[翻译维护规则](i18n/LANGUAGE_POLICY.zh-CN.md)列出了原文与译文的对应方式；供程序读取的操作规程和评测契约仍以原目录中的定义为准。
