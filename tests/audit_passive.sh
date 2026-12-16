#!/bin/bash
# CI runner only. The tracer, never the collector, writes the audit log.
set -euo pipefail
cd "$(dirname "$0")/.."
trace=$RUNNER_TEMP/passive.trace
check() {
  strace -qq -f -s 256 -o "$trace" -e trace=%file,%network,write,writev,pwrite64,ioctl,fsync,fdatasync,io_submit,io_uring_setup,kill,setpriority,ioprio_set,mount,umount2 \
    /bin/bash -p es_disk_collect.sh "$@"
  if grep -E 'O_(WRONLY|RDWR|CREAT|TRUNC|APPEND|TMPFILE)| (socket|connect|sendto|sendmsg|rename[a-z0-9]*|unlinkat|unlink|rmdir|linkat|link|symlink|chmod|chown|truncate|mkdirat|mkdir|mknod|utimensat|pwrite64|fsync|fdatasync|io_submit|io_uring_setup|kill|setpriority|ioprio_set|mount|umount2)\(| writev?\(([03-9]|[0-9]{2,}),' "$trace"; then
    exit 1
  fi
  if grep ' execve(' "$trace" | grep -Ev 'execve\("/(usr/)?bin/(bash|awk|sleep)"'; then exit 1; fi
}
check
for dev in /sys/dev/block/*; do
  if [[ -r "$dev/stat" ]]; then
    check --device "${dev##*/}" --hci --interval 5
    exit 0
  fi
done
echo 'No visible Linux block stats on runner' >&2
exit 1
