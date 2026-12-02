# 文档治理契约

简体中文 · [English canonical contract](../../../../../evals/contracts/doc-governance.md) · [评测索引](../../../../../evals/README.md)

> 本页仅供阅读；评测执行器使用英文原件。

评测须验证：

1. `README.md` 和 `docs/README.md` 均存在并互相链接，且说明默认数据库路径 `.openeternal/db/openeternal.db`。
2. 对外文档（`README.md`、`docs/USAGE.md`、`docs/mcp_setup.md` 和 `.env.example`）中的数据库路径一致。
3. 如果存在本地开发流程文档（`plans/` 及相关文件），`plans/README.md` 必须可由程序读取，并与实际的 `active/future/research/done` 文件一致。如果不存在（全新克隆），计划检查须明确报告已跳过。
