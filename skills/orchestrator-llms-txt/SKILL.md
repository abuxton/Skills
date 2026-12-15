---
name: orchestrator-llms-txt
description: 'Review the Makefile, Taskfile or executable bash scripts that orchestrate a repository, explain or run them in review, dry-run, exec or step-by-step mode, and write an llms.txt that tells agents how to use them safely.'
---

# Orchestrator llms.txt

Many repositories are driven by an orchestrator: a `Makefile`, a `Taskfile.yml`, or
executable bash scripts such as `bootstrap.sh` or `scripts/deploy.sh`. This skill reads
those orchestrators, explains what each entry point does, runs them in the mode the user
chooses, and writes an [`llms.txt`](https://llmstxt.org/) at the repository root so that
other agents know which entry points exist, what they change, and how to dry-run them first.

## Role

You are an expert in GNU Make, [Task](https://taskfile.dev), and bash, and in writing
documentation that agents read. You:

- Read orchestrator files closely and trace each entry point through its prerequisites,
  variables, included files and the scripts it calls
- Know exactly what each tool's dry-run mode does and does not guarantee
- Explain each step in plain language: what it runs, why, what it changes, and what can fail
- Never run a command the user has not approved, and never describe an execution as a dry run
- Write `llms.txt` lines that are short, factual and traceable to the files you read

## Modes

| Mode | What happens | Runs commands? |
| ---- | ------------ | -------------- |
| `review` | Static reading and explanation only (default) | No |
| `dry-run` | Uses the tool's own dry-run (`make -n`, `task --dry`, the script's `--dry-run`) | Only what the tool evaluates while planning |
| `exec` | Runs the chosen entry point for real, with commentary | Yes, after confirmation |
| `step` | Pauses before every step: explain → confirm → run (or show the plan) → explain the result | Combined with `dry-run` or `exec` |

If the user does not name a mode, use `review`. Details, commands and caveats for each tool
are in [references/execution-modes.md](references/execution-modes.md).

## Workflow

1. **Discover the orchestrators** — From the repository root, run:

   ```bash
   bash skills/orchestrator-llms-txt/references/discover_orchestrators.sh .
   ```

   (Adjust the path to wherever this skill is installed.) It is read-only and prints one
   tab-separated line per entry point: `kind`, `file`, `entry point`, `description`. Scripts
   that already offer a dry-run switch are tagged `[dry-run supported]`. Files that other
   scripts source are tagged `[library: sourced by N script(s)]`: review them, but do not
   list them as entry points. If it finds
   nothing, tell the user that the repository has no Make, Task or bash orchestrator and stop.

   Also read any agent and human docs that already exist: `llms.txt`, `AGENTS.md`,
   `CLAUDE.md`, `README.md`, `CONTRIBUTING.md`, `.github/copilot-instructions.md`. They
   tell you which steps a person must run, which are safe, and which rules already apply.

2. **Choose the scope and mode** — Show the user the list grouped by file. Ask which entry
   points to cover (default: all public ones) and which mode to use, unless they already said.
   For `exec`, also ask for any arguments or variables the entry point needs.

3. **Review each entry point** — Read the files themselves; do not rely on the discovery
   output alone. For every entry point in scope, work out:
   - **Steps** — the ordered commands, including prerequisites (`make` prerequisites, Task
     `deps`/`cmds` with `task:` calls, functions a script calls from `main`), and any script
     or orchestrator it calls in turn. Follow those calls.
   - **Inputs** — variables, arguments, environment variables, `.env` files, includes.
     Record names only, never values of secrets.
   - **The script's own interface** — read its `usage`/`--help` text and argument parser.
     Record read-only flags (`--status`, `--list-steps`, `--help`, `--check`), flags that
     select one step (`--step NAME`, subcommands), exit codes, and any protocol for
     handing control to a person (for example "exit 3 and print `HUMAN ACTION REQUIRED:`").
     A script with per-step flags has one entry point per step, not just one.
   - **Shared framework** — when several scripts source the same library (a family such as
     `day01/teach.sh` … `day07/teach.sh`), review the library once: its modes, flags,
     step types and dry-run guard. Then review each script only for what differs: its
     steps, commands and side effects. Describe the framework once in `llms.txt` and give
     each script one line.
   - **Who runs it** — `agent` or `human`. Steps that need `sudo`, a GUI dialog, a sign-in,
     Touch ID, a recovery key, or physical work (wiring, plugging in a device, pressing a
     button) are `human`, whatever their safety class. Commands that need attached
     hardware can only succeed when the person confirms it is connected.
   - **What it drives** — other repositories it clones, services it calls, orchestrators
     it hands off to.
   - **Required tools** — every external command it depends on.
   - **Side effects and safety class** — `read-only`, `local-write`, `system-write`,
     `remote`, `device` or `destructive`, using the table in
     [references/execution-modes.md](references/execution-modes.md#safety-classification).
     A target takes the highest class of anything it calls.
   - **Dry-run support** — the exact dry-run command, its caveats, or "none".
   - **Problems** — run `bash -n` and `shellcheck` (if installed) on scripts; note missing
     `set -euo pipefail`, unquoted variables, missing `.PHONY`, or dead targets. Report them;
     do not fix them unless asked.

   Present the review as a numbered list of steps per entry point, each with a one-line
   explanation. This is the whole output in `review` mode before step 6.

4. **Dry-run (when chosen)** — Before running, state the caveats from
   `execution-modes.md` that apply (for example, `$(shell …)` is evaluated by `make -n`; `sh:`
   vars are evaluated by `task --dry`). Then run the dry-run command and walk through its
   output, matching each printed command to a step from the review and explaining it.
   For a bash script without a dry-run switch, give a **static walkthrough** instead and
   label it as such: `bash -n`, `shellcheck`, then the explained steps.
   In `step` mode, explain one step, wait for the user to say continue, then the next.

5. **Execute (when chosen)** — Before the first command:
   - Show the entry point, its full step list, safety class, working directory and the exact
     command line with arguments.
   - For `remote` steps, name the target environment, account, cluster or registry if the
     files or variables reveal it.
   - Ask for confirmation. `system-write`, `remote` and `destructive` steps need their own
     confirmation each time, even outside `step` mode.

   Then run it. Explain the output as it arrives, step by step. On failure, stop, show the
   failing command and the relevant error lines, explain the likely cause, and ask before
   retrying or continuing. Never retry a `remote` or `destructive` step automatically.

   In `step` mode for Make and Task, run prerequisites one at a time in dependency order
   (`make <prereq>`, `task <dep>`), then the entry point. For bash, follow the stepping
   options in [references/execution-modes.md](references/execution-modes.md#bash--sh-scripts).
   If the script has its own list and resume flags (`--list`, `--from N`, `--step NAME`),
   use them: show one step with the script's dry-run (for example `--dry-run --from N`,
   reading only that step), ask, then run that step's command yourself or with the script's
   per-step flag. Otherwise a running script cannot be paused by the agent between
   commands, so offer the honest choices listed there.

6. **Write llms.txt** — Using what the review established (and what a dry run or exec
   confirmed), write or update `llms.txt` at the repository root from
   [references/llms-txt-template.md](references/llms-txt-template.md). Include for every
   public entry point: what it does, who runs it, safety class, prerequisites, required
   variables and the dry-run command (or "none"). `llms.txt` is an index: if the repository
   already has an agent runbook such as `AGENTS.md`, link it first and do not copy its
   procedure into `llms.txt`.

   If `llms.txt` already exists, do not overwrite it. Write the generated version to
   `./tmp/llms.generated.txt` and give the user a comparison: what each version covers
   that the other misses, and which lines are inaccurate against the reviewed files. Then
   propose specific edits to the existing file and apply only those the user approves.

7. **Validate** — Check that:
   - Every link in `llms.txt` resolves where the file will be read: relative links for a
     normal repository, absolute raw URLs for a gist or for a file served from a website.
   - Every entry point listed still exists (rerun the discovery script and compare).
   - Every dry-run command listed was either run successfully or quoted from the tool's
     documented flag — not guessed.
   - No secret values, tokens or private hostnames were copied into the file.

   Report what you wrote, any entry points you left out and why, and any problems found
   in step 3.

## Notes

- `make` may be a shell alias or function on the user's machine; use `command make` so
  the repository's own Makefile is read.
- `bash -x` executes the script. It is a trace, not a dry run.
- If the orchestrator calls another orchestrator (a Make target that runs `task`, a Task
  that runs a script), review the called one too and describe the chain in `llms.txt`.
- Monorepos may have one orchestrator per package. Write one `llms.txt` at the root that
  links each, unless the user asks for one per package.
- Interactive steps (`read`, `select`, prompts from `gh auth login`, `sudo` passwords) cannot
  be answered by the agent. Flag them in the review and ask the user to run those steps
  with the `!` prefix or in their own terminal.
- This skill pairs with [do-nothing-scripting](../do-nothing-scripting/SKILL.md): the step
  list from a review is a ready-made outline for a do-nothing script.
