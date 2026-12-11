# AWS notes for terraform-state-from-code

Written from experience: every item was found by comparing a hand-written state with
`terraform plan -refresh-only`. Tested with aws provider 6.x and Terraform 1.15 on Route 53 only.
Add a section per resource type as adapters are written; record the symptom, not just the fix.

## Provider-wide

- **Identity:** `adapters/aws/whoami.sh` prints the account id (`aws sts get-caller-identity`). The resource
  `identity` block (Terraform 1.15+) usually carries `account_id`; take it from `ctx.whoami()`. Its keys come from
  `resource_identity_schemas` in `schema.json`, and they differ per type (a VPC identity is `account_id`, `id`, `region`).
- **Region:** Route 53 and IAM are global, so the API calls use `us-east-1`. Regional types need the region from the
  plan (`cfg["region"]`) or the provider block, not from `whoami`.
- **Credentials:** from `./.env` (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`). Session tokens expire; a
  mid-run auth failure means refresh `.env` and re-run capture.
- **`tags_all`** equals `tags` when provider default tags are absent. Provider default tags are not supported.
- **`private`** is `"bnVsbA=="` (base64 `null`) for the resources seen so far.

## aws_route53_zone

- `name_servers` must be **sorted**; the provider reads them sorted.
- `primary_name_server` is the **SOA MNAME**: first token of the zone's SOA record, trailing dot stripped. It is not the first name server.
- `""` not null: `delegation_set_id`.
- `enable_accelerated_recovery` reads `false`; `vpc` is `[]` for a public zone; `timeouts` is null.
- `comment` came from the live zone config (`""` for the zones tested, where the code sets `comment = ""`). An absent comment was not tested.
- Identity: `{account_id, zone_id}`.
- Only public zones are supported. Capture uses `get-hosted-zone`, `list-tags-for-resource`, and
  `list-resource-record-sets`. `list-hosted-zones-by-name` must return exactly one exact-name match.

## aws_route53_record

- `records` must be **sorted**.
- `""` not null: `health_check_id`, `set_identifier`. `false` not null: `multivalue_answer_routing_policy`.
- `id` is `<zone_id>_<name>_<type>`; `fqdn` is the name without the trailing dot.
- Identity: `{account_id, name, set_identifier: null, type, zone_id}`. `set_identifier` is `null` here even though the attribute is `""`.
- Only plain records are supported. Alias and routing policies (weighted, latency, failover, geolocation, ...) make the adapter stop.
- Needs no capture of its own: it reads the captured zone whose ID matches the known configured `zone_id`.
  The zone must be in the same module; unknown IDs are rejected.

## How these were found

A first state passed `terraform plan` but failed `plan -refresh-only` with exit 2. Reading
`terraform show -json <refresh-plan> | jq '.resource_drift[]'` and comparing `change.before` with `change.after`
exposed each mismatch. Plain-text plan output hides null versus `""`, so use the JSON.
