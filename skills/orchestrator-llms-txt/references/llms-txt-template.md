# llms.txt Template for Orchestrated Repositories

The output follows the [llms.txt convention](https://llmstxt.org/):

1. An H1 with the project name (required).
2. A blockquote with a one- or two-sentence summary.
3. Optional free-text paragraphs or lists (no headings).
4. H2 sections containing link lists: `- [name](url): notes`.
5. An `## Optional` section for links an agent can skip when context is short.

Keep every line factual: it must be traceable to the files that were reviewed.

### Link style

| Where the repository lives | Link form |
| -------------------------- | --------- |
| Normal git repository (GitHub, GitLab, …) | Relative paths: `[Makefile](Makefile)` |
| GitHub Gist (no folders, relative links do not resolve) | Absolute raw URLs: `https://gist.githubusercontent.com/<user>/<id>/raw/<file>` |
| `llms.txt` served from a docs site | Absolute URLs to the served pages |

For a gist, also give the clone command in the summary so an agent can get every file.

## Template

````markdown
# <project-name>

> <What the repository is, in one sentence.> Work is orchestrated with <Make | Task | bash scripts>; agents should use the entry points below rather than running tools directly.

<If a person must act at some steps, say how the orchestrator signals it: exit code, message prefix.>

Rules for agents working in this repository:

- Follow [AGENTS.md](AGENTS.md) for the step-by-step procedure. <Only if it exists.>
- Run `<dry-run command for the main entry point>` before any real run.
- Entry points marked `remote` or `destructive` need explicit human approval for each run.
- Required tools: <tool list with minimum versions where the files state them>.
- Required environment: <VAR_NAME (purpose)>, ... — never print their values.
- Run commands from <repo root | stated directory>.

## Orchestrators

- [Makefile](Makefile): <n> targets; default target `<name>`. Dry run with `make -n <target>`.
- [Taskfile.yml](Taskfile.yml): <n> tasks. Dry run with `task --dry <task>`.
- [scripts/deploy.sh](scripts/deploy.sh): <purpose>. Dry run with `scripts/deploy.sh --dry-run` | no dry-run mode (static review only).

## Entry points

- [make build](Makefile): <what it does>. Run by: agent. Class: local-write. Depends on: <prereqs>. Dry run: `make -n build`.
- [task release](Taskfile.yml): <what it does>. Run by: agent, after approval. Class: remote. Depends on: `lint`, `test`. Dry run: `task --dry release`. Needs: `GITHUB_TOKEN`.
- [scripts/bootstrap.sh --step strap](scripts/bootstrap.sh): <what it does>. Run by: human (sudo). Class: system-write. Dry run: `scripts/bootstrap.sh --dry-run --step strap`.
- [scripts/bootstrap.sh --status](scripts/bootstrap.sh): <what it reports>. Run by: agent. Class: read-only.

## Workflows

- Setup: `<command>` → `<command>`
- Test: `<command>`
- Release: `<command>` (remote — confirm first)
- Exit codes: <0 success, 1 failure, … as the script defines them>

## Repositories and services it drives

- [<owner/repo>](https://github.com/<owner/repo>): <what the orchestrator does with it>

## Optional

- [README.md](README.md): Human-oriented overview.
- [CONTRIBUTING.md](CONTRIBUTING.md): Contribution rules.
````

## Writing rules

- One line per entry point; put the most-used entry points first.
- Always give the dry-run command, or state plainly that none exists.
- State the safety class from `execution-modes.md` for every entry point.
- Name environment variables, never their values. Do not copy secrets, tokens, hostnames
  of private systems or account IDs out of the orchestrator files.
- A script with per-step flags (`--step NAME`, subcommands) gets one line per step.
- Omit internal helper targets (names starting with `_`, or tasks with `internal: true`)
  unless a public entry point cannot be understood without them.
- If an agent runbook (`AGENTS.md` or similar) exists, link it from the summary and the
  rules, and keep `llms.txt` short: it is an index, not a second copy of the runbook.
- If `llms.txt` already exists, generate to `./tmp/llms.generated.txt`, compare, and edit
  the existing file only with the user's approval.
