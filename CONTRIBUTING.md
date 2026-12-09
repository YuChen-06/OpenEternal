# Contributing to OpenEternal

[简体中文](CONTRIBUTING.zh-CN.md) · **English**

Thank you for considering contributing to OpenEternal.

## Getting Started

1. Clone a checkout you are authorized to access and follow the [source quick start](README.md#from-source-for-development) to build the frontend.
2. From the repository root, install the development extras and create a feature branch:

   ```bash
   uv sync --locked --all-extras
   git switch -c feature/your-feature
   ```

## Development Workflow

### Before You Code

- For significant changes, open an issue first to discuss the approach

### While You Code

- Keep changes focused: one feature or fix per PR
- Follow existing code style (ruff, line length 100)
- Add tests for new functionality
- Update documentation if behavior changes

### Before You Submit

Semgrep remains an optional standalone scan (see [scripts/run_semgrep.sh](scripts/run_semgrep.sh)); it is not bundled in the project dev environment. Its dependency constraint on `wcmatch` does not yet allow the release that fixes GHSA-53pm-wgxf-c6qf. The normal CI and Gitleaks checks still run independently.

Run all checks:

```bash
uv run --locked python scripts/run_governance_checks.py
```

To run the configured checks before each commit, install the hook with `uv run --locked pre-commit install`.
Keep runtime data in a disposable data directory when reproducing bugs. Use synthetic fixtures and review `git diff --cached` locally before submitting. Keep credentials, exports, databases, and backups out of commits, issues, and PRs.

Frontend changes:

```bash
cd web
npx tsc --noEmit
npm run lint
npm test
npm run build
```

## Pull Request Guidelines

- Keep PRs small and focused -- easier to review, faster to merge
- Write a clear PR description explaining the "what" and "why"
- Reference related issues (e.g., "Closes #42")
- Ensure CI passes before requesting review

## Commit Messages

Use [Conventional Commits](https://www.conventionalcommits.org/): `type(scope): subject`, e.g. `fix(cli): handle missing config file`.

Common types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`.

## Code Style

- Python: ruff (lint + format), line length 100
- TypeScript: standard ESLint config from the Vite template
- Commit messages: Conventional Commits, imperative mood, concise summary

## Reporting Bugs

Open a bug report with a synthetic reproduction or a redacted excerpt. Include:

- Steps to reproduce
- Expected vs actual behavior
- Python version, OS, and the installed OpenEternal package version (`uv pip show openeternal`) or the source commit (`git rev-parse --short HEAD`)

For suspected vulnerabilities or data exposure, follow the [Security Policy](SECURITY.md) to report privately.

## License

By contributing, you agree that your contributions will be licensed under the MIT License.
