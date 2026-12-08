# Alpha 发布手册

[English](release.md) · [变更记录](CHANGELOG.md)

## 候选版本与审批

1. 准备变更记录并确认 `MAJOR.MINOR.PATCH` 版本号。同时更新 `pyproject.toml`、`src/openeternal/__init__.py`、`uv.lock`、`web/package.json` 和 `web/package-lock.json` 的两处根版本字段。确认 `master` 上经审查的对应提交通过现有 **CI** 检查，包括原生平台 wheel 检查、依赖扫描和密钥扫描。
2. 在 Actions 中选择候选分支，输入版本号并运行 **Release dry run**。核查运行摘要、冒烟测试结果和上传的三个文件。默认分支必须已包含该工作流，才能手动触发。
3. 记录仓库所有者对候选提交和发布说明的批准，再为该提交创建对应的 `vMAJOR.MINOR.PATCH` 标签。将 `version` 设为获批的不带 `v` 前缀的版本号。在仓库中运行 `gh workflow run release.yml --ref "v$version" -f version="$version"`，明确选择该标签再次触发工作流。这次运行会核对实际 Git 标签、候选版本以及所有包和锁文件中的版本信息。

工作流令牌仅具有 `contents: read` 权限，checkout 禁止持久化凭据，各 Action 均固定到完整的提交 SHA。审查[工作流](../.github/workflows/release.yml)变更时应核对这些设置。打包任务使用 `npm ci` 安装锁定的前端依赖，构建 wheel 和 sdist，再从 sdist 单独重建 wheel。现有产物检查覆盖随包许可证报告、第三方声明及打包文件。两个 wheel 都使用附带哈希的锁定运行依赖与合成数据，在独立环境中检查 CLI、仅监听回环地址的 Web 和 MCP STDIO。

## 核验与发布

1. 在仓库的 Actions 页面打开对应批准标签的成功 **Release dry run**。核对摘要中的完整标签引用、提交 SHA、运行 ID 和重试次数。只选取该次运行的 `openeternal-<version>-run-<run-id>-attempt-<attempt>` 产物。分支运行用于打标签前的审查。
2. 下载到新目录，确保目录中只有 wheel、sdist 和 `SHA256SUMS`，再在提供 GNU `sha256sum` 的 shell 中运行以下命令。GitHub 自动生成的源码压缩包与已验证的 sdist 是不同文件。

   ```bash
   set -o pipefail
   wheel="openeternal-${version}-py3-none-any.whl"
   sdist="openeternal-${version}.tar.gz"
   sha256sum -- "$wheel" "$sdist" | diff - SHA256SUMS
   ```

3. 仓库所有者批准该次标签运行及其核验通过的文件后，为现有标签创建 **GitHub Release** 草稿，上传这三个文件，填写已批准的发布说明，并标记为预发行版。核查草稿的标签、说明和附件后再发布。核验失败时先排除原因，再重新申请审批。工作流仅上传 Actions 产物。此流程不涉及 PyPI 或 GHCR 发布。

## Alpha 限制与构建记录

OpenEternal Alpha 面向单个受信任的本地操作员。Web 服务应仅监听回环地址，设置 `OPENETERNAL_ENV=production`，并显式配置 `OPENETERNAL_API_KEY`。在所有环境中，调用 `POST /api/upload` 或 `GET /api/files/{filename}` 的 API 客户端都必须发送 `Authorization: Bearer <key>`。生产模式下，通过 `POST /api/ingest` 或 `POST /api/ingest/batch` 导入文件还需要在 `X-Admin-Token` 请求头中提供独立的 `OPENETERNAL_ADMIN_TOKEN`。

随包提供的浏览器界面没有内置的生产 API 密钥认证流程。上传和私有附件预览需要可发送 Bearer 请求头的客户端。`OPENETERNAL_ENV=development` 对通用 API 的认证豁免仅用于隔离的合成数据。升级前先备份个人数据。产物冒烟测试覆盖合成数据和一次只读 MCP 调用。服务商集成、现有个人数据库和多用户部署均超出此检查的范围。

MCP 主机仍负责批准摄取及其他写操作，包括带 `track_access=true` 的 recall。摄取会在允许的根目录内以 UTF-8 读取文件一次，安全门和存储随后使用同一份内容。来源保留为 `cli`，操作日志只保留元数据和失败代码，不保留内容。

在发布记录中保留标签所指向的提交 SHA、运行 ID、重试次数和 `SHA256SUMS`。校验和用于核对下载文件的字节，Actions 运行记录用于追溯构建来源。前端许可证清单与仓库锁文件可作为依赖与许可证审查资料。Alpha 流程暂不生成正式 SBOM 或签名构建证明。如果后续发布要求提供这类文件，应针对获批的产物生成，并在发布前审查内容与验证步骤。
