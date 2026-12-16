"""Workstation only. Read existing Elasticsearch Nodes Stats JSON. No API client."""
import argparse
import json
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
    return data


def snapshot(node):
    size = number(node, "fs", "total", "total_in_bytes")
    available = number(node, "fs", "total", "available_in_bytes")
    if not size or available is None or available > size:
        available = None
    fs = node.get("fs") or {}
    io = fs.get("io_stats") if isinstance(fs, dict) else None
    devices = io.get("devices") if isinstance(io, dict) else None
    return {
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


def analyze(current, baseline=None):
    result = {"scope": "existing_nodes_stats", "backend": "unverified",
              "failed_nodes": number(current, "_nodes", "failed"), "nodes": []}
    if baseline is not None:
        if not current.get("cluster_name") or current["cluster_name"] != baseline.get("cluster_name"):
            raise ValueError("Baseline requires matching cluster names")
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
        result["nodes"].append(row)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(load(args.current), load(args.baseline) if args.baseline else None),
                         indent=2, allow_nan=False))
    except (OSError, ValueError, RecursionError) as exc:
        print("E_INPUT: check JSON format, size, permissions and cluster match (%s)" %
              type(exc).__name__, file=sys.stderr)
        sys.exit(2)
