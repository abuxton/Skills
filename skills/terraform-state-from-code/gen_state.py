#!/usr/bin/env python3
"""Write a terraform.tfstate directly from Terraform code plus live provider API data.

    python3 skills/terraform-state-from-code/gen_state.py <module-dir> <work-dir> [--out PATH]

Provider-agnostic core. It knows nothing about any resource type. Run capture.sh first.

Inputs, all in <work-dir>:
  plan.json            plan of the code against an empty state (what the code declares)
  schema.json          provider schemas (attribute names, schema_version, identity schemas)
  whoami-<provider>.txt  identity of the credentials used (account / subscription / project)
  *.json               per-type live API data written by adapters/<provider>/<type>.capture.sh

Resource knowledge lives in adapters: adapters/<provider>/<resource_type>.py, which defines

    def build(rc, ctx):  # rc = one entry of plan.json resource_changes
        return attributes_dict, identity_dict_or_None

The core assembles the state (format v4, serial 1, fresh lineage, schema_version, identity,
dependencies), checks every attribute set against the provider schema, refuses to overwrite an
existing state file, and writes nothing if any resource type has no adapter. For types with no
adapter it writes <work-dir>/skeleton-<type>.json listing the config values and the attributes
the live API must supply, to start a new adapter from.

It never runs `terraform import`, and never reads or copies any other state file.
See SKILL.md, "Adding a resource type".
"""
import argparse
import glob
import importlib.util
import json
import os
import re
import sys
import uuid
from check_plan import check

SKILL_DIR = os.path.dirname(os.path.abspath(__file__))
ADAPTERS = os.path.join(SKILL_DIR, "adapters")
DEFAULT_PRIVATE = "bnVsbA=="  # base64 "null": what SDKv2-based providers store. An adapter may set PRIVATE.


def die(msg):
    sys.exit(f"gen_state: {msg}")


def load(path):
    with open(path) as f:
        return json.load(f)


def short_provider(source):
    """registry.terraform.io/hashicorp/aws -> aws"""
    return source.rstrip("/").split("/")[-1]


class Ctx:
    """Everything an adapter's build() may use. Adapters must not call the network."""

    die = staticmethod(die)

    def __init__(self, work, provider_source, prov_schema):
        self.work = work
        self.provider = short_provider(provider_source)
        self.schemas = prov_schema["resource_schemas"]
        self.identity_schemas = prov_schema.get("resource_identity_schemas", {})
        self._cache = {}

    def whoami(self):
        """The credentials identity captured by adapters/<provider>/whoami.sh (e.g. AWS account id)."""
        path = os.path.join(self.work, f"whoami-{self.provider}.txt")
        if not os.path.exists(path):
            die(f"missing {path}; adapters/{self.provider}/whoami.sh must exist and capture.sh must run")
        with open(path) as f:
            return f.read().strip()

    def file(self, prefix, name):
        """Captured JSON <work>/<prefix>-<name>.json."""
        path = os.path.join(self.work, f"{prefix}-{name}.json")
        if not os.path.exists(path):
            die(f"missing captured data {path}; the adapter's capture script must write it")
        if path not in self._cache:
            self._cache[path] = load(path)
        return self._cache[path]

    def captured_names(self, prefix):
        return [os.path.basename(p)[len(prefix) + 1:-5] for p in glob.glob(os.path.join(self.work, f"{prefix}-*.json"))]

    def check(self, rtype, attrs, identity):
        """Attribute names must equal the provider schema; identity keys must equal the identity schema."""
        block = self.schemas[rtype]["block"]
        known = set(block.get("attributes", {})) | set(block.get("block_types", {}))
        if set(attrs) != known:
            die(f"{rtype}: missing={sorted(known - set(attrs))} unexpected={sorted(set(attrs) - known)}")
        ident = self.identity_schemas.get(rtype)
        if ident is not None and set(identity or {}) != set(ident["attributes"]):
            die(f"{rtype} identity: want {sorted(ident['attributes'])} got {sorted(identity or {})}")

    def schema_version(self, rtype):
        return self.schemas[rtype]["version"]


def load_adapter(provider, rtype):
    path = os.path.join(ADAPTERS, provider, rtype + ".py")
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location(f"adapter_{provider}_{rtype}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "build"):
        die(f"{path} must define build(rc, ctx)")
    return mod


def write_skeleton(work, rc, ctx):
    """What a new adapter has to provide for this resource, from the plan and the provider schema."""
    block = ctx.schemas[rc["type"]]["block"]
    unknown = rc["change"].get("after_unknown") or {}
    cfg = rc["change"].get("after") or {}
    attrs = block.get("attributes", {})
    skel = {
        "provider": ctx.provider,
        "type": rc["type"],
        "example_address": rc["address"],
        "schema_version": ctx.schema_version(rc["type"]),
        "identity_attributes": sorted(ctx.identity_schemas.get(rc["type"], {}).get("attributes", {})),
        "config_from_plan": cfg,
        "computed_from_live_api": sorted(k for k, v in unknown.items() if v is True),
        "unknown_in_plan": unknown,
        "attributes_in_schema": {k: {x: v for x, v in a.items() if x in ("type", "required", "optional", "computed", "sensitive")}
                                 for k, a in sorted(attrs.items())},
        "block_types_in_schema": sorted(block.get("block_types", {})),
        "next": f"python3 skills/terraform-state-from-code/new_adapter.py {ctx.provider} {rc['type']} <work-dir>",
    }
    path = os.path.join(work, f"skeleton-{rc['type']}.json")
    with open(path, "w") as f:
        json.dump(skel, f, indent=2, sort_keys=True)
        f.write("\n")
    return path


REF = re.compile(r"^([a-z0-9_]+\.[A-Za-z0-9_-]+)")
SKIP_REF = ("var.", "local.", "each.", "count.", "path.", "terraform.", "data.", "module.")


def dependencies(plan, rtype, rname):
    """Resource addresses (no index) referenced by this resource's expressions."""
    deps = set()
    for res in plan["configuration"]["root_module"].get("resources", []):
        if res["type"] != rtype or res["name"] != rname:
            continue

        def walk(node):
            if isinstance(node, dict):
                for ref in node.get("references", []) or []:
                    if not ref.startswith(SKIP_REF):
                        m = REF.match(ref)
                        if m:
                            deps.add(m.group(1))
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(res.get("expressions", {}))
        for ref in res.get("depends_on", []):
            match = re.match(r"^(?:data\.)?[a-z0-9_]+\.[A-Za-z0-9_-]+", ref)
            if not match or ref.startswith("module."):
                die(f"{rtype}.{rname}: unsupported explicit dependency {ref}")
            deps.add(match.group(0))
    deps.discard(f"{rtype}.{rname}")
    return sorted(deps)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("module")
    ap.add_argument("work")
    ap.add_argument("--out", help="state path (default <module>/terraform.tfstate)")
    args = ap.parse_args()

    out = args.out or os.path.join(args.module, "terraform.tfstate")
    if os.path.exists(out):
        die(f"refusing to overwrite existing {out}")

    plan = load(os.path.join(args.work, "plan.json"))
    try:
        check(plan)
    except ValueError as exc:
        die(str(exc))
    prov = load(os.path.join(args.work, "schema.json"))["provider_schemas"]

    changes = [rc for rc in plan.get("resource_changes", []) if rc["mode"] == "managed"]
    if not changes:
        die("the plan declares no managed resources")
    if any(rc.get("module_address") for rc in changes):
        die("resources inside child modules are not supported yet; see SKILL.md")

    ctxs, adapters, missing = {}, {}, {}
    for rc in changes:
        src = rc["provider_name"]
        if src not in prov:
            die(f"provider {src} not in schema.json")
        ctx = ctxs.setdefault(src, Ctx(args.work, src, prov[src]))
        if rc["type"] not in ctx.schemas:
            die(f"{rc['type']} is not in the {src} schema")
        key = (ctx.provider, rc["type"])
        if key not in adapters:
            adapters[key] = load_adapter(*key)
        if adapters[key] is None and rc["type"] not in missing:
            missing[rc["type"]] = write_skeleton(args.work, rc, ctx)
    if missing:
        lines = "\n".join(f"  {t}  (skeleton: {p})" for t, p in sorted(missing.items()))
        die(f"no adapter for:\n{lines}\nAdd adapters/<provider>/<type>.py, see SKILL.md. No state was written.")

    resources = {}
    for rc in changes:
        ctx = ctxs[rc["provider_name"]]
        mod = adapters[(ctx.provider, rc["type"])]
        attrs, identity = mod.build(rc, ctx)
        ctx.check(rc["type"], attrs, identity)
        inst = {"schema_version": ctx.schema_version(rc["type"]), "attributes": attrs,
                "sensitive_attributes": [], "private": getattr(mod, "PRIVATE", DEFAULT_PRIVATE)}
        if rc["type"] in ctx.identity_schemas:
            inst["identity_schema_version"] = ctx.identity_schemas[rc["type"]]["version"]
            inst["identity"] = identity
        deps = dependencies(plan, rc["type"], rc["name"])
        if deps:
            inst["dependencies"] = deps
        if "index" in rc:
            inst = {"index_key": rc["index"], **inst}
        res = resources.setdefault((rc["type"], rc["name"]), {
            "mode": "managed", "type": rc["type"], "name": rc["name"],
            "provider": f'provider["{rc["provider_name"]}"]', "instances": []})
        res["instances"].append(inst)

    for res in resources.values():
        res["instances"].sort(key=lambda i: str(i.get("index_key", "")))

    state = {
        "version": 4,
        "terraform_version": plan["terraform_version"],
        "serial": 1,
        "lineage": str(uuid.uuid4()),
        "outputs": {},
        "resources": [resources[k] for k in sorted(resources)],
        "check_results": None,
    }
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "x") as f:
        json.dump(state, f, indent=2)
        f.write("\n")
    n = sum(len(r["instances"]) for r in state["resources"])
    print(f"wrote {out}: {n} instances in {len(state['resources'])} resources, lineage {state['lineage']}")


if __name__ == "__main__":
    main()
