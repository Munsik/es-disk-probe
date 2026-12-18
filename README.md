**English** · [한국어](README.ko.md)

# es-disk-probe

If production nodes must stay untouched, **do not copy or run anything on them**. Use existing monitoring or previously exported files on a separate workstation. This is an unofficial diagnostic tool.

## Choose a collection method

| Environment | Entry point | Behavior |
|---|---|---|
| No new processes or changes on the node | `es_disk_offline.py` on a workstation | Existing Elasticsearch Nodes Stats JSON only |
| Short guest observations permitted | `es_disk_collect.sh` on a Linux VM | One snapshot to stdout by default, optional second sample |
| Isolated lab only | [Bundle manual](BUNDLE.md) | Legacy reports, file creation, compression and optional ES and hardware calls |

**Breaking CLI change.** The original v0.11.1 collector and old downloads write files. Verify this revision on your workstation first. Old flags including `--light` and `--no-es` fail closed. Do not run the lab bundle, cluster probe, renderer or test suite on production.

[Engineering Notes](https://munsik.github.io/engineering-notes/en/) · [Investigate a slow cluster](https://munsik.github.io/engineering-notes/en/operations/05-slow-cluster/) · [Tools](https://munsik.github.io/engineering-notes/en/tools/#disk)

## Start on the analyst workstation

For an existing export, start with `es_disk_offline.py`. Use `--peer 1` only after checking that the first node in this export has a comparable role and workload. Peer numbers can change between exports.

**If production permits no additional work, stay with existing evidence.** If you have no saved [Nodes Stats response](https://www.elastic.co/docs/api/elasticsearch/operation/operation-nodes-stats), use existing dashboards and stop. Do not make a fresh API request to fill gaps.

1. Put matching versions of `es_disk_offline.py` and `es_disk_report.py` in a private directory on an approved workstation. Use Python 3.8+ and the standard library. `-B` disables bytecode cache writes.
2. Use one previously exported JSON response body as `current.json`, up to 64 MiB per file. ZIP archives, console requests and concatenated responses are unsuitable. The `nodes` object must contain statistics keyed by node ID. Available percentage needs both `fs.total.total_in_bytes` and `fs.total.available_in_bytes`.
3. From that directory, inspect one file first. The default output is JSON on stdout. Check `coverage` and `failed_nodes` first. Restrict conclusions to responding nodes for `partial`. With `unknown`, completeness cannot be established.

```bash
python3 -B es_disk_offline.py current.json
```

### Practice without customer data

Use a separate empty practice directory with both Python files. Save this synthetic input as `current.json` away from real exports.

```json
{
  "_nodes": {"total": 2, "successful": 2, "failed": 0},
  "cluster_name": "demo",
  "nodes": {
    "a": {"fs": {"timestamp": 1700000000000, "total": {"total_in_bytes": 1000000, "available_in_bytes": 300000}}},
    "b": {"fs": {"timestamp": 1700000000000, "total": {"total_in_bytes": 1000000, "available_in_bytes": 120000}}, "thread_pool": {"write": {"queue": 0}}}
  }
}
```

```bash
python3 -B es_disk_offline.py current.json --peer 1
```

Expect `coverage=complete`, 30% available on node 1 and 12% on node 2. Node 2 has `available_pct_vs_peer` of -18 percentage points. Node 1 has `write_queue` of `null` (missing evidence), while node 2 has `0` (no queued work at that instant). This space difference alone cannot establish latency or disk failure.

### Compare with an earlier export

Use an older response as `previous.json`. When both files have the same `cluster_name` and matching `cluster_uuid` values, run this command.

```bash
python3 -B es_disk_offline.py current.json --baseline previous.json
```

If a UUID is absent, append `--confirm-same-cluster` only after verifying the source independently from collection records. If only the name matches, keep to single-file analysis. Confirmation cannot override conflicting UUIDs.

- A failed node or inconsistent counts within either response block comparison. Membership changes between exports are handled separately. `node_unmatched` marks a current ID without a prior match. `baseline_only_nodes` counts IDs found only in the older file.
- `available_change_bytes` requires matching node IDs, increasing `fs.timestamp` in milliseconds and unchanged total capacity. A drop from 50 GiB to 42 GiB gives -8 GiB. Same-size disk replacements and other writers are possible. Avoid attributing this delta to ES.
- `merge_current` and `write_queue` are point-in-time values. The operation and volume counters in `devices` are cumulative. They cannot establish current latency or ES-specific IOPS.

### HTML reports and existing guest records

**Workstation only.** Pick one line matching your inputs. Shell redirection with `>` can truncate an existing file even on failure. Use a fresh output name and open it only after exit 0. HTML defaults to Korean. Select English with `--lang en`.

```bash
python3 -B es_disk_offline.py current.json --peer 1 --html --lang en > nodes.html
python3 -B es_disk_offline.py --guest guest.txt --html --lang en > guest.html
python3 -B es_disk_offline.py current.json --guest guest.txt --html --lang en > review.html
```

Peer comparisons use ordinals starting at 1 in sorted node ID order within the current file. Choose similar roles and workloads. Choose a node with a comparable role and workload. Differences are percentage points of available space, active merge count and write queue depth.

Guest input accepts one previously captured complete passive-v2 stdout record up to 32 KiB. Never assume it matches a particular node or timestamp. Confidence describes the completeness of capacity or interval evidence. Complete capacity evidence ranks high. Limited coverage or manual identity confirmation caps confidence at medium. Partial evidence and missing device continuity lower confidence. Missing or incomparable data stays unknown. A single guest interval never ranks above medium.

### Compare two guest windows

Use two existing passive-v2 intervals on the workstation. Independently confirm the same guest and disk first. Both need timestamps, which can be missing on Bash before 4.2. Overlapping or reversed intervals, different platform hints or requested durations or changed device topology block comparison. Reused device numbers may go undetected.

```bash
python3 -B es_disk_offline.py --guest current.txt --guest-baseline before.txt --confirm-same-guest --html --lang en > comparison.html
```

Bars share a scale within each row. Deltas are current minus previous, in percentage points for percentages. No completions means N/A for that direction’s await. Check load and I/O mix before interpreting changes.

## Approval before Linux VM observation

**Stop if any prerequisite is uncertain.**

- Confirm customer approval for file placement, account, VM, scope and observation window. Use an ordinary account in the native Linux VM sharing the ES mount namespace, outside containers. If even minimal CPU or memory use is prohibited, skip execution.
- On the workstation, compare the proposed file with the approved copy. This example applies only to [reviewed revision a14c433](https://github.com/Munsik/es-disk-probe/blob/a14c433fb7390ff0af6900ba06f61930b0e45885/es_disk_collect.sh). On mismatch, hold deployment and check revision and line endings. Verify later revisions against their own approved copies. Never identify an unknown script by running `--help` on production.

```bash
python3 -B -c "import hashlib; print(hashlib.sha256(open('es_disk_collect.sh','rb').read()).hexdigest())"
```

SHA-256 (a14c433)  `bcdf2a7c82ed4729f860cbb8500a2411bceb2e58afc72d584030dc3cbb5c705c`

- Use Linux Bash 3.2+. No installation, sudo, chmod, credentials or ES connection is needed. Avoid `>`, `tee`, scheduled repetition and shell tracing on the node. Reserve `es_disk_bundle.sh` and `es_cluster_probe.sh` for isolated labs.
- The first `-p` limits Bash startup files and function imports from the environment. It grants no root access to an ordinary account. The second `-p` selects a data path. Omit `--hci` unless the operator confirms HCI.

### Choose one approved observation

B and C use independently verified values for `ES_DATA_PATH` (canonical absolute path) or `BLOCK_ID` (numeric major:minor). The shell stops on empty values. Verify even pre-existing values. Device mode skips path checks, so avoid using it to bypass mount errors.

A. Observe guest-wide memory and pressure once.

```bash
/bin/bash -p es_disk_collect.sh --hci
```

B. Read cumulative counters once for the device mapped to a path.

```bash
/bin/bash -p es_disk_collect.sh --hci -p "${ES_DATA_PATH:?verify ES_DATA_PATH}"
```

C. Sample one approved device twice, ten seconds apart.

```bash
/bin/bash -p es_disk_collect.sh --hci --device "${BLOCK_ID:?verify BLOCK_ID}" --interval 10
```

- No target gives guest-wide pressure, available memory, dirty pages, writeback, swap and platform hints. Missing PSI is unknown.
- Path mode uses awk for lexical longest-prefix matching in the current mount namespace. Use a canonical absolute path with no symlinks. It never opens the supplied path or checks ownership or existence. Supported filesystems are ext2/3/4, XFS and F2FS. Confirm a real root deployment before using `-p /`.
- Device mode uses a numeric Linux major:minor. The topology display follows up to eight block layers with depth limited to four. Do not sum parent, partition and device-mapper statistics.
- An explicit interval takes two samples 5-60 seconds apart using sleep and awk. A single snapshot cannot establish latency. No completed operations means unknown await. Interval means cannot establish p95.
- The passive script reads kernel metadata. It never opens raw disks, scans processes, reads application files, runs hardware commands, contacts ES, connects to the network, modifies settings, writes temporary files or generates reports. Any execution consumes some CPU and memory. Program loading, access times and audit logs may have side effects.

Path observations recheck mount ID, major:minor and filesystem. Interval mode also compares block relationships and available disk sequences. It stops with exit 4 on observed changes, topology limits or elapsed time outside the requested interval minus 0.021 seconds to 120% plus 0.021 seconds. Transient changes reversed between samples can go undetected. Where exposed, SCSI host metadata distinguishes PVSCSI and VirtIO SCSI. NVMe alone cannot prove physical media.

### Check completion and handle evidence

1. Immediately run `printf 'exit=%s\n' "$?"` in the same shell. **Require exit 0 and the matching final marker.** Output starts with `profile=passive-v2`. The final line ends with A `complete=guest`, B `complete=snapshot` or C `complete=interval`. Discard interrupted or failed output even if it contains numbers. Avoid retries and privilege escalation.
2. Only when transfer is authorized, use the existing terminal client to preserve one ASCII stdout record on the workstation. Exclude prompts, commands, stderr, exit status and visual line wrapping. Never reconstruct missing lines.
3. Record the VM and disk mapping, time and zone, revision, exit status and a redacted error separately. ES `fs_timestamp_ms` uses milliseconds. Guest `sample_epoch_s` uses seconds. A combined report does not automatically establish a match.
4. Raw JSON may expose names, paths and IPs. Even a report can reveal timing, topology or capacity. Follow customer retention and disposal rules. Keep exports and reports out of public issues.

### Cost and interpretation

In the [post-merge CI run](https://github.com/Munsik/es-disk-probe/actions/runs/49742214896) on Ubuntu 22.04 and 24.04, peak RSS ranged from 3,584 to 3,676 KiB by default and 3,840 to 3,992 KiB for a five-second interval. The observed `fs_output=0` cannot guarantee zero side effects or a resource ceiling elsewhere.

For example, 200 completed reads and an 800 ms increase in read time over ten seconds give `read_iops=20` and `read_await_ms=4`. With no completed writes, `write_await_ms=unknown`. The `psi_io_some_avg10_pct` moving average describes time with at least one task stalled on I/O over a ten-second horizon. Its window may differ from your interval.

| Message | Action |
|---|---|
| Workstation `E_INPUT` or exit 2 | Check format, limits, time order and confirmations. Discard failed HTML output. |
| `E_ROOT_FALLBACK`, `E_MOUNT`, `E_FILESYSTEM` | Verify existing mount records and the real data path. Avoid substituting root or guessing another device. |
| `E_REMOUNT`, `E_REPLACED`, `E_TOPOLOGY`, `E_DELTA` | Discard the interval. Review changes and scheduling delays during the same window. |
| `continuity=diskseq_unavailable` or `topology=limited` | Device continuity or mapping is uncertain. Replacement remains possible. |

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
