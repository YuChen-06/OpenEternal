# MCP 服务端工具错误契约

简体中文 · [English canonical contract](../../../../../evals/contracts/mcp-server-tool-error.md) · [评测索引](../../../../../evals/README.md)

> 本页仅供阅读；评测执行器使用英文原件。

评测须验证：

1. 当前同进程 MCP 服务端的工具失败保持可由程序断言，而不是将未经处理的异常传给冒烟测试框架。
2. 对未知人物调用 `eternal_recall_person`，会返回结构化失败载荷。
3. 失败载荷保留当前仓库内定义的契约结构：
   - `success: false`
   - `error` 中稳定的「未找到人物」信号
4. 本契约不声明覆盖 stdio 或 HTTP 传输层级的 `isError`。
