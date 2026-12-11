"""aws_route53_zone adapter. Worked example: every quirk below was found by comparing a hand-written
state with `terraform plan -refresh-only` (see SKILL.md, Troubleshooting).

Captured by aws_route53_zone.capture.sh: r53-zone-<name>.json, r53-tags-<name>.json, r53-rrsets-<name>.json
"""


def build(rc, ctx):
    cfg = rc["change"]["after"]          # config values the code sets (known at plan time)
    name = cfg["name"]
    info = ctx.file("r53-zone", name)    # live API data
    if info["HostedZone"]["Config"].get("PrivateZone"):
        ctx.die(f"{rc['address']}: private hosted zones are not supported")
    tags = {t["Key"]: t["Value"] for t in ctx.file("r53-tags", name)["ResourceTagSet"]["Tags"]}
    zid = info["HostedZone"]["Id"].replace("/hostedzone/", "")
    soa = next(r for r in ctx.file("r53-rrsets", name)["ResourceRecordSets"]
               if r["Type"] == "SOA" and r["Name"] == name + ".")
    attrs = {
        "arn": f"arn:aws:route53:::hostedzone/{zid}",
        "comment": info["HostedZone"]["Config"].get("Comment", ""),
        "delegation_set_id": "",          # provider reads "" not null
        "enable_accelerated_recovery": False,
        "force_destroy": cfg.get("force_destroy", False),
        "id": zid,
        "name": name,
        "name_servers": sorted(info["DelegationSet"]["NameServers"]),  # provider reads them sorted
        "primary_name_server": soa["ResourceRecords"][0]["Value"].split()[0].rstrip("."),  # SOA MNAME, not the first NS
        "tags": tags,
        "tags_all": tags,                 # no provider default_tags here
        "timeouts": None,
        "vpc": [],
        "zone_id": zid,
    }
    # Terraform 1.15 resource identity; keys come from resource_identity_schemas in schema.json
    return attrs, {"account_id": ctx.whoami(), "zone_id": zid}
