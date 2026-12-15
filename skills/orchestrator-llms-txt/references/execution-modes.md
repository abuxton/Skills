# Execution Modes per Orchestrator

How to review, dry-run, execute and step through each kind of orchestrator. Use the
commands as written; the caveats say what a "dry run" really guarantees.

## Mode summary

| Mode | Runs commands? | Needs confirmation? | Output |
| ---- | -------------- | ------------------- | ------ |
| `review` | No — reads files only | No | Explanation of every entry point and step |
| `dry-run` | Only what the tool itself runs while planning (see caveats) | No, but report the caveats | Planned commands, per step, with commentary |
| `exec` | Yes | Yes, once, before the first command | Real output, per step, with commentary |
| `step` | Yes | Yes, before **every** step | Explanation → confirm → run → result, one step at a time |

`step` can be combined with `dry-run` (explain each planned step and pause) or with
`exec` (explain, confirm, run, explain the result).

## Make

| Purpose | Command |
| ------- | ------- |
| List targets | `make -qp 2>/dev/null \| awk -F: '/^[a-zA-Z0-9][^$#\/\t=]*:([^=]\|$)/ {print $1}' \| sort -u` |
| Show a target's recipe and prerequisites | `make -n -d <target> 2>/dev/null \| grep -E 'Considering\|Must remake'` (verbose) or read the Makefile |
| Dry run | `make -n <target>` (`--just-print`) |
| Dry run, ignore up-to-date checks | `make -n -B <target>` |
| Exec | `make <target>` |
| Step | `make -n <target>` to get the plan, then run each prerequisite target in dependency order with `make <prereq>` before `make <target>` |

**Dry-run caveats — say these out loud when they apply:**

- `$(shell ...)` in variable assignments and `!=` assignments are **evaluated** during `make -n`.
- Recipe lines prefixed with `+`, and lines that call `$(MAKE)`, **are executed** during `make -n`
  (recursive make then runs in `-n` mode itself, but anything else on that line runs for real).
- `include` files that are missing may be **rebuilt** by make before the dry run.
- If the user's shell aliases `make` (for example to force a `--makefile`), call the binary
  with `command make` so the repo's own Makefile is used.

## Task (taskfile.dev)

| Purpose | Command |
| ------- | ------- |
| List tasks | `task --list-all` (or `task --list-all --json`) |
| Explain a task | `task --summary <task>` |
| Dry run | `task --dry <task>` (prints commands without running them) |
| Dry run with vars | `task --dry <task> VAR=value` |
| Exec | `task <task>` |
| Step | `task --dry <task>` to get the plan, then run each `deps` task with `task <dep>` before `task <task>` |

**Dry-run caveats:**

- Dynamic variables (`sh:` values) are **evaluated** during `--dry`.
- `status:` and `preconditions:` checks may run; `sources`/`generates` fingerprints are read.
- `deps` run in parallel in a real run; in `step` mode run them one at a time and say so.
- `defer:` commands and `ignore_error: true` change failure behaviour — call them out.

## Bash / sh scripts

Bash has **no native dry run**. Never present `bash -x` as a dry run: it executes everything.

| Purpose | Command |
| ------- | ------- |
| Syntax check (no execution) | `bash -n <script>` |
| Lint (no execution) | `shellcheck <script>` if installed |
| Find the script's own dry-run switch | `grep -nE -- '--dry-run\|--dryrun\|DRY_RUN\|--check\|--plan\|--noop\|--what-if\|-n\)' <script>` |
| Find usage / help | `grep -nE -- '--help\|usage\(\)\|Usage:' <script>`, then `<script> --help` **only** if the help branch exits before any side effect |
| Dry run (if supported) | `<script> --dry-run` or `DRY_RUN=true <script>`, exactly as the script defines it |
| Exec | `<script> [args]` |
| Exec with trace | `bash -x <script> [args]` (runs for real; use to explain what happened afterwards) |

**Dry-run rules for bash:**

1. If the script has its own dry-run switch, read the code that implements it and confirm
   every side-effecting command is guarded before calling it a dry run. List any unguarded
   commands as caveats.
2. If it has no dry-run switch, `dry-run` mode for that script is a **static walkthrough**:
   `bash -n`, `shellcheck`, then the step-by-step explanation from the review. Label it
   "static walkthrough (script has no dry-run mode)".
3. Do not invent a dry run by editing the script, stubbing commands with `alias`/functions,
   or overriding `PATH`, unless the user asks for that.

**Stepping through bash:**

- Split the script into steps along its own structure: functions called from `main`,
  commented sections, or blocks between `log_*`/`echo` progress lines.
- If the script exposes steps as subcommands or functions selectable by argument, run them
  one at a time.
- Otherwise a running script cannot be paused between steps by the agent. Offer the user
  two honest choices:
  1. explain every step first, confirm once, run the whole script, then explain the output
     against the steps (use `bash -x` for the trace if they want it);
  2. run the script in a terminal they control with `bash -x`, or with a DEBUG trap that
     pauses before each command:

     ```bash
     bash -c 'set -T; trap "read -rp \"next: \$BASH_COMMAND  [enter] \" </dev/tty" DEBUG; source ./script.sh'
     ```

     Tell them to type it with the `!` prefix or in their own terminal, because it needs a TTY.

## Safety classification

Classify every entry point before running anything, and repeat the class in `llms.txt`:

| Class | Signals | Default handling |
| ----- | ------- | ---------------- |
| `read-only` | lint, test, fmt `--check`, `plan`, `list`, `status`, `--help` | May run in `exec` after the single confirmation |
| `local-write` | build, fmt, generate, install into the repo, `mkdir`, writes under the repo | Confirm once |
| `system-write` | `brew`/`apt`/`npm -g`/`pip install` outside a venv, `sudo`, edits under `$HOME` or `/etc`, `ln -s` into `$HOME` | Confirm per step, even in `exec` |
| `remote` | `git push`, `docker push`, `terraform apply`, `kubectl apply`, `helm`, `aws`/`gcloud`/`az`, `curl -X POST/PUT/DELETE`, publish, deploy, release | Confirm per step; show the exact target (env, account, cluster, registry) first |
| `device` | `mpremote`, `esptool`, `picotool`, `avrdude`, `dfu-util`, copying a `.uf2` to a mounted board, serial writes | Confirm the person has the hardware connected and wired; confirm per step when flashing firmware |
| `destructive` | `rm -rf`, `git clean`, `git reset --hard`, `terraform destroy`, `drop`, `truncate`, `docker system prune` | Confirm per step; never run in a batch |

A target inherits the highest class of anything it calls, including its prerequisites and
any script it invokes.
