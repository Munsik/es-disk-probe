"""Workstation only. Read existing Elasticsearch Nodes Stats JSON. No API client."""
import argparse
import json
import locale
import os
import sys
from pathlib import Path

LIMIT = 64 * 1024 * 1024


def number(obj, *keys):
    for key in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj if type(obj) is int and 0 <= obj <= 2**63-1 else None


def load(path):
    if not path.is_file():
        raise ValueError("Expected an existing regular JSON file")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT+1)
    if len(raw) > LIMIT:
        raise ValueError("Use an export under 64 MiB")
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), dict) or not data["nodes"]:
        raise ValueError("Expected a Nodes Stats response with nodes")
    if any(not isinstance(n, dict) for n in data["nodes"].values()):
        raise ValueError("Invalid node record")
    if not any(snapshot(node)["has_stats"] for node in data["nodes"].values()):
        raise ValueError("No supported disk, merge or queue metrics")
    return data


def snapshot(node):
    size = number(node, "fs", "total", "total_in_bytes")
    available = number(node, "fs", "total", "available_in_bytes")
    if not size or available is None or available > size:
        available = None
    fs = node.get("fs") or {}
    io = fs.get("io_stats") if isinstance(fs, dict) else None
    devices = io.get("devices") if isinstance(io, dict) else None
    row = {
        "fs_timestamp_ms": number(node, "fs", "timestamp"),
        "capacity_bytes": size,
        "available_bytes": available,
        "available_pct": None if available is None else round(100 * available / size, 2),
        "merge_current": number(node, "indices", "merges", "current"),
        "write_queue": number(node, "thread_pool", "write", "queue"),
        "devices": [
            {key: number(dev, key) for key in ("read_operations", "write_operations",
                                               "read_kilobytes", "write_kilobytes")}
            for dev in devices if isinstance(dev, dict)
        ] if isinstance(devices, list) else None,
    }
    row["has_stats"] = any(row[k] is not None for k in
                           ("available_bytes", "merge_current", "write_queue")) or any(
        value is not None for dev in row["devices"] or [] for value in dev.values())
    return row


def identity(data, key):
    value = data.get(key)
    if value is None or value == "_na_":
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Invalid cluster identity")
    return value


def coverage(data):
    counts = data.get("_nodes")
    if counts is None:
        return "unknown"
    if not isinstance(counts, dict):
        return "partial"
    failed = number(data, "_nodes", "failed")
    if failed != 0:
        return "partial"
    for key in ("successful", "total"):
        if key in counts and number(counts, key) != len(data["nodes"]):
            return "partial"
    return "complete" if "total" in counts else "unknown"


def analyze(current, baseline=None, confirm_same_cluster=False):
    result = {"scope": "existing_nodes_stats", "backend": "unverified",
              "failed_nodes": number(current, "_nodes", "failed"), "nodes": []}
    result["coverage"] = coverage(current)
    if baseline is not None:
        name = identity(current, "cluster_name")
        if not name or name != identity(baseline, "cluster_name"):
            raise ValueError("Baseline requires matching cluster names")
        left = identity(current, "cluster_uuid")
        right = identity(baseline, "cluster_uuid")
        if left and right and left != right:
            raise ValueError("Cluster UUID mismatch")
        if not (left and right) and not confirm_same_cluster:
            raise ValueError("Missing cluster UUID. Verify origin before --confirm-same-cluster")
        result["identity"] = "uuid" if left and right else "operator_confirmed"
        result["baseline_failed_nodes"] = number(baseline, "_nodes", "failed")
        result["baseline_coverage"] = coverage(baseline)
        if "partial" in (result["coverage"], result["baseline_coverage"]):
            raise ValueError("Incomplete or inconsistent node counts. Inspect each snapshot separately")
        result["baseline_only_nodes"] = len(set(baseline["nodes"]) - set(current["nodes"]))
    for i, (node_id, node) in enumerate(sorted(current["nodes"].items()), 1):
        row = snapshot(node)
        row["ordinal"] = i
        if baseline is not None:
            old = snapshot(baseline["nodes"].get(node_id, {}))
            row["available_change_bytes"] = None
            if node_id not in baseline["nodes"]:
                row["comparison"] = "node_unmatched"
            elif None in (row["fs_timestamp_ms"], old["fs_timestamp_ms"],
                           row["available_bytes"], old["available_bytes"]):
                row["comparison"] = "missing_evidence"
            elif row["fs_timestamp_ms"] <= old["fs_timestamp_ms"]:
                row["comparison"] = "stale_or_reversed"
            elif row["capacity_bytes"] != old["capacity_bytes"]:
                row["comparison"] = "capacity_changed"
            else:
                row["comparison"] = "same_node_capacity"
                row["available_change_bytes"] = row["available_bytes"] - old["available_bytes"]
        row["confidence"] = "unknown"
        if row["available_bytes"] is not None:
            row["confidence"] = "high" if result["coverage"] == "complete" else "medium"
            if baseline is not None:
                if row["available_change_bytes"] is None:
                    row["confidence"] = "unknown"
                elif result["identity"] != "uuid" or result["baseline_coverage"] != "complete":
                    row["confidence"] = "medium"
        elif row["has_stats"] and baseline is None:
            row["confidence"] = "low"
        result["nodes"].append(row)
    return result


def default_lang():
    """ko when the workstation locale is Korean, otherwise en. Windows has no LANG, so ask Python there."""
    name = next((os.environ[v] for v in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(v)), None)
    return "ko" if (name or locale.getlocale()[0] or "").lower().startswith("ko") else "en"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current", type=Path, nargs="?")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--confirm-same-cluster", action="store_true",
                        help="Only after verifying both exports when a UUID is missing")
    parser.add_argument("--peer", type=int, help="Reference ordinal in this snapshot")
    parser.add_argument("--guest", type=Path, help="Previously captured passive-v2 stdout")
    parser.add_argument("--guest-baseline", type=Path, help="Earlier guest interval")
    parser.add_argument("--confirm-same-guest", action="store_true",
                        help="Verify that the guest and target disk match across intervals")
    parser.add_argument("--html", action="store_true", help="Emit a standalone report to stdout")
    parser.add_argument("--lang", choices=["ko", "en"], default=default_lang(),
                        help="HTML report language. Follows the locale by default")
    args = parser.parse_args()
    if args.guest_baseline and not args.guest:
        parser.error("--guest-baseline requires --guest")
    if not args.current and (not args.guest or args.baseline or args.peer is not None):
        parser.error("Supply a Nodes Stats export or --guest alone")
    try:
        data = analyze(load(args.current), load(args.baseline) if args.baseline else None,
                       args.confirm_same_cluster) if args.current else {"nodes":[]}
        if args.peer is not None:
            if not 1 <= args.peer <= len(data["nodes"]):
                raise ValueError("Peer ordinal out of range")
            data["peer"] = args.peer
            ref = data["nodes"][args.peer-1]
            for row in data["nodes"]:
                for field in ("available_pct", "merge_current", "write_queue"):
                    if None not in (ref[field], row[field]):
                        row[field+"_vs_peer"] = round(row[field]-ref[field], 2)
        if args.guest:
            from es_disk_report import read_guest
            data["guest"] = read_guest(args.guest)
            if args.guest_baseline:
                from es_disk_report import compare_guest
                data["guest_comparison"] = compare_guest(data["guest"], read_guest(args.guest_baseline),
                                                         args.confirm_same_guest)
        if args.html:
            from es_disk_report import render
            print(render(data, args.lang))
        else:
            print(json.dumps(data, indent=2, allow_nan=False))
    except (OSError, ValueError, RecursionError) as exc:
        message = str(exc) if type(exc) is ValueError else "Check input format or permissions"
        print("E_INPUT: "+message, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
