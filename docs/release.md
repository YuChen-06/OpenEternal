# Alpha release runbook

[简体中文](release.zh-CN.md) · [Changelog](CHANGELOG.en.md)

## Candidate and approval

1. Prepare the changelog and agree on a `MAJOR.MINOR.PATCH` version. Update `pyproject.toml`, `src/openeternal/__init__.py`, `uv.lock`, `web/package.json`, and both root version fields in `web/package-lock.json` together. Confirm the existing **CI** checks passed on the exact reviewed commit on `master`, including the native wheel checks and dependency and secrets scans.
2. In Actions, run **Release dry run** from the candidate branch with the version input. Review its summary, smoke results, and the three uploaded files. The workflow needs to be present on the default branch for manual dispatch.
3. Record the repository owner's approval of the candidate commit and notes before creating the matching `vMAJOR.MINOR.PATCH` tag on that commit. Set `version` to the approved version without the `v` prefix. From the repository, dispatch the same workflow explicitly on the tag with `gh workflow run release.yml --ref "v$version" -f version="$version"`. The tagged run compares the selected Git tag with the candidate version and checks all package and lock metadata again.

The workflow token has `contents: read`, checkout disables credential persistence, and every action is pinned to a full commit SHA. Check these controls when reviewing changes to [the workflow](../.github/workflows/release.yml). The package job builds the frontend with `npm ci`, builds a wheel and sdist, then builds a second wheel directly from the sdist. The existing artifact checks cover the bundled license report, third-party notices and packaged files. Both wheels run standalone CLI, loopback Web and MCP STDIO smoke checks with hash-locked runtime dependencies and synthetic state.

## Verify and publish

1. In the repository's Actions tab, open the successful **Release dry run** for the approved tag. Match the full tag ref, commit SHA, run ID, and attempt in the run summary against the approved tag and commit. Use only that run's `openeternal-<version>-run-<run-id>-attempt-<attempt>` artifact. A branch dry run is for review before tagging.
2. Download into a fresh directory, confirm it contains only the wheel, sdist, and `SHA256SUMS`, and verify the files with the commands below in a shell with GNU `sha256sum`. GitHub's automatically generated source archives are separate from the tested sdist.

   ```bash
   set -o pipefail
   wheel="openeternal-${version}-py3-none-any.whl"
   sdist="openeternal-${version}.tar.gz"
   sha256sum -- "$wheel" "$sdist" | diff - SHA256SUMS
   ```

3. After the owner approves that exact tagged run and its verified files, create a draft **GitHub Release** for the existing tag. Attach those three files, add the approved changelog notes, and mark the release as a prerelease. Review the tag, notes and attachments in the draft, then publish it. If verification fails, stop and resolve the cause before seeking approval again. The workflow only uploads Actions artifacts. Publication to PyPI and GHCR is outside this process.

## Alpha limits and evidence

OpenEternal Alpha is for one trusted local operator. Run the Web server on loopback with `OPENETERNAL_ENV=production` and an explicit `OPENETERNAL_API_KEY`. Use an API client that sends `Authorization: Bearer <key>` for `POST /api/upload` and `GET /api/files/{filename}` in every environment. File ingestion through `POST /api/ingest` or `POST /api/ingest/batch` also requires the separate `OPENETERNAL_ADMIN_TOKEN` in `X-Admin-Token` in production.

The bundled browser UI has no built-in production API key flow. Uploads and private attachment previews require a client that can send the Bearer header. Reserve the general API authentication bypass in `OPENETERNAL_ENV=development` for isolated synthetic data. Back up personal data before upgrades. The artifact smoke covers synthetic data and a read-only MCP call. Provider integrations, existing personal databases, and multi-user deployments fall outside that check.

The MCP host remains responsible for approving ingestion and other write operations, including recall with `track_access=true`. Ingestion reads a UTF-8 file once under the allowed roots, then uses that same content for the safety gate and storage. It preserves `cli` as the source, while operation logs retain metadata and failure codes without content.

Keep the tagged commit SHA, run ID and attempt, and `SHA256SUMS` with the release record. The checksum verifies the bytes against the downloaded manifest. The Actions run links the build to the tagged source. The frontend license inventory and the repository lockfiles provide dependency and license evidence. This Alpha process emits neither a formal SBOM nor a signed build attestation. If either becomes a release requirement, generate it for the exact approved artifacts and review its contents and verification procedure before adding it to the release.
