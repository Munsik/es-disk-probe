**English** · [한국어](README.ko.md)

# es-disk-probe

Find out whether a slow Elasticsearch node is waiting on its disk, and who should look next: the Elasticsearch, VM or storage team. The tools read data you already have or take a short reading on the node. They install nothing and change no settings.

## Choose a tool

| Where you can work | Tool | What you get |
|---|---|---|
| Your own PC, with a saved Nodes Stats JSON | `es_disk_offline.py` | Free space, active merges and write queue per node, compared with another node or an earlier file. JSON or HTML |
| A Linux VM running Elasticsearch, with approval for a short check | `es_disk_collect.sh` | I/O pressure, memory and disk counters from the guest OS, printed to the terminal. No files are written |
| An isolated lab | [`es_disk_bundle.sh`, `es_cluster_probe.sh`](BUNDLE.md) | A full diagnostic bundle with a report. Do not run these in production |

If nothing may run on the production node, use the first row only.

**Get the tools from the `main` branch**, with `git clone` or **Code > Download ZIP**. The files under [Releases](https://github.com/Munsik/es-disk-probe/releases) (v0.11.1 and earlier) hold the previous `es_disk_collect.sh`, which has the same name but writes files and takes different options. See the [changelog](CHANGELOG.md).

## Analyze a saved file on your PC

You need Python 3.8 or later. Keep `es_disk_offline.py` and `es_disk_report.py` in the same folder. The input is one [Nodes Stats](https://www.elastic.co/docs/api/elasticsearch/operation/operation-nodes-stats) response body saved as JSON, up to 64 MiB. ZIP files and several responses joined together are not accepted.

```bash
python3 -B es_disk_offline.py current.json
```

Read `coverage` first. `complete` means every node responded, `partial` means some did not, and `unknown` means the file does not say.

### Try it with sample data

Save this as `current.json` in an empty folder with the two Python files.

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

Node 1 has 30% free space and node 2 has 12%, so node 2 shows `available_pct_vs_peer` of -18. `write_queue` is `null` for node 1 because the file has no value, and `0` for node 2 because nothing was waiting.

### Compare and report

| To do this | Add |
|---|---|
| Compare every node with one node | `--peer 1` |
| Compare with an earlier file from the same cluster | `--baseline previous.json` |
| Add a saved record from `es_disk_collect.sh` | `--guest guest.txt` |
| Compare two guest records from the same VM and disk | `--guest current.txt --guest-baseline before.txt --confirm-same-guest` |
| Write an HTML report | `--html > report.html` |

- Peer numbers follow the sorted node IDs in the current file, starting at 1. Pick a node with a similar role and load, and check the number again for each file.
- With `--baseline`, both files need the same `cluster_name` and `cluster_uuid`. If a UUID is missing and you know both files come from the same cluster, add `--confirm-same-cluster`. Different UUIDs are always rejected.
- `available_change_bytes` is the change in free space on the same node. Other processes also write to the disk, so do not read it as data written by Elasticsearch.
- `merge_current` and `write_queue` are values at that moment. The counters under `devices` are cumulative, so one file cannot show current latency.
- `--guest` takes one complete record of up to 32 KiB. To use `--guest-baseline`, both records need an interval and a timestamp, which requires Bash 4.2 or later on the VM.
- The HTML report follows your PC's language. Set it with `--lang ko` or `--lang en`. Open the file only if the command ended with exit code 0.

`confidence` in the output tells you how complete the input was. It is not a health score.

## Take a reading on a Linux VM

Run it on the VM itself, not inside a container, with an ordinary account. It needs Bash 3.2 or later and does not use sudo, a password or a connection to Elasticsearch. Get approval for the VM, the account and the time first.

Check on your PC that the file you are about to copy is the reviewed one.

```bash
python3 -B -c "import hashlib; print(hashlib.sha256(open('es_disk_collect.sh','rb').read()).hexdigest())"
```

SHA-256 of [revision a14c433](https://github.com/Munsik/es-disk-probe/blob/a14c433fb7390ff0af6900ba06f61930b0e45885/es_disk_collect.sh): `bcdf2a7c82ed4729f860cbb8500a2411bceb2e58afc72d584030dc3cbb5c705c`

Then run one of these on the VM.

```bash
# A. Memory, swap and I/O pressure of the whole VM
/bin/bash -p es_disk_collect.sh

# B. Counters of the disk that holds a path
/bin/bash -p es_disk_collect.sh -p "${ES_DATA_PATH:?set ES_DATA_PATH}"

# C. IOPS, latency and queue of one disk over 10 seconds
/bin/bash -p es_disk_collect.sh --device "${BLOCK_ID:?set BLOCK_ID}" --interval 10
```

- Only C shows latency. A and B read once. `--interval` accepts 5 to 60 seconds and also works with `-p`.
- `ES_DATA_PATH` is the real absolute path in `path.data`, without symlinks. `BLOCK_ID` is the device number, such as `8:16`, from `lsblk`.
- Supported filesystems are ext2/3/4, XFS and F2FS. For LVM and partitions, up to eight related devices are listed. Do not add their numbers together.
- Add `--hci` if the VM runs on hyperconverged infrastructure. It only labels the output.
- The `-p` right after `/bin/bash` keeps Bash from loading startup files. It does not raise privileges.

Check the exit code right away with `printf 'exit=%s\n' "$?"`. Use the output only if the code is 0 and the last line ends with `complete=guest` (A), `complete=snapshot` (B) or `complete=interval` (C).

To analyze it on your PC, save the output from `profile=passive-v2` to that last line as text and pass it with `--guest`. Leave out the prompt and the command, and do not redirect to a file on the VM.

The script reads kernel statistics only. It does not open data files or raw disks, scan processes or use the network. In [CI on Ubuntu 22.04 and 24.04](https://github.com/Munsik/es-disk-probe/actions/runs/49742214896), it used 3,584 to 3,676 KiB of memory for one reading and 3,840 to 3,992 KiB for a five-second interval.

## Read the numbers

If 200 reads complete in 10 seconds and the total read time grows by 800 ms, you get `read_iops=20` and `read_await_ms=4`. With no completed writes, `write_await_ms` is `unknown`. These are averages, not p95. `psi_io_some_avg10_pct` is the share of the last 10 seconds in which at least one task was waiting for I/O.

A guest OS cannot see the physical disk. When these values rise, check the same time window with the team in charge.

| In the guest | Check on the host or storage side |
|---|---|
| Await and average queue rise together | Virtual disk and datastore latency, IOPS limits, backend queues |
| Several VMs slow down together | Shared host, storage rebuild or resync, network congestion, load from other VMs |
| Steal or CPU pressure | CPU ready and overcommit. Zero steal does not rule out contention |
| Dirty pages, writeback and memory pressure | Ballooning, swap, memory reclaim and Elasticsearch merges |
| High `busy_pct` | Latency on the same disk. Busy time alone does not mean the disk is full |

For the Elasticsearch side, see [Investigate a slow cluster](https://munsik.github.io/engineering-notes/en/operations/05-slow-cluster/).

## If it stops with an error

| Exit code | Meaning | What to do |
|---|---|---|
| 2 | Wrong option or input file | Check `--help` on your PC. For JSON, check the size, the format and the order of the two files |
| 3 | The disk could not be identified | Check the mount and the real data path. The device may be hidden, or the filesystem unsupported |
| 4 | A counter was missing or changed during the reading | Discard the output and check what changed at that time |

- `E_ROOT_FALLBACK`: the path resolves to the root filesystem. Use `-p /` only if the data really is there.
- `E_MOUNT`, `E_FILESYSTEM`: the mount is missing, duplicated or unsupported. NFS and overlay are not supported.
- `E_REMOUNT`, `E_REPLACED`, `E_TOPOLOGY`, `E_DELTA`: the disk changed or the interval ran too long or too short.
- `continuity=diskseq_unavailable`: the kernel does not report disk replacement, so rule it out yourself.

The JSON and the reports can contain node names, paths, times and capacity. Do not attach them to a public issue.

## More

[Engineering Notes](https://munsik.github.io/engineering-notes/en/) · [Lab bundle](BUNDLE.md) · [Thresholds](GUARDLINE.md) · [Changelog](CHANGELOG.md) · [Elasticsearch path settings](https://www.elastic.co/docs/reference/elasticsearch/configuration-reference/path) · [Linux I/O statistics](https://docs.kernel.org/admin-guide/iostats.html) · [PSI](https://docs.kernel.org/accounting/psi.html)

This is a personal project, not an official Elastic product. [MIT License](LICENSE)
