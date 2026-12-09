# Alpha 发布手册

[English](release.md) · [Alpha 发布说明](CHANGELOG.md#unreleased-v020-alpha)

## 候选版本与审批

1. 确认 `main` 是 `YuChen-06/OpenEternal` 的默认分支，并包含经审查的发布工作流。仓库所有者核查分支保护和发布标签规则。仅允许所有者创建发布标签，限制更新和删除，并在创建首个发布草稿前确认仓库已开启 **Enable release immutability**。 [标签规则集](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets) · [发布不可变设置](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes)
2. 审查 Alpha 发布说明，记录 `main` 上候选提交的完整 SHA。首次公开 Alpha 使用 `0.2.0`。以后变更版本时，同步更新 `pyproject.toml`、`src/openeternal/__init__.py`、`uv.lock`、`web/package.json` 和 `web/package-lock.json` 的两处根版本字段。确认对应 SHA 通过 **CI**，包括原生平台 wheel 检查、依赖扫描和密钥扫描。默认分支必须包含该工作流，才能手动触发。 [GitHub 工作流手动触发文档](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch)
3. 由所有者使用经审查的完整 SHA 手动触发分支演练。通过返回的链接或 Actions 页面进入对应运行，审批标签前先检查摘要、冒烟测试结果和上传的产物。

   ```bash
   repo=YuChen-06/OpenEternal
   version=0.2.0
   tag="v$version"
   approved_sha='REPLACE_WITH_FULL_REVIEWED_COMMIT_SHA'
   gh workflow run release.yml --repo "$repo" --ref main \
     -f version="$version" -f expected_ref=refs/heads/main -f expected_sha="$approved_sha"
   ```

4. 记录所有者对候选 SHA、分支演练和发布说明的批准。打标签前，由所有者确认远端没有同名标签，也没有使用该标签的草稿或已发布记录。运行 `git ls-remote --exit-code https://github.com/YuChen-06/OpenEternal.git "refs/tags/$tag"`，退出码为 `2` 表示标签不存在。使用所有者授权的 `gh api --paginate "repos/$repo/releases?per_page=100" --jq '.[].tag_name'` 检查全部发布记录，包括草稿。查询失败或已有记录时，由所有者查明原因并重新审批。所有者在获批 SHA 上创建一次标签，然后手动触发标签构建。

   ```bash
   gh workflow run release.yml --repo "$repo" --ref "$tag" \
     -f version="$version" -f expected_ref="refs/tags/$tag" -f expected_sha="$approved_sha"
   ```

工作流核对批准的完整引用与 SHA，确认触发事件和 checkout 与之匹配，再检查版本元数据及完整的 `vMAJOR.MINOR.PATCH` 标签。标签构建从规范仓库获取当前标签和 `main`，确认标签仍指向获批提交，而且能从取得的 `main` 顶端追溯到该提交。

工作流令牌仅具有 `contents: read` 权限，checkout 禁止持久化凭据，各 Action 均固定到完整的提交 SHA。审查[工作流](../.github/workflows/release.yml)变更时应核对这些设置。打包任务使用 `npm ci` 安装锁定的前端依赖，构建 wheel 和 sdist，再从 sdist 单独重建 wheel。现有产物检查覆盖随包许可证报告、第三方声明及打包文件。两个 wheel 都使用附带哈希的锁定运行依赖与合成数据，在独立环境中检查 CLI、仅监听回环地址的 Web 和 MCP STDIO。

## 核验与发布

1. 核对成功的标签演练摘要与获批的完整标签引用和提交 SHA。记录获取到的 `main` SHA、运行 ID、重试序号、产物 ID、压缩包 SHA-256 及 `SHA256SUMS` 的文件 SHA-256。每次触发有独立运行 ID，重试有独立序号。批准其中一次成功尝试，使用对应的 `openeternal-<version>-run-<run-id>-attempt-<attempt>` 产物。
2. 使用摘要中的 `artifact_id` 执行 `gh api "repos/$repo/actions/artifacts/$artifact_id"`，核对产物 ID、名称、运行 ID 及 `sha256:` 压缩包摘要。按批准的产物名称和运行 ID 下载到新目录，确认其中只有 wheel、sdist 和 `SHA256SUMS`。将 `manifest_sha256` 设为可信运行摘要中的值，再在下载目录中用 GNU `sha256sum` 执行以下命令。GitHub 自动生成的源码压缩包与已验证的 sdist 是不同文件。 [Actions 产物元数据](https://docs.github.com/en/rest/actions/artifacts#get-an-artifact)

   ```bash
   set -euo pipefail
   wheel="openeternal-${version}-py3-none-any.whl"
   sdist="openeternal-${version}.tar.gz"
   printf '%s  SHA256SUMS\n' "$manifest_sha256" | sha256sum --strict --check
   sha256sum -- "$wheel" "$sdist" | diff - SHA256SUMS
   ```

3. 所有者批准具体的标签运行及核验过的文件后，再次确认远端标签仍指向获批 SHA。附注标签以解析后带 `^{}` 的 `refs/tags/$tag^{}` 条目为准。再次使用所有者授权核对发布列表，为该现有标签创建唯一草稿，上传三个核验过的文件，填写获批说明，并标记为预发行版。发布前核对草稿标签和附件名称，将每个附件服务端的 `sha256:` 与已核验的本地文件相比较。再次确认该标签仍指向获批 SHA，且只有这一个发布记录。发现重复记录或核验失败时，先交由所有者审查。 [发布附件元数据](https://docs.github.com/en/rest/releases/assets#list-release-assets)
4. 所有者发布已审查的草稿，确认页面带有 **Immutable** 标记，并核对已发布标签及附件摘要。将发布页面、获批标签及提交、对应 Actions 尝试和文件摘要纳入发布记录。工作流负责构建并上传 Actions 产物，GitHub Release 由所有者另行发布三个获批文件。 [不可变发布](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)

## Alpha 限制与构建记录

OpenEternal Alpha 面向单个受信任的本地操作员。Web 服务应仅监听回环地址，设置 `OPENETERNAL_ENV=production`，并显式配置 `OPENETERNAL_API_KEY`。在所有环境中，调用 `POST /api/upload` 或 `GET /api/files/{filename}` 的 API 客户端都必须发送 `Authorization: Bearer <key>`。生产模式下，通过 `POST /api/ingest` 或 `POST /api/ingest/batch` 导入文件还需要在 `X-Admin-Token` 请求头中提供独立的 `OPENETERNAL_ADMIN_TOKEN`。

随包提供的浏览器界面没有内置的生产 API 密钥认证流程。上传和私有附件预览需要可发送 Bearer 请求头的客户端。`OPENETERNAL_ENV=development` 对通用 API 的认证豁免仅用于隔离的合成数据。升级前先备份个人数据。产物冒烟测试覆盖合成数据和一次只读 MCP 调用。服务商集成、现有个人数据库和多用户部署均超出此检查的范围。

MCP 主机仍负责批准摄取及其他写操作，包括带 `track_access=true` 的 recall。摄取会在允许的根目录内以 UTF-8 读取文件一次，安全门和存储随后使用同一份内容。来源保留为 `cli`，操作日志只保留元数据和失败代码，不保留内容。

前端许可证清单与仓库锁文件可作为依赖和许可证审查资料。GitHub 发布不可变 Release 时会生成发布证明。如果以后需要正式 SBOM 或独立的构建证明，应覆盖获批的产物并提供验证步骤。
