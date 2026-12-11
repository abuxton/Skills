import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, HERE / path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


check_plan = module("check_plan", "check_plan.py")
record = module("record", "adapters/aws/aws_route53_record.py")
zone = module("zone", "adapters/aws/aws_route53_zone.py")


def plan():
    return {
        "configuration": {
            "provider_config": {"aws": {"full_name": "registry.terraform.io/hashicorp/aws"}},
            "root_module": {"resources": [
                {"address": "aws_route53_record.test", "type": "aws_route53_record",
                 "name": "test", "mode": "managed", "provider_config_key": "aws",
                 "depends_on": ["aws_route53_zone.parent", "data.aws_caller_identity.current"]}]},
        },
        "resource_changes": [],
    }


class Context:
    def __init__(self):
        self.data = {
            ("r53-zone", "example.com"): {"HostedZone": {"Id": "/hostedzone/PARENT", "Config": {}}},
            ("r53-zone", "sub.example.com"): {"HostedZone": {"Id": "/hostedzone/CHILD", "Config": {}}},
            ("r53-rrsets", "example.com"): {"ResourceRecordSets": [
                {"Name": "sub.example.com.", "Type": "NS", "TTL": 300,
                 "ResourceRecords": [{"Value": "parent"}]}]},
            ("r53-rrsets", "sub.example.com"): {"ResourceRecordSets": [
                {"Name": "sub.example.com.", "Type": "NS", "TTL": 300,
                 "ResourceRecords": [{"Value": "child"}]}]},
        }

    def file(self, prefix, name):
        return self.data[prefix, name]

    def captured_names(self, prefix):
        return [name for kind, name in self.data if kind == prefix]

    def whoami(self):
        return "123"

    def die(self, message):
        raise ValueError(message)


class ReviewFixTests(unittest.TestCase):
    def test_record_selects_configured_zone_and_preserves_overwrite(self):
        rc = {"address": "aws_route53_record.test", "change": {"after": {
            "name": "sub.example.com", "type": "NS", "zone_id": "PARENT", "allow_overwrite": True}}}
        attrs, identity = record.build(rc, Context())
        self.assertEqual(attrs["records"], ["parent"])
        self.assertTrue(attrs["allow_overwrite"])
        self.assertEqual(identity["zone_id"], "PARENT")
        for zid in (None, "MISSING"):
            rc["change"]["after"]["zone_id"] = zid
            with self.assertRaises(ValueError):
                record.build(rc, Context())

    def test_private_zone_is_rejected(self):
        ctx = Context()
        ctx.data["r53-zone", "example.com"]["HostedZone"]["Config"]["PrivateZone"] = True
        with self.assertRaisesRegex(ValueError, "private"):
            zone.build({"address": "aws_route53_zone.test",
                        "change": {"after": {"name": "example.com"}}}, ctx)

    def test_reject_unsupported_plan_configurations(self):
        check_plan.check(plan())
        p = plan()
        p["configuration"]["provider_config"]["aws"]["alias"] = "dns"
        with self.assertRaisesRegex(ValueError, "aliased"):
            check_plan.check(p)
        p = plan()
        p["configuration"]["provider_config"]["aws"]["expressions"] = {"default_tags": {}}
        with self.assertRaisesRegex(ValueError, "default_tags"):
            check_plan.check(p)
        with patch.dict(os.environ, {"TF_AWS_DEFAULT_TAGS_team": "example"}):
            with self.assertRaisesRegex(ValueError, "default tags"):
                check_plan.check(plan())
        p = plan()
        p["configuration"]["root_module"]["outputs"] = {"result": {}}
        with self.assertRaisesRegex(ValueError, "outputs"):
            check_plan.check(p)
        p = plan()
        z = {"mode": "managed", "type": "aws_route53_zone", "change": {"after": {"name": "same"}}}
        p["resource_changes"] = [z, copy.deepcopy(z)]
        with self.assertRaisesRegex(ValueError, "unique"):
            check_plan.check(p)

    def test_explicit_dependencies(self):
        import sys
        sys.path.insert(0, str(HERE))
        try:
            gen = module("gen_state", "gen_state.py")
        finally:
            sys.path.pop(0)
        self.assertEqual(gen.dependencies(plan(), "aws_route53_record", "test"),
                         ["aws_route53_zone.parent", "data.aws_caller_identity.current"])
        p = plan()
        p["configuration"]["root_module"]["resources"][0]["depends_on"] = ["module.other"]
        with self.assertRaises(SystemExit):
            gen.dependencies(p, "aws_route53_record", "test")

    def test_google_project_and_azure_subscription(self):
        with tempfile.TemporaryDirectory() as work:
            p = Path(work) / "plan.json"
            data = {"configuration": {"provider_config": {"google": {
                "full_name": "registry.terraform.io/hashicorp/google", "expressions": {}}}}}
            p.write_text(json.dumps(data))
            env = {**os.environ, "GOOGLE_PROJECT": "env-project", "ARM_SUBSCRIPTION_ID": "arm-sub"}
            google = HERE / "adapters/google/whoami.sh"
            azure = HERE / "adapters/azurerm/whoami.sh"
            self.assertEqual(subprocess.check_output(["bash", google, p], env=env, text=True).strip(), "env-project")
            self.assertEqual(subprocess.check_output(["bash", azure], env=env, text=True).strip(), "arm-sub")
            data["configuration"]["provider_config"]["google"]["expressions"]["project"] = {"constant_value": "code-project"}
            p.write_text(json.dumps(data))
            self.assertEqual(subprocess.check_output(["bash", google, p], env=env, text=True).strip(), "code-project")
            data["configuration"]["provider_config"]["google"]["expressions"]["project"] = {"references": ["var.project"]}
            p.write_text(json.dumps(data))
            self.assertNotEqual(subprocess.run(["bash", google, p], env=env, capture_output=True).returncode, 0)

    def test_duplicate_live_zones_are_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            aws = work / "aws"
            aws.write_text("#!/bin/sh\nprintf '%s\\n' '{\"HostedZones\":[{\"Name\":\"example.com.\",\"Id\":\"A\"},{\"Name\":\"example.com.\",\"Id\":\"B\"}]}'\n")
            aws.chmod(0o755)
            p = work / "plan.json"
            p.write_text(json.dumps({"resource_changes": [{"type": "aws_route53_zone", "mode": "managed",
                                                          "change": {"after": {"name": "example.com"}}}]}))
            result = subprocess.run(["bash", HERE / "adapters/aws/aws_route53_zone.capture.sh", p, work],
                                    env={**os.environ, "PATH": f"{work}:{os.environ['PATH']}"},
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("found 2", result.stderr)

    def test_verify_isolates_state_and_does_not_print_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tmp/work").mkdir(parents=True)
            (root / "module").mkdir()
            (root / "module/terraform.tfstate").write_text(json.dumps({"serial": 1, "lineage": "unique"}))
            (root / "tmp/work/whoami-azurerm.txt").write_text("sub\n")
            terraform = root / "terraform"
            terraform.write_text("""#!/bin/bash
printf '%s|%s|%s\\n' "$TF_WORKSPACE" "$TF_DATA_DIR" "$*" >> "$CALLS"
case "$2" in
  init|validate) exit 0 ;;
  plan) case " $* " in *" -refresh-only "*) exit 2 ;; *) exit 0 ;; esac ;;
  show) case "$4" in
    *verify-refresh*) printf '%s\\n' '{"resource_drift":[{"address":"example.test","change":{"before":{"secret":"before-value"},"after":{"secret":"after-value"}}}]}' ;;
    *) printf '%s\\n' '{"configuration":{"provider_config":{},"root_module":{}},"resource_changes":[]}' ;;
    esac ;;
esac
""")
            terraform.chmod(0o755)
            env = {**os.environ, "PATH": f"{root}:{os.environ['PATH']}", "CALLS": str(root / "calls"),
                   "TF_WORKSPACE": "other", "ARM_SUBSCRIPTION_ID": "sub"}
            result = subprocess.run(["bash", HERE / "verify.sh", root / "module", "tmp/work"],
                                    cwd=root, env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(".secret", result.stdout)
            self.assertNotIn("before-value", result.stdout + result.stderr)
            self.assertNotIn("after-value", result.stdout + result.stderr)
            calls = (root / "calls").read_text().splitlines()
            self.assertTrue(all(line.startswith("default|") for line in calls))
            self.assertTrue(any("init -backend=false" in line for line in calls))
            self.assertTrue(all(f"-state={root}/module/terraform.tfstate" in line
                                for line in calls if " plan " in line))
            env["TF_CLI_ARGS_plan"] = "-state=other"
            self.assertNotEqual(subprocess.run(["bash", HERE / "verify.sh", root / "module", "tmp/work"],
                                               cwd=root, env=env, capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
