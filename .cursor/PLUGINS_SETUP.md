# Cursor plugins for this repository

Marketplace: https://github.com/cursor/plugins

Install these plugins once in Cursor at **User** scope so they apply across all repositories:
- **Cursor Team Kit** (`cursor-team-kit`): CI diagnosis/repair, CI monitoring, smoke tests, compiler/type checks, and verification.
- **Thermos** (`thermos`): security/correctness and maintainability review.
- **Agent Compatibility** (`agent-compatibility`): repository startup, validation, and documentation reliability.

Install **CLI for Agents** (`cli-for-agent`) only when working on command-line tools. Avoid unrelated marketplace integrations unless the repo needs them and required accounts/credentials are configured.

In Cursor, open **Customize → Plugins / Marketplace**, search the exact plugin IDs, choose **Install**, and select **User** scope. Cursor Agent also supports `/add-plugin <plugin-id>`.

The always-on rule at `.cursor/rules/workflow-quality.mdc` and `AGENTS.md` describe how these tools should be used on code/workflow changes: inspect actual failing logs, fix root causes one at a time, run repo-defined checks, review the diff, and verify actual GitHub checks.

**Important:** These are coding-agent tools, not GitHub Actions jobs. They do not execute in the GitHub workflow runtime. GitHub Actions is the source of truth for CI status. No tool can guarantee zero future failures; report a fix as verified only when the actual checks pass.

Docs: https://cursor.com/docs/plugins
