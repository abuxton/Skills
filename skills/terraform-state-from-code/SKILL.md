---
name: terraform-state-from-code
description: Write a terraform.tfstate directly from existing Terraform code plus live cloud API data (AWS, azurerm, google, any provider via adapters), then prove there is no drift. Use when cloud resources already exist and the code is written but there is no state, when asked to "generate/recreate/rebuild state from code" or "get to a clean plan without terraform import", when state was lost and must be rebuilt without touching the resources, or when a hand-written state shows drift in `plan -refresh-only`.
---

# terraform-state-from-code

Build `terraform.tfstate` for a root module by **writing the state file directly**, from two sources:
what the code declares (an empty-state plan as JSON) and what the cloud holds (read-only API calls).
Then prove the state is exact. Success means **no drift**, never "apply fixed it".

The core scripts know no provider and no resource type. All cloud knowledge lives in **adapters**
under `adapters/<provider>/`. AWS Route 53 is the worked example (the only tested adapter). `azurerm`
and `google` have untested `whoami.sh` hooks only; their resource adapters are written when needed.

This skill takes effect in the task after it is installed. Bob discovers skills under `.bob/skills`,
`.agents/skills` or `.claude/skills`; this one lives in `./skills/`, so symlink or copy it there if it
is not offered.

## Safety rules (non-negotiable)

- **Never run `terraform apply`, `terraform destroy`, `terraform import` or `terraform state push`.** Never delete cloud resources.
- **Do not copy another state file** or read one as a source. State is derived from code and the live API only.
- **Never overwrite an existing `terraform.tfstate`.** `gen_state.py` refuses. If one must be replaced, the user moves it to `./tmp` first.
- **Temporary work stays in `./tmp/<name>/`**, never `/tmp` or anywhere outside the repo. `capture.sh` and `verify.sh` enforce this; keep `gen_state.py --out` under `./tmp` too.
- **Never print secrets.** Credentials come from `./.env`, which the scripts source (`set -a; . ./.env; set +a`). Do not `cat` it.
- Only read-only cloud calls (`get`, `list`, `show`, `describe`, and the identity call). Adapter capture scripts must follow this.
- Do not delete files such as `imports.tf` in other modules; they can be documentation.
- Shell is zsh on this machine: run the scripts, don't paste bash-only syntax into the terminal.

## Workflow

Run from the repository root. `MODULE` is the root module, `WORK` is `tmp/state-from-code/<short-name>`.

```bash
S=skills/terraform-state-from-code
MODULE=terraform/projects/dev/ws-global
WORK=tmp/state-from-code/dev-ws-global

bash $S/capture.sh   $MODULE $WORK     # 1. schema, empty-state plan JSON, credentials identity, live data
python3 $S/gen_state.py $MODULE $WORK  # 2. write $MODULE/terraform.tfstate
bash $S/verify.sh    $MODULE $WORK     # 3. prove no drift
```

1. **Capture** (`capture.sh`): `terraform init -backend=false` with a fresh Terraform data directory,
   `providers schema -json`, a
   `plan -refresh=false -state=<empty>` plus `show -json` (to `plan.json`), then for each provider in the
   plan `adapters/<provider>/whoami.sh`, and for each resource type `adapters/<provider>/<type>.capture.sh`.
2. **Generate** (`gen_state.py`): for each resource in `plan.json`, call `adapters/<provider>/<type>.py`
   `build(rc, ctx)`. The core adds `schema_version`, `identity`, `dependencies`, `private`, serial 1 and a
   fresh lineage, and fails if any attribute set differs from the provider schema. If any type has no
   adapter it writes **nothing**, and writes `<WORK>/skeleton-<type>.json` for each missing type instead.
   Use `--out <path>` to write elsewhere (dry runs under `./tmp`).
3. **Verify** (`verify.sh`) must exit 0. If it fails, go to Troubleshooting. Do not "fix" it with apply.

Both scripts use the default workspace in a fresh `TF_DATA_DIR`; verification explicitly passes the generated
local state path. Backends requiring initialization are unsupported and fail rather than using remote state.
`TF_CLI_ARGS*` overrides are rejected. Work directories and plan JSON can contain sensitive values; protect them.

## Pass criteria

All of these, not just a clean `plan`:

- `terraform plan -detailed-exitcode` exits 0, **and** `terraform plan -refresh-only -detailed-exitcode` exits 0, each run twice.
- 0 delete or replace actions in the plan JSON.
- `serial` is 1 and `lineage` is unique among the repo's states (proof Terraform did not rewrite it and it was not copied).
- The credentials identity (account, subscription or project) is the one the data was captured from.

A first hand-written Route 53 state passed `plan` and still failed `plan -refresh-only`. Refresh-only is the real test.

## Troubleshooting a refresh-only exit 2

`verify.sh` prints only differing attribute names from `resource_drift`. Plan JSON contains plaintext
sensitive values. Inspect it only in a secure environment without copying values to logs:

```bash
terraform -chdir=$MODULE plan -refresh-only -out=<abs path under ./tmp>/r.tfplan
```

Compare `before` (your state) with `after` (what the provider read). Plain text output hides
null-versus-empty-string differences. Fix the adapter, delete the generated state (you created it in
this task), regenerate, re-verify.

Common causes, any provider: `""` where the provider reads null (or the reverse), `false` versus null,
unsorted lists or sets, derived values, ID casing and format, a missing `identity` block (Terraform 1.15+),
and values the API will not return (secrets).

**Before writing or fixing an adapter, read `references/<provider>.md` if it exists** (for example
`references/aws.md`): it holds the quirks already found for that provider, per resource type.

## Adding a resource type or provider (extension point)

When `gen_state.py` stops with `no adapter for: <type>`, it has written `<WORK>/skeleton-<type>.json`
(config from the plan, attributes the live API must supply, schema version, identity keys). Then:

1. **Scaffold:** `python3 $S/new_adapter.py <provider> <type> $WORK`. It writes
   `adapters/<provider>/<type>.py` listing every schema attribute, and `<type>.capture.sh`. Each attribute is
   one of: `cfg[...]` (set in the code), `todo(...)` (computed, fill from live data) or `cfg.get(...)` marked
   `CHECK` (null in the plan, but the provider may read back `""`, `false` or `[]`). It refuses to overwrite
   without `--force`.
2. **Fill in the capture script.** Read-only CLI calls only, resources found from `plan.json`, output to
   `$WORK/<prefix>-<name>.json` with a prefix unique to the type. It exits non-zero until you replace its TODO.
3. **Fill in `build()`** using `ctx.file(prefix, name)` for captured data and `ctx.whoami()` for the
   account/subscription/project. Until every `todo(...)` is replaced, `gen_state.py` stops and lists them.
   Use `ctx.die()` on anything unexpected.
4. **New provider?** Add `adapters/<provider>/whoami.sh` (prints one line: the identity). `<provider>` is the last
   path part of the provider source, e.g. `aws`, `azurerm`, `google`. Credentials for any provider come from `./.env`.
5. **Run the workflow and iterate with Troubleshooting** until `verify.sh` passes. Resolve each `CHECK` with
   what the provider actually reads back.
6. **Record what you learned** in `references/<provider>.md` (create it for a new provider): the symptom and
   the fix, per resource type. Only record things you observed.

Adapter rules: no network calls in `build()`; store what the **provider reads back**, not what the API
returned, when they differ; never invent values, and never read another state file.

### Expect more work with azurerm, google and others (untested)

No reference file exists for them yet, because none has been written from experience. Likely problems:

- **Secrets and write-only attributes** the API will not return: use the plan's config value or fail loudly.
- **IDs:** azurerm uses case-sensitive ARM IDs; google uses `projects/<p>/...` paths. A wrong ID makes the provider read nothing.
- **Provider config** (azurerm `subscription_id`/`features`, google `project`/`region`) can matter; prefer values from the plan or code over `whoami`.
- **Identity schemas** exist only for some providers and types; the core treats them as optional.
- **`private`** may differ for plugin-framework providers: set `PRIVATE` in the adapter if the refresh-only diff shows it.

## Supported today

`aws`: public `aws_route53_zone`, `aws_route53_record` (plain records only; alias and routing policies are refused).
Zone names must resolve uniquely, and record `zone_id` must be known in the empty-state plan; unknown
resource-derived IDs are refused because plan JSON does not expose enough expression syntax to resolve them safely.
AWS provider default tags, aliased providers, root outputs, and child-module resources are refused. Google
identity requires a constant provider project or a supported project environment variable, and resource-level
project overrides are refused. The generator never writes a partial state.

## Files

- `capture.sh`, `gen_state.py`, `verify.sh`: provider-agnostic core. Do not add resource knowledge here.
- `new_adapter.py`: scaffolds an adapter from a skeleton.
- `adapters/_template.py`, `adapters/_template.capture.sh`: reference shape for hand-writing.
- `adapters/<provider>/whoami.sh`: identity of the credentials. `aws` is tested; `azurerm`, `google` are untested.
- `adapters/<provider>/<type>.py` and `.capture.sh`: per resource type.
- `references/<provider>.md`: quirks found per provider. Only `aws.md` exists.

## Done when

`verify.sh` prints `RESULT: NO DRIFT` and exits 0. Report the state path, lineage, instance count, and
that nothing was applied, imported, copied or deleted.
