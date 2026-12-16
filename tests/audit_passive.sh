#!/bin/bash
# CI runner only. The tracer, never the collector, writes the audit log.
set -euo pipefail
cd "$(dirname "$0")/.."
trace=$RUNNER_TEMP/passive.trace
check() {
  strace -qq -f -s 256 -o "$trace" -e trace=%file,%network,write,writev,pwrite64,ioctl,fsync,fdatasync,io_submit,io_uring_setup,kill,setpriority,ioprio_set,mount,umount2 \
    /bin/bash -p es_disk_collect.sh "$@"
  # Noninteractive Bash probes its controlling terminal before running the script.
  # awk may also open the null sink. Keep every write syscall in scope.
  # No writable regular files, raw devices or sockets are allowed.
  grep -Fv -e 'openat(AT_FDCWD, "/dev/null", O_RDWR) =' -e 'openat(AT_FDCWD, "/dev/tty", O_RDWR|O_NONBLOCK) = -1 ENXIO' "$trace" > "$trace.checked"
  if grep -E 'O_(WRONLY|RDWR|CREAT|TRUNC|APPEND|TMPFILE)| (socket|connect|sendto|sendmsg|rename[a-z0-9]*|unlinkat|unlink|rmdir|linkat|link|symlink|chmod|chown|truncate|mkdirat|mkdir|mknod|utimensat|pwrite64|fsync|fdatasync|io_submit|io_uring_setup|kill|setpriority|ioprio_set|mount|umount2)\(| writev?\(([03-9]|[0-9]{2,}),' "$trace.checked"; then
    exit 1
  fi
  if grep ' execve(' "$trace" | grep -Ev 'execve\("/(usr/)?bin/(bash|awk|sleep)"'; then exit 1; fi
}
check
/usr/bin/time -f 'cost: default cpu_user=%U cpu_system=%S max_rss_KiB=%M fs_output=%O' /bin/bash -p es_disk_collect.sh
if awk '$5=="/" && / - (ext4|xfs) / {ok=1} END { exit !ok }' /proc/self/mountinfo; then check -p / --interval 5; fi
for dev in /sys/dev/block/*; do
  if [[ -r "$dev/stat" ]]; then
    check --device "${dev##*/}" --hci --interval 5
    /usr/bin/time -f 'cost: interval cpu_user=%U cpu_system=%S max_rss_KiB=%M fs_output=%O' /bin/bash -p es_disk_collect.sh --device "${dev##*/}" --hci --interval 5
    # Only the CI harness captures stdout. No production output path exists.
    /bin/bash -p es_disk_collect.sh --device "${dev##*/}" --hci --interval 5 > "$RUNNER_TEMP/observed.txt"
    python3 -B es_disk_offline.py --guest "$RUNNER_TEMP/observed.txt" --html > "$RUNNER_TEMP/report.html"
    grep -q 'Linux VM' "$RUNNER_TEMP/report.html"
    exit 0
  fi
done
echo 'No visible Linux block stats on runner' >&2
exit 1
