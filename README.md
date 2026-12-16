# es-disk-probe

English | [한국어](README.ko.md)

**Zero additional work on production means no deployment and no execution on the node.** Use existing monitoring or previously exported files on a separate workstation. This is an unofficial diagnostic tool.

| Environment | Entry point | Behavior |
|---|---|---|
| No new processes or changes on the node | `es_disk_offline.py` on a workstation | Existing Elasticsearch Nodes Stats JSON only |
| Short guest observations permitted | `es_disk_collect.sh` on a Linux VM | One snapshot to stdout by default, optional second sample |
| Isolated lab only | [Bundle manual](BUNDLE.md) | Legacy reports, file creation, compression and optional ES and hardware calls |

**Breaking CLI change.** The original v0.11.1 collector and old downloads write files. Verify this revision on your workstation first. Old flags including `--light` and `--no-es` fail closed. Do not run the lab bundle, cluster probe, renderer or test suite on production.

## Offline first

On the workstation use Python 3.8+ with an existing Nodes Stats response. Omit the baseline for a single snapshot. Do not issue new API calls to obtain missing evidence.

```bash
python3 -B es_disk_offline.py current.json --baseline previous.json
```

Inputs are limited to 64 MiB each. Output uses file-local node ordinals and omits names, paths, addresses and node IDs. Missing values are null. Check failed_nodes for partial responses. Device counts are raw observations. The script does not infer latency or ES-specific IOPS. Review merge_current and write_queue alongside available space.

Verify cluster identity separately. The tool compares available bytes (current minus baseline) only for matching cluster names, node IDs and capacity with increasing fs timestamps. Identical capacity cannot establish device continuity.

### Workstation reports

Keep `es_disk_offline.py` and `es_disk_report.py` together. Redirect output only on the analyst workstation.

```bash
python3 -B es_disk_offline.py current.json --peer 1 --html --lang en > nodes.html
python3 -B es_disk_offline.py --guest guest.txt --html --lang en > guest.html
python3 -B es_disk_offline.py current.json --guest guest.txt --html --lang en > review.html
```

Peer comparisons use snapshot-local ordinals. Choose a node with a comparable role and workload. Differences are percentage points of available space, active merge count and write queue depth. Baselines with failed nodes, inconsistent counts or conflicting cluster UUIDs are rejected. If a UUID is missing, first verify both sources independently and only then add `--confirm-same-cluster`. A partial single snapshot remains viewable.

Guest input accepts one previously captured complete passive-v2 stdout record up to 32 KiB. Never assume it matches a particular node or timestamp. Confidence describes the completeness of capacity or interval evidence. Complete capacity evidence ranks high. Limited coverage or manual identity confirmation caps confidence at medium. Partial evidence and missing device continuity lower confidence. Missing or incomparable data stays unknown. A single guest interval never ranks above medium.

### Compare two guest windows

Use two existing passive-v2 intervals on the workstation. Independently confirm the same guest and disk first. Both need timestamps, which can be missing on Bash before 4.2. Overlapping or reversed intervals, different requested durations or changed device topology block comparison. Reused device numbers may go undetected.

```bash
python3 -B es_disk_offline.py --guest current.txt --guest-baseline before.txt --confirm-same-guest --html --lang en > comparison.html
```

Bars share a scale within each row. Deltas are current minus previous, in percentage points for percentages. No completions means N/A for that direction’s await. Check load and I/O mix before interpreting changes.\n\n## Guest observation only when permitted

Run in the native Linux guest as an ordinary user. No installation, sudo, credentials, Python, chmod or ES connection required. Do not redirect output to a file. Pick one example and substitute an independently verified path or major:minor.

```bash
/bin/bash -p es_disk_collect.sh --hci
/bin/bash -p es_disk_collect.sh --hci -p /data/elasticsearch
/bin/bash -p es_disk_collect.sh --hci --device 253:0 --interval 10
```

- No target gives guest-wide pressure, available memory, dirty pages, writeback, swap and platform hints. Missing PSI is unknown.
- Path mode uses awk for lexical longest-prefix matching in the current mount namespace. Use a canonical absolute path with no symlinks. It never opens the supplied path or checks ownership or existence. Supported filesystems are ext2/3/4, XFS and F2FS. Confirm a real root deployment before using `-p /`.
- Device mode uses a numeric Linux major:minor. The topology display follows up to eight block layers with depth limited to four. Do not sum parent, partition and device-mapper statistics.
- An explicit interval takes two samples 5-60 seconds apart using sleep and awk. A single snapshot cannot establish latency. No completed operations means unknown await. Interval means cannot establish p95.
- The passive script reads kernel metadata. It never opens raw disks, scans processes, reads application files, runs hardware commands, contacts ES, connects to the network, modifies settings, writes temporary files or generates reports. Any execution consumes some CPU and memory. Program loading, access times and audit logs may have side effects.

Path observations recheck mount ID, major:minor and filesystem. Interval mode also compares block relationships and available disk sequences. It stops with exit 4 on observed changes, topology limits or elapsed time outside the requested interval minus 0.021 seconds to 120% plus 0.021 seconds. Transient changes reversed between samples can go undetected. Where exposed, SCSI host metadata distinguishes PVSCSI and VirtIO SCSI. NVMe alone cannot prove physical media.

## Interpreting VM and HCI signals

The HCI flag is an operator annotation. DMI is a hint only. A VMware VM does not establish vSAN, and virtual disks cannot identify physical media or prove host faults. Correlate the same time window in existing host and storage dashboards.

| Guest evidence | Check with the infrastructure owner |
|---|---|
| Higher await and average queue | Virtual disk and datastore latency, policy limits and backend queues |
| Several VMs slowing together | Shared host, rebuilds, resync, network pressure and competing workloads |
| Steal or CPU PSI | CPU ready and host overcommit. Zero steal cannot rule out contention. |
| Dirty pages, writeback and memory pressure | Ballooning, swap, reclaim and merge activity |
| High busy percentage | Compare latency across VMs. Parallel device saturation cannot be determined from busy time alone. |

## Failure triage

The original customer failure remains unconfirmed. Preserve any existing exit code and redacted error. Check for a non-Bash shell, CRLF, noexec, missing tools, read-only output paths, low free space, restricted process access or multiple JVMs. The legacy collector can spend 300 seconds sampling, wait for authentication and probe controllers. None of those steps run in the passive entry point.

| Exit | Action |
|---|---|
| 0 | Observations available. No health verdict implied. |
| 2 | Check flags and target syntax. Legacy options are disabled. |
| 3 | Verify target, ambiguous mounts, unsupported filesystem, hidden sysfs or root fallback. Mount matching stops above 1,024 records or 16 KiB per record. |
| 4 | Missing procfs, helper, counters, clock or counter continuity. Discard partial interval results. |

Do not increase permissions or retry automatically. With diskseq unavailable, device replacement can go undetected. Compare only within stable windows.

## References

[Elasticsearch path settings](https://www.elastic.co/docs/reference/elasticsearch/configuration-reference/path) · [Nodes Stats](https://www.elastic.co/docs/api/elasticsearch/operation/operation-nodes-stats) · [Linux I/O statistics](https://docs.kernel.org/admin-guide/iostats.html) · [PSI](https://docs.kernel.org/accounting/psi.html) · [procfs](https://www.kernel.org/doc/html/latest/filesystems/proc.html)

[MIT License](LICENSE)
