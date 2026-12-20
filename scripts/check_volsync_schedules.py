"""Check backup pairs and NAS start times in a full flate build ks -o json render."""

import json
import re
import sys


HOURLY = {"default/home-assistant", "default/librechat"}


def check(resources):
    sources = {}
    starts = []
    errors = []
    for obj in resources:
        if obj["kind"] != "ReplicationSource":
            continue
        meta = obj["metadata"]
        name = f"{meta['namespace']}/{meta['name']}"
        spec = obj["spec"]
        cron = spec["trigger"]["schedule"]
        match = re.fullmatch(r"([0-5]?\d) (\*|[01]?\d|2[0-3]) \* \* \*", cron)
        if not match:
            errors.append(f"{name} has an unexpected schedule {cron!r}")
            continue
        minute, hour = match.groups()
        hourly = hour == "*"
        if hourly != (name in HOURLY):
            errors.append(f"{name} should run {'hourly' if name in HOURLY else 'daily'}")
        hours = range(24) if hourly else [int(hour)]
        times = [h * 60 + int(minute) for h in hours]
        starts.extend((time, name) for time in times)
        sources[name] = (spec["sourcePVC"], times[0])

    for name in HOURLY | {key.removesuffix("-r2") for key in sources}:
        remote = name + "-r2"
        if name not in sources or remote not in sources:
            errors.append(f"{name} needs both MinIO and R2 backups")
            continue
        local_pvc, local_start = sources[name]
        remote_pvc, remote_start = sources[remote]
        if local_pvc != remote_pvc:
            errors.append(f"{name} backs up different claims to MinIO and R2")
        if name in HOURLY:
            if (remote_start - local_start) % 60 != 30:
                errors.append(f"{name} needs R2 halfway between hourly starts")
        elif abs(remote_start - local_start) != 12 * 60:
            errors.append(f"{name} needs MinIO and R2 starts 12 hours apart")

    starts.sort()
    if starts:
        first, name = starts[0]
        starts.append((first + 24 * 60, name))
    for (start, name), (following, other) in zip(starts, starts[1:]):
        if following - start < 5:
            errors.append(
                f"{start // 60:02}:{start % 60:02} UTC {name} and {other} start less than five minutes apart"
            )
    return errors


if __name__ == "__main__":
    problems = check(json.load(sys.stdin))
    if problems:
        sys.exit("\n".join(sorted(problems)))
