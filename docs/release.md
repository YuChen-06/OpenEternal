# Alpha release runbook

[简体中文](release.zh-CN.md) · [Alpha release notes](CHANGELOG.en.md#unreleased-v020-alpha)

## Candidate and approval

1. Confirm that `main` is the default branch of `YuChen-06/OpenEternal` and contains the reviewed release workflow. The owner checks branch protections and release tag rules. Restrict release tag creation to the owner, restrict updates and deletions, and verify **Enable release immutability** in the repository settings before creating the first release draft. [Tag rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets) · [Release immutability settings](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes)
2. Review the Alpha notes and record the full candidate SHA on `main`. The first public Alpha uses `0.2.0`. For a future version change, update `pyproject.toml`, `src/openeternal/__init__.py`, `uv.lock`, `web/package.json`, and both root version fields in `web/package-lock.json` together. Confirm **CI** passed on the exact SHA, including native wheel checks, dependency scans and secrets scans. Manual dispatch requires the workflow on the default branch. [GitHub workflow dispatch](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch)
3. Have the owner dispatch the branch candidate dry run with the exact reviewed SHA. Use the returned run URL or open the corresponding run in Actions. Review the summary, smoke results and uploaded files before approving the tag.

   ```bash
   repo=YuChen-06/OpenEternal
   version=0.2.0
   tag="v$version"
   approved_sha='REPLACE_WITH_FULL_REVIEWED_COMMIT_SHA'
   gh workflow run release.yml --repo "$repo" --ref main \
     -f version="$version" -f expected_ref=refs/heads/main -f expected_sha="$approved_sha"
   ```

4. Record the owner's approval of the candidate SHA, branch run and notes. Before tagging, the owner checks that the exact remote tag is absent and that no draft or published release already uses it. Use `git ls-remote --exit-code https://github.com/YuChen-06/OpenEternal.git "refs/tags/$tag"` and confirm exit status `2` for an absent tag. Use the owner's authenticated `gh api --paginate "repos/$repo/releases?per_page=100" --jq '.[].tag_name'` to check all release records, including drafts. A failed lookup or an existing record requires investigation and renewed approval. The owner creates the tag once on the approved SHA and dispatches the tagged build.

   ```bash
   gh workflow run release.yml --repo "$repo" --ref "$tag" \
     -f version="$version" -f expected_ref="refs/tags/$tag" -f expected_sha="$approved_sha"
   ```

The workflow checks the specified full ref and SHA against the dispatch and checkout, then checks version metadata and the exact `vMAJOR.MINOR.PATCH` tag. A tagged run fetches the current tag and `main` from the canonical repository, verifies the tag still resolves to the approved commit, and requires that commit to be reachable from the fetched `main` tip.

The workflow token has `contents: read`, checkout disables credential persistence, and every action is pinned to a full commit SHA. Check these controls when reviewing changes to [the workflow](../.github/workflows/release.yml). The package job builds the frontend with `npm ci`, builds a wheel and sdist, then builds a second wheel directly from the sdist. The existing artifact checks cover the bundled license report, third-party notices and packaged files. Both wheels run standalone CLI, loopback Web and MCP STDIO smoke checks with hash-locked runtime dependencies and synthetic state.

## Verify and publish

1. Match the successful tagged run's summary to the approved full tag ref and commit SHA. Record the fetched `main` SHA, run ID, run attempt, artifact ID, archive SHA-256 and `SHA256SUMS` file SHA-256. Each invocation has its own run ID and reruns have distinct attempt numbers. Approve one exact successful attempt and use its `openeternal-<version>-run-<run-id>-attempt-<attempt>` artifact.
2. Match that artifact ID, name, run ID and `sha256:` archive digest against `gh api "repos/$repo/actions/artifacts/$artifact_id"`, where `artifact_id` comes from the summary. Download the approved artifact by name and run ID into a fresh directory. Confirm it contains exactly the wheel, sdist, and `SHA256SUMS`. Set `manifest_sha256` to the digest in the trusted run summary and run these commands in the download directory with GNU `sha256sum`. GitHub's automatically generated source archives are separate from the tested sdist. [Actions artifact metadata](https://docs.github.com/en/rest/actions/artifacts#get-an-artifact)

   ```bash
   set -euo pipefail
   wheel="openeternal-${version}-py3-none-any.whl"
   sdist="openeternal-${version}.tar.gz"
   printf '%s  SHA256SUMS\n' "$manifest_sha256" | sha256sum --strict --check
   sha256sum -- "$wheel" "$sdist" | diff - SHA256SUMS
   ```

3. After the owner approves that exact attempt and files, recheck that the remote tag still resolves to the approved SHA, using the peeled `refs/tags/$tag^{}` entry for an annotated tag. Check the owner's release list again for the exact tag. Create one draft for its existing tag, attach the three reviewed files, add the approved notes, and mark it as a prerelease. Before publishing, match the draft tag and attachment names and compare each asset's server-side `sha256:` digest with the verified local file. Recheck that the draft is the only release record for the tag and that the tag is still on the approved SHA. A duplicate or failed verification requires owner review before continuing. [Release asset metadata](https://docs.github.com/en/rest/releases/assets#list-release-assets)
4. The owner publishes the reviewed draft, verifies the **Immutable** label and checks the published tag and asset digests. Keep the release URL, approved tag and commit, exact Actions attempt and fingerprints with the release record. The workflow builds and uploads Actions artifacts. GitHub Release publication is a separate owner action for the three approved files. [Immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)

## Alpha limits and evidence

OpenEternal Alpha is for one trusted local operator. Run the Web server on loopback with `OPENETERNAL_ENV=production` and an explicit `OPENETERNAL_API_KEY`. Use an API client that sends `Authorization: Bearer <key>` for `POST /api/upload` and `GET /api/files/{filename}` in every environment. File ingestion through `POST /api/ingest` or `POST /api/ingest/batch` also requires the separate `OPENETERNAL_ADMIN_TOKEN` in `X-Admin-Token` in production.

The bundled browser UI has no built-in production API key flow. Uploads and private attachment previews require a client that can send the Bearer header. Reserve the general API authentication bypass in `OPENETERNAL_ENV=development` for isolated synthetic data. Back up personal data before upgrades. The artifact smoke covers synthetic data and a read-only MCP call. Provider integrations, existing personal databases, and multi-user deployments fall outside that check.

The MCP host remains responsible for approving ingestion and other write operations, including recall with `track_access=true`. Ingestion reads a UTF-8 file once under the allowed roots, then uses that same content for the safety gate and storage. It preserves `cli` as the source, while operation logs retain metadata and failure codes without content.

The frontend license inventory and repository lockfiles document dependencies and licenses. GitHub generates a release attestation when it publishes an immutable release. Any future formal SBOM or separate build attestation should cover the exact approved artifacts and include a verification procedure.
