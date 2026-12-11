"""aws_route53_record adapter (plain records only; alias and routing policies are refused).
Worked example. Reads r53-zone-<name>.json and r53-rrsets-<name>.json written by aws_route53_zone.capture.sh.
"""


def _zone_for(ctx, fqdn):
    """The captured zone whose name is the longest suffix of the record name."""
    best = None
    for z in ctx.captured_names("r53-zone"):
        if (fqdn == z or fqdn.endswith("." + z)) and (best is None or len(z) > len(best)):
            best = z
    if best is None:
        ctx.die(f"no captured zone contains record {fqdn}; declare the zone in this module or extend the capture")
    return best


def build(rc, ctx):
    cfg = rc["change"]["after"]
    name, rtype = cfg["name"].rstrip("."), cfg["type"]
    zone = _zone_for(ctx, name)
    zid = ctx.file("r53-zone", zone)["HostedZone"]["Id"].replace("/hostedzone/", "")
    live = [r for r in ctx.file("r53-rrsets", zone)["ResourceRecordSets"]
            if r["Name"].rstrip(".") == name and r["Type"] == rtype]
    if len(live) != 1:
        ctx.die(f"{rc['address']}: expected 1 live record set for {name} {rtype}, found {len(live)}")
    r = live[0]
    extra = [k for k in r if k not in ("Name", "Type", "TTL", "ResourceRecords")]
    if extra:
        ctx.die(f"{rc['address']}: live record uses {extra}; alias/routing policies need an extended adapter")
    records = sorted(v["Value"] for v in r["ResourceRecords"])
    attrs = {
        "alias": [],
        "allow_overwrite": None,
        "cidr_routing_policy": [],
        "failover_routing_policy": [],
        "fqdn": name,
        "geolocation_routing_policy": [],
        "geoproximity_routing_policy": [],
        "health_check_id": "",                      # provider reads "" not null
        "id": f"{zid}_{name}_{rtype}",
        "latency_routing_policy": [],
        "multivalue_answer_routing_policy": False,  # provider reads false, not null
        "name": name,
        "records": records,                          # sorted
        "set_identifier": "",                        # provider reads "" not null
        "timeouts": None,
        "ttl": r["TTL"],
        "type": rtype,
        "weighted_routing_policy": [],
        "zone_id": zid,
    }
    return attrs, {"account_id": ctx.whoami(), "name": name, "set_identifier": None, "type": rtype, "zone_id": zid}
