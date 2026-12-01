# Contributing to OpenEternal

Thank you for considering contributing to OpenEternal.

## Getting Started

1. Fork the repository and clone your fork:
   ```bash
   git clone https://github.com/<your-username>/OpenEternal.git
   cd OpenEternal
   ```
2. Build the frontend (the Python package ships the built SPA), then install with all extras:
   ```bash
   cd web && npm ci && npm run build && cd ..
   uv sync --all-extras
   ```
3. Create a feature branch:
   ```bash
   git checkout -b feature/your-feature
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

Run all checks:

```bash
uv run pytest -q
uv run python scripts/run_governance_checks.py
```

Frontend changes:

```bash
cd web && npx tsc --noEmit && npm run lint && npm run build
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

Open an issue with:

- Steps to reproduce
- Expected vs actual behavior
- Python version, OS, and OpenEternal version (`openeternal --version`)

## License

By contributing, you agree that your contributions will be licensed under the MIT License.
