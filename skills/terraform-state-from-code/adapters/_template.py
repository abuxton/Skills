"""TEMPLATE adapter. Copy to adapters/<provider>/<resource_type>.py and fill in.
The provider is the short name (aws, azurerm, google, ...) and must match the directory.

Start from <work>/skeleton-<type>.json, which gen_state.py writes when it finds no adapter. It lists
the config the plan knows, the attributes the live API must supply, and every attribute in the schema.

Rules
  * No network calls. The capture script (<resource_type>.capture.sh) fetches live data into <work>;
    read it here with ctx.file(prefix, name).
  * Return EVERY attribute and block in the schema. ctx.check() fails the run on any difference.
  * Store what the PROVIDER READS BACK, not what the API returned, when they differ. Typical cases:
    "" instead of null, false instead of null, sorted lists, derived/computed values, ID formats
    (azurerm IDs are case-sensitive ARM IDs, google IDs are projects/<p>/... paths).
  * Write-only/secret values the API will not return: use the plan's config value, or fail with
    ctx.die(...) saying what is needed. Never invent values.
  * Return (attributes, identity). identity is None when the type has no entry in
    resource_identity_schemas of schema.json; otherwise a dict with exactly those keys.
  * Anything unexpected: ctx.die("...") rather than guessing.
  * Optional module constant PRIVATE overrides the default "bnVsbA==" (base64 of null) when the
    provider stores something else in `private` (the plugin-framework providers may; compare).
"""


def build(rc, ctx):
    cfg = rc["change"]["after"]            # config the code sets, known at plan time (None where unknown)
    # live = ctx.file("<prefix>", cfg["name"])   # JSON written by the capture script
    # who = ctx.whoami()                         # account / subscription / project of the credentials
    attrs = {
        # "id": ...,
    }
    identity = None
    return attrs, identity
