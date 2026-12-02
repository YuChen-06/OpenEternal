# 微信日常同步

[English](../../sops/wechat-daily-sync.md) · [SOP 索引](README.zh-CN.md)

从现有微信导出中导入新增或变更的文件时，使用本流程：备份、增量预演、增量导入，再做数据库健康检查。这不是全量重放。如确需显式重放，请按[使用指南](../../USAGE.md#5-wechat-日常同步当前默认)处理；增量模式下，分批参数只作用于变更文件。

## 前置条件

- 微信导出目录存在且包含文件。
- 目标库的 `db status` 未显示严重问题。
- 有足够的空间存放备份。

## 操作步骤

按顺序执行。英文原件的元数据中标记为 `fail_action: abort` 的步骤失败时，停止并排查。若导出目录与示例不同，请替换示例路径。

### 第 1 步：备份

```bash
uv run openeternal db backup
```

记录 `.openeternal/exports/backups/` 中生成的带时间戳备份路径，以便回滚。

### 第 2 步：预演

```bash
uv run openeternal ingest --source wechat --wechat-db .openeternal/sources/chat/wechat --dry-run --wechat-incremental
```

核对 `wechat_files_selected` 是否符合预期，检查是否出现意料之外的解析错误。若计数为 `0` 且本就没有预期变更，无需同步；如果应该有变更，先检查源目录。

### 第 3 步：正式导入

```bash
uv run openeternal ingest --source wechat --wechat-db .openeternal/sources/chat/wechat --wechat-incremental
```

正式写入成功后才更新导入状态签名，预演不会更新签名。

### 第 4 步：健康检查

```bash
uv run openeternal db doctor --json --strict
```

对比同步前后的警告和错误。若 `parse_errors` 增加，检查源文件格式，并考虑用 `--wechat-start-index` 和 `--wechat-max-files` 将变更文件分成更小的批次处理。

## 回滚

先查清新增警告，再决定是否恢复。确需回滚时，核对目标库和第 1 步记录的同步前备份，将示例路径替换为实际备份，注意 `--force` 表示确认执行会覆盖数据的恢复操作。

```bash
uv run openeternal db restore --from "/path/to/pre-sync-backup.db" --force
```

恢复后，重新运行 `db status`、`db doctor --json --strict` 和受影响批次的预演。

## 参考

- [使用指南：微信日常同步](../../USAGE.md#5-wechat-日常同步当前默认)
- [微信身份评测约定](../../../evals/contracts/identity-wechat.md)
