# Doc Governance Contract

The evaluator must verify:

1. `README.md` and `docs/README.md` exist, link to each other, and document the default database path `.openeternal/db/openeternal.db`.
2. Public docs (`README.md`, `docs/USAGE.md`, `docs/mcp_setup.md`, `.env.example`) agree on the database path.
3. When the local development-process docs (`plans/` and related files) are present, `plans/README.md` is machine-readable and matches the actual `active/future/research/done` files. When they are absent (clean clone), the plan checks report an explicit skip.
