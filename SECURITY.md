# Security Policy

## Scope

OpenEternal is alpha software for local, single-user use. The project is not a hosted multi-user service. Treat every imported note, chat export, database, log, backup, screenshot, and model-provider response as potentially sensitive.

## Supported versions

Only the latest revision on the default branch is supported for security fixes. Older commits and unreleased local patches may not receive fixes.

## Reporting a vulnerability

Please use GitHub's private **Report a vulnerability** form on the repository's Security tab when it is available. Do not open a public issue, pull request, or discussion for an unpatched vulnerability.

Include only the minimum safe detail needed to reproduce the problem:

- affected version or commit, operating system, and installation method;
- a short impact description;
- a synthetic or redacted reproduction, if possible; and
- any mitigation you have already tested.

Use synthetic inputs. Remove account names, personal paths, and provider responses from logs or screenshots before sharing excerpts. Do not attach databases, chat exports, recordings, credentials, API keys, or full logs. If the private form is unavailable, ask a maintainer for a private reporting route without disclosing exploit details publicly.

## Safe disclosure

Please allow time for triage and a fix before public disclosure. We will document the affected versions, mitigation, and any coordinated disclosure timeline in the changelog when appropriate.

## Data-handling reminder

Local-first does not mean every operation is offline. Features configured with a remote language-model provider may send relevant content to that provider. Review the provider, data directory, logs, backups, and MCP approvals before using real personal data.
