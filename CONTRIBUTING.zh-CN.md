# 参与 OpenEternal 开发

**简体中文** · [English](CONTRIBUTING.md)

感谢你参与 OpenEternal。

## 开始前

1. 克隆你有访问权限的仓库，按[源码快速开始](docs/i18n/README.zh-CN.md#从源码安装开发)构建前端。
2. 在仓库根目录安装开发依赖并创建分支：

   ```bash
   uv sync --locked --all-extras
   git switch -c feature/your-feature
   ```

## 开发流程

### 编码前

- 较大的改动先开 issue，讨论方案。

### 编码时

- 每个 PR 聚焦一项功能或修复。
- 遵循现有代码风格：ruff 检查，行宽 100。
- 新功能补充测试，行为改动同步更新文档。

### 提交前

Semgrep 仍可单独运行（见 [scripts/run_semgrep.sh](scripts/run_semgrep.sh)），不随项目开发环境安装。其 `wcmatch` 版本约束目前不允许安装修复 GHSA-53pm-wgxf-c6qf 的版本。常规 CI 和 Gitleaks 检查仍独立运行。

运行仓库治理检查：

```bash
uv run --locked python scripts/run_governance_checks.py
```

如需在每次提交前自动运行检查，执行 `uv run --locked pre-commit install` 安装钩子。
复现问题时请使用临时数据目录和合成测试数据，并在提交前在本地检查 `git diff --cached`。请勿将凭据、导出文件、数据库或备份放入提交、Issue 或 PR。

改动前端时另外运行：

```bash
cd web
npx tsc --noEmit
npm run lint
npm test
npm run build
```

## 提交 PR

- 控制改动范围，让 PR 便于审查和合并。
- 在描述中说明改了什么、为什么改。
- 关联已有问题，例如 `Closes #42`。
- 确认 CI 通过，再请求审查。

## 提交信息

遵循 [Conventional Commits](https://www.conventionalcommits.org/)：`type(scope): subject`，例如 `fix(cli): handle missing config file`。

常用类型：`feat`、`fix`、`docs`、`refactor`、`test`、`chore`。

## 代码风格

- Python：用 ruff 执行检查和格式化，行宽 100。
- TypeScript：遵循仓库的 Vite 和 ESLint 配置。
- 提交信息：使用 Conventional Commits，以动词开头，简明说明改动。

## 报告问题

提交问题报告时，请提供使用合成数据的复现步骤或脱敏片段。请注明：

- 复现步骤。
- 预期行为和实际行为。
- Python 版本、操作系统，以及已安装的 OpenEternal 版本（`uv pip show openeternal`）或所用源码提交（`git rev-parse --short HEAD`）。

如怀疑存在安全漏洞或数据泄露，请按[安全政策](SECURITY.md)私下报告。

## 许可证

参与贡献即同意按 MIT 许可证发布你的贡献。
