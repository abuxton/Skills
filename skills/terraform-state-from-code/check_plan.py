#!/usr/bin/env python3
"""Reject plan configurations that cannot be reconstructed safely."""
import json
import os
import sys


def check(plan):
    config = plan.get("configuration", {})
    providers = config.get("provider_config", {})
    for resource in config.get("root_module", {}).get("resources", []):
        if resource.get("mode") != "managed":
            continue
        key = resource.get("provider_config_key")
        provider = providers.get(key, {})
        if not key or key not in providers:
            raise ValueError(f"{resource['address']}: provider configuration cannot be determined")
        if provider.get("alias") or (key and "." in key):
            raise ValueError(f"{resource['address']}: aliased providers are not supported")
        if (provider.get("full_name", "").endswith("/google")
                and "project" in resource.get("expressions", {})):
            raise ValueError(f"{resource['address']}: Google resource-level project is not supported")
    for provider in providers.values():
        if provider.get("full_name", "").endswith("/aws"):
            if "default_tags" in provider.get("expressions", {}):
                raise ValueError("AWS provider default_tags are not supported")
    if any(k.startswith("TF_AWS_DEFAULT_TAGS_") for k in os.environ):
        raise ValueError("AWS provider default tags in the environment are not supported")
    zones = [(r.get("change", {}).get("after") or {}).get("name")
             for r in plan.get("resource_changes", [])
             if r.get("mode") == "managed" and r.get("type") == "aws_route53_zone"]
    if any(not name for name in zones) or len(zones) != len(set(zones)):
        raise ValueError("Route 53 zone names must be known and unique")
    outputs = config.get("root_module", {}).get("outputs", {})
    if outputs:
        raise ValueError("root outputs are not supported; no state was written")


if __name__ == "__main__":
    try:
        with open(sys.argv[1]) as f:
            check(json.load(f))
    except (ValueError, OSError) as exc:
        sys.exit(f"check_plan: {exc}")
