#!/usr/bin/env bash
# aws_route53_record needs no capture of its own: records are read from the r53-rrsets-<zone>.json
# files that aws_route53_zone.capture.sh writes. The zone must therefore be declared in the same
# module. If it is not, add the lookup here (list-hosted-zones-by-name, then list-resource-record-sets).
exit 0
