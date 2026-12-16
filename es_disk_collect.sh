#!/bin/bash -p
# Production entry point. Linux, Bash 3.2+. No temporary files, heredocs,
# process scans, raw disk opens, filesystem probes, network or privilege changes.
if [ -z "${BASH_VERSION:-}" ]; then
    printf '%s\n' 'E_SHELL: use /bin/bash -p es_disk_collect.sh' >&2
    exit 2
fi
export LC_ALL=C
unset BASH_ENV ENV CDPATH GLOBIGNORE
PATH=/usr/bin:/bin
export PATH
fail() { printf '%s\n' "$2" >&2; exit "$1"; }
help() {
    printf '%s\n' 'Passive Linux guest observation | stdout only' \
      '  /bin/bash -p es_disk_collect.sh [--hci] [-p /canonical/data/path | --device MAJOR:MINOR] [--interval 5..60]' \
      'No target: guest-wide signals only. Default: ONE snapshot. No latency verdict.' \
      'Use the guest mount namespace. No ES access. A path is matched lexically and never opened.' \
      'Exit 0 observed, 2 invalid arguments, 3 missing/ambiguous target, 4 missing or unstable counters.'
}
path= device= interval=0 context=unspecified
while (($#)); do
    case $1 in
        -h|--help) help; exit 0 ;;
        --hci) context=hci_declared; shift ;;
        -p|--device)
            [[ $# -ge 2 && -z $path && -z $device ]] || fail 2 'E_TARGET: supply one path or major:minor'
            if [[ $1 == -p ]]; then
                path=$2
                [[ $path == /* && ${#path} -le 4096 && $path != *[[:cntrl:]]* && $path != *\\* &&
                   $path != *//* && $path/ != */../* && $path/ != */./* ]] ||
                    fail 2 'E_PATH: use a canonical absolute path, no dot segments or escapes'
                [[ $path == / ]] || path=${path%/}
            else
                device=$2
                [[ $device =~ ^[0-9]{1,7}:[0-9]{1,7}$ ]] || fail 2 'E_DEVICE: expected numeric major:minor'
            fi
            shift 2 ;;
        --interval)
            [[ ${2:-} =~ ^([5-9]|[1-5][0-9]|60)$ && $interval == 0 ]] ||
                fail 2 'E_INTERVAL: specify 5..60 seconds once'
            interval=$2; shift 2 ;;
        *) fail 2 'E_OPTION: legacy options disabled. See --help. No bundle is created.' ;;
    esac
done
[[ -r /proc/uptime && -r /proc/stat ]] || fail 4 'E_PROC: Linux procfs unavailable or restricted'
awk_bin=/usr/bin/awk
[[ -x $awk_bin ]] || awk_bin=/bin/awk
if [[ -n $path || $interval != 0 ]]; then
    [[ -x $awk_bin ]] || fail 4 'E_AWK: use a single snapshot with --device or no target'
fi
if [[ $interval != 0 && ! -x /bin/sleep ]]; then
    fail 4 'E_SLEEP: omit --interval'
fi

# Match only mount metadata. Do not resolve symlinks or stat the user's path,
# which could trigger autofs. Never silently substitute the root device.
resolve_mount() {
    [[ -r /proc/self/mountinfo ]] || fail 3 'E_MOUNTS: use --device if the mount table is unavailable'
    mount_key=$(TARGET="$path" "$awk_bin" '
      BEGIN { p=ENVIRON["TARGET"] }
      NR>1024 || length($0)>16384 || NF<10 { invalid=1; exit }
      {
        m=$5; gsub(/\\040/," ",m)
        if (m!=p && index(p,(m=="/"?"/":m "/"))!=1) next
        if (length(m)==depth) ambiguous=1
        if (length(m)>depth) {
          depth=length(m); mid=$1; dev=$3; mount=m; ambiguous=0; fs=""
          for (i=7;i<NF;i++) if ($i=="-") { fs=$(i+1); break }
        }
      }
      END {
        if (invalid || ambiguous || !depth) exit 3
        if (mount=="/" && p!="/") exit 5
        if (fs !~ /^(ext[234]|xfs|f2fs)$/) exit 6
        print dev "|" mid "|" fs
      }' < /proc/self/mountinfo)
    case $? in
        0) ;;
        5) fail 3 'E_ROOT_FALLBACK: verify mount. Use -p / only if data really lives on root' ;;
        6) fail 3 'E_FILESYSTEM: remote, overlay or unsupported filesystem. No block attribution' ;;
        *) fail 3 'E_MOUNT: ambiguous, restricted or oversized mount table. Verify and use --device' ;;
    esac
    device=${mount_key%%|*}
    [[ $device =~ ^[0-9]{1,7}:[0-9]{1,7}$ ]] || fail 3 'E_MOUNT_ID: invalid device number'
}
if [[ -n $path ]]; then
    resolve_mount
    initial_mount=$mount_key
fi
if [[ $interval != 0 && -z $device ]]; then
    fail 2 'E_TARGET: interval requires -p or --device'
fi

# Emit only allowlisted categories. Do not report DMI strings, WWNs,
# serial numbers, hostnames, mount paths or process metadata.
vendor= product= hint=unknown
[[ -r /sys/class/dmi/id/sys_vendor ]] && IFS= read -r vendor < /sys/class/dmi/id/sys_vendor
[[ -r /sys/class/dmi/id/product_name ]] && IFS= read -r product < /sys/class/dmi/id/product_name
case "$vendor $product" in
    *VMware*) hint=vmware ;;
    *Nutanix*|*AHV*) hint=nutanix ;;
    *Microsoft*Virtual*Machine*) hint=hyperv ;;
    *KVM*|*QEMU*|*OpenStack*) hint=kvm_family ;;
    *Xen*|*HVM\ domU*) hint=xen ;;
    *Amazon*EC2*|*Google*Compute*) hint=cloud ;;
esac
printf 'profile=passive-v2 scope=guest context=%s platform_hint=%s backend=unverified interval_s=%s\n' "$context" "$hint" "$interval"
printf '%s\n' 'boundary=guest_only host_checks=cpu_ready,datastore_latency,policy_throttling,rebuilds,network'
# Memory pressure and dirty pages help separate guest writeback from a host lead.
if [[ -r /proc/meminfo ]]; then
    lines=0
    while read -r key value unit rest; do
        lines=$((lines+1))
        ((lines<=64)) || break
        [[ $unit == kB && $value =~ ^[0-9]+$ ]] || continue
        case "$key" in
            MemAvailable:|Dirty:|Writeback:|SwapTotal:|SwapFree:)
                printf 'guest_%s_KiB=%s\n' "${key%:}" "$value" ;;
        esac
    done < /proc/meminfo
fi
for kind in io cpu memory; do
    file=/proc/pressure/$kind
    pressure=unknown
    if [[ -r $file ]] && read -r key avg rest < "$file" &&
        [[ $key == some && $avg =~ ^avg10=[0-9]+[.][0-9]+$ ]]; then
        pressure=${avg#avg10=}
    fi
    printf 'psi_%s_some_avg10_pct=%s\n' "$kind" "$pressure"
done
if [[ -z $device ]]; then
    printf '%s\n' 'scope=guest_only disk=unselected next=specify_-p_or_--device complete=guest'
    exit 0
fi

# Follow known block relationships only. Each row is a distinct accounting
# layer. Never sum device-mapper, partition and parent counters.
# Build a bounded, private snapshot of block relationships. Include every
# edge even when several paths share the same parent. No serials are emitted.
scan_tree() {
    seen=' '; nodes=0; limited=0; signature=; missing_seq=0
    topology "$device" none 0
    if ((limited)); then
        printf 'topology=limited\n'
        [[ $interval == 0 ]] || fail 4 'E_TOPOLOGY: incomplete device tree'
    fi
}
topology() {
    local id=$1 parent=$2 depth=$3 dir name key value entry child class q
    local seq=unknown driver=unknown
    [[ $id =~ ^[0-9]{1,7}:[0-9]{1,7}$ ]] || fail 4 'E_TOPOLOGY: invalid device'
    signature="$signature|$parent>$id"
    [[ $seen != *" $id "* ]] || return 0
    seen="$seen$id "
    nodes=$((nodes+1))
    dir=/sys/dev/block/$id
    [[ -d $dir ]] || fail 4 'E_TOPOLOGY: missing device'
    if [[ -r $dir/diskseq ]]; then
        read -r seq < "$dir/diskseq" && [[ $seq =~ ^[0-9]+$ ]] || fail 4 'E_DISKSEQ: invalid layer sequence'
    else
        missing_seq=1
    fi
    name=unknown; class=other; q=unknown
    if [[ -r $dir/uevent ]]; then
        while IFS='=' read -r key value; do
            if [[ $key == DEVNAME && $value =~ ^(sd|vd|xvd|nvme|dm-|md|hd|rbd)[a-z0-9-]+$ ]]; then
                name=$value; break
            fi
        done < "$dir/uevent"
    fi
    case $name in
        dm-*) class=device_mapper ;; vd*) class=virtio ;; xvd*) class=xen ;;
        sd*) class=scsi ;; nvme*) class=nvme ;; md*) class=md ;; rbd*) class=rbd ;;
    esac
    if [[ -r $dir/queue/nr_requests ]] && read -r value < "$dir/queue/nr_requests" &&
        [[ $value =~ ^[0-9]+$ ]]; then q=$value; fi
    # Linux SCSI target -> host. Read only the bound driver name.
    if [[ $class == scsi && ! -e $dir/partition ]]; then
        for entry in "$dir"/device/../../scsi_host/host*/proc_name; do
            [[ -r $entry ]] && read -r value < "$entry" || continue
            case "$value" in
                vmw_pvscsi|pvscsi|virtio_scsi|storvsc_host) driver=$value ;;
            esac
            break
        done
    fi
    signature="$signature:$seq:$name:$driver"
    if [[ $phase == initial ]]; then
        printf 'layer=%s parent=%s name=%s interface=%s nr_requests=%s driver=%s\n' "$id" "$parent" "$name" "$class" "$q" "$driver"
    fi
    if ((depth>=4 || nodes>=8)); then limited=1; return; fi
    if [[ -e $dir/partition ]]; then
        [[ -r $dir/../dev ]] && read -r child < "$dir/../dev" || fail 4 'E_TOPOLOGY: partition parent unavailable'
        topology "$child" "$id" "$((depth+1))"
    fi
    if [[ $class == device_mapper && ( ! -r $dir/slaves || ! -x $dir/slaves ) ]]; then
        limited=1
        return
    fi
    for entry in "$dir"/slaves/*/dev; do
        if ((nodes>=8)); then limited=1; break; fi
        [[ -e $entry ]] || continue
        [[ -r $entry ]] && read -r child < "$entry" || fail 4 'E_TOPOLOGY: dependency unavailable'
        topology "$child" "$id" "$((depth+1))"
    done
    return 0
}

dir=/sys/dev/block/$device
[[ -d $dir ]] || fail 3 'E_DEVICE_MISSING: block device absent or sysfs hidden'
phase=initial
scan_tree
initial_signature=$signature

sample() {
    local up unused seq=unknown n
    local -a stat cpu
    if (( BASH_VERSINFO[0]>4 || (BASH_VERSINFO[0]==4 && BASH_VERSINFO[1]>=2) )); then
        TZ=UTC0 printf 'sample_epoch_s=%(%s)T\n' -1
    fi
    read -r up unused < /proc/uptime && [[ $up =~ ^[0-9]+[.][0-9]+$ ]] ||
        fail 4 'E_CLOCK: missing monotonic uptime'
    if [[ -r $dir/diskseq ]]; then
        read -r seq < "$dir/diskseq" && [[ $seq =~ ^[0-9]+$ ]] || fail 4 'E_DISKSEQ: device changed'
    fi
    [[ -r $dir/stat ]] && read -ra stat < "$dir/stat" && (( ${#stat[@]} >= 11 )) ||
        fail 4 'E_COUNTERS: missing, restricted or short block stat'
    for n in "${stat[@]:0:11}"; do
        [[ $n =~ ^[0-9]{1,20}$ ]] || fail 4 'E_COUNTERS: invalid block stat'
    done
    cpu_line=unknown
    if read -ra cpu < /proc/stat && [[ ${cpu[0]} == cpu && ${#cpu[@]} -ge 9 ]]; then
        cpu_line="${cpu[*]:1:8}"
        [[ $cpu_line =~ ^[0-9]+([[:space:]][0-9]+){7}$ ]] || cpu_line=unknown
    fi
    identity=$seq
    counters="$up ${stat[*]:0:11}"
    printf 'sample=%s target=%s read_ios=%s read_ms=%s write_ios=%s write_ms=%s inflight=%s busy_ms=%s weighted_ms=%s\n' \
        "$1" "$device" "${stat[0]}" "${stat[3]}" "${stat[4]}" "${stat[7]}" "${stat[8]}" "${stat[9]}" "${stat[10]}"
}
sample 1
if [[ $interval == 0 ]]; then
    printf '%s\n' 'latency=unknown reason=single_snapshot counters=cumulative complete=snapshot'
    exit 0
fi
first=$counters; first_cpu=$cpu_line; first_id=$identity
/bin/sleep "$interval" || fail 4 'E_SLEEP: interrupted'
sample 2
if [[ -n $path ]]; then
    # Re-resolve after the final sample. Disappearance is a continuity failure.
    current_mount=$(resolve_mount && printf '%s' "$mount_key") ||
        fail 4 'E_REMOUNT: target unavailable'
    [[ $initial_mount == "$current_mount" ]] || fail 4 'E_REMOUNT: target mount changed'
fi
phase=verify
scan_tree
[[ $initial_signature == "$signature" ]] || fail 4 'E_TOPOLOGY: device mapping changed'
[[ $first_id == "$identity" ]] || fail 4 'E_REPLACED: disk sequence changed'
[[ $identity != unknown && $missing_seq == 0 ]] || printf 'continuity=diskseq_unavailable\n'
# Field 9 is a gauge. Fields 1..8 and 10..11 are cumulative counters.
# Avoid a shell pipeline or temporary files. awk reads no input in BEGIN.
"$awk_bin" -v expected="$interval" -v a="$first" -v b="$counters" -v ca="$first_cpu" -v cb="$cpu_line" '
  function avg(ms,count) { return count ? sprintf("%.3f",ms/count) : "unknown" }
  BEGIN {
    split(a,x); split(b,y); dt=y[1]-x[1]
    # Permit two uptime ticks of rounding and at most 20% scheduling delay.
    if (dt<expected-0.021 || dt>expected*1.2+0.021) {
      print "E_CLOCK: elapsed time outside sampling tolerance"; exit 4
    }
    for (i=2;i<=12;i++) {
      if (i==10) continue
      d[i]=y[i]-x[i]
      if (d[i]<0 || x[i]>9007199254740991 || y[i]>9007199254740991) {
        print "E_RESET: counter reset, wrap or precision loss"; exit 4
      }
    }
    printf "elapsed_s=%.2f read_iops=%.2f write_iops=%.2f read_await_ms=%s write_await_ms=%s\n",dt,d[2]/dt,d[6]/dt,avg(d[5],d[2]),avg(d[9],d[6])
    printf "read_MiB_s=%.3f write_MiB_s=%.3f avg_queue=%.3f busy_pct=%.2f\n",d[4]/2048/dt,d[8]/2048/dt,d[12]/1000/dt,d[11]/10/dt
    if (split(ca,u)==8 && split(cb,v)==8) {
      for(i=1;i<=8;i++) { if(v[i]-u[i]<0) invalid=1; total+=v[i]-u[i] }
    }
    if(total>0 && !invalid) printf "guest_steal_pct=%.2f guest_iowait_pct=%.2f\n",100*(v[8]-u[8])/total,100*(v[5]-u[5])/total
    else print "guest_steal_pct=unknown guest_iowait_pct=unknown"
    if (!d[2] && !d[6]) print "evidence=no_completed_reads_or_writes"
    print "attribution=unknown scope=guest_block_device complete=interval"
    exit 0
  }' || fail 4 'E_DELTA: no reliable interval result'
