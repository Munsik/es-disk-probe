"""Offline, self-contained presentation of already collected observations."""
from html import escape
import re

METRICS = (
    "psi_io_some_avg10_pct", "psi_cpu_some_avg10_pct", "psi_memory_some_avg10_pct",
    "guest_MemAvailable_KiB", "guest_Dirty_KiB", "guest_Writeback_KiB",
    "guest_SwapTotal_KiB", "guest_SwapFree_KiB", "guest_steal_pct", "guest_iowait_pct",
    "elapsed_s", "read_iops", "write_iops", "read_await_ms", "write_await_ms",
    "avg_queue", "busy_pct", "read_MiB_s", "write_MiB_s",
)
LAYER = ("layer", "parent", "name", "interface", "nr_requests", "driver")


def read_guest(path):
    if not path.is_file():
        raise ValueError("Expected a saved passive-v2 observation")
    with path.open("rb") as stream:
        raw = stream.read(32769)
    if len(raw)>32768:
        raise ValueError("Guest output exceeds 32 KiB")
    lines = raw.decode("ascii").strip().splitlines()
    if not lines or not lines[0].startswith("profile=passive-v2 "):
        raise ValueError("Expected passive-v2 output")
    fields, layers, samples, times = {}, [], [], []
    for line in lines:
        parts = line.split()
        if not parts or not all(re.fullmatch(r"[A-Za-z_0-9]+=[A-Za-z0-9_.,:-]{1,120}", p) for p in parts):
            raise ValueError("Malformed or interrupted observation")
        record = dict(p.split("=", 1) for p in parts)
        if len(parts) != len(record):
            raise ValueError("Repeated field")
        if "sample_epoch_s" in record:
            if not record["sample_epoch_s"].isdigit():
                raise ValueError("Invalid timestamp")
            times.append(int(record["sample_epoch_s"]))
        elif "sample" in record:
            samples.append(record)
        elif "layer" in record:
            if not all(k in record for k in LAYER) or len(layers)>=8:
                raise ValueError("Invalid block topology")
            seen = {layer["layer"] for layer in layers}
            if (not re.fullmatch(r"[0-9]{1,7}:[0-9]{1,7}",record["layer"])
                    or record["layer"] in seen
                    or (record["parent"] not in seen if seen else record["parent"]!="none")
                    or not re.fullmatch(r"unknown|(?:sd|vd|xvd|nvme|dm-|md|hd|rbd)[a-z0-9-]+",record["name"])
                    or record["interface"] not in ("other","device_mapper","virtio","xen","scsi","nvme","md","rbd")
                    or record["driver"] not in ("unknown","vmw_pvscsi","pvscsi","virtio_scsi","storvsc_host")
                    or not re.fullmatch(r"unknown|[0-9]+",record["nr_requests"])):
                raise ValueError("Inconsistent block topology")
            layers.append({k:record[k] for k in LAYER})
        else:
            if (fields.keys() & record.keys()) - {"scope"}:
                raise ValueError("Multiple runs in one input")
            fields.update(record)
    mode = fields.get("complete")
    if (mode not in ("guest","snapshot","interval") or not lines[-1].endswith("complete="+mode)
            or fields.get("backend") != "unverified"):
        raise ValueError("Incomplete observation")
    count = {"guest":0,"snapshot":1,"interval":2}[mode]
    if len(samples)!=count or bool(count)!=bool(layers) or (times and len(times)!=count):
        raise ValueError("Incomplete samples")
    if (fields.get("continuity") not in (None,"diskseq_unavailable")
            or fields.get("topology") not in (None,"limited")
            or any(key not in fields for key in METRICS[:3])):
        raise ValueError("Missing guest context")
    for i,sample in enumerate(samples,1):
        counters = ("read_ios","write_ios","read_ms","write_ms","busy_ms","inflight","weighted_ms")
        if (sample.get("sample")!=str(i) or sample.get("target")!=layers[0]["layer"]
                or any(not sample.get(key,"").isdigit() for key in counters)):
            raise ValueError("Mismatched target")
    metrics = {}
    for key in METRICS:
        value = fields.get(key,"unknown")
        if value=="unknown":
            metrics[key] = None
        elif re.fullmatch(r"[0-9]{1,20}(?:[.][0-9]{1,6})?",value):
            metrics[key] = float(value)
        else:
            raise ValueError("Malformed metric")
    interval = int(fields.get("interval_s","-1"))
    if mode=="interval":
        if (not 5<=interval<=60 or metrics["elapsed_s"] is None
                or not interval-.021<=metrics["elapsed_s"]<=interval*1.2+.021
                or any(metrics[k] is None for k in ("read_iops","write_iops","avg_queue","busy_pct"))
                or fields.get("topology")=="limited"):
            raise ValueError("Unreliable interval")
    elif interval!=0 or any(metrics[k] is not None for k in METRICS[10:]):
        raise ValueError("Unexpected interval metrics")
    if mode=="interval":
        for direction in ("read","write"):
            ios, ms = direction+"_ios", direction+"_ms"
            done = int(samples[1][ios])-int(samples[0][ios])
            elapsed = int(samples[1][ms])-int(samples[0][ms])
            await_ms = metrics[direction+"_await_ms"]
            if (done<0 or elapsed<0 or (done==0)!=(await_ms is None)
                    or abs(done/metrics["elapsed_s"]-metrics[direction+"_iops"])>.006
                    or (done and abs(elapsed/done-await_ms)>.0006)):
                raise ValueError("Inconsistent guest counters")
    hints = ("vmware","nutanix","hyperv","kvm_family","xen","cloud")
    platform = fields.get("platform_hint")
    confidence = "unknown"
    if mode=="interval" and metrics["read_iops"]+metrics["write_iops"]>0:
        confidence = "low" if fields.get("continuity") or metrics["busy_pct"]>100 else "medium"
    return {"mode":mode, "interval_s":interval, "platform_hint":platform if platform in hints else "unknown",
            "layers":layers, "epoch_s":times, "metrics":metrics, "confidence":confidence,
            "continuity":fields.get("continuity","unchecked" if mode!="interval" else "checked"),
            "topology":fields.get("topology","observed"), "backend":"unverified"}


COMPARE = ("read_await_ms","write_await_ms","read_iops","write_iops",
           "read_MiB_s","write_MiB_s","avg_queue","busy_pct","guest_steal_pct","guest_iowait_pct")


def compare_guest(now, old, confirmed):
    """The collector deliberately has no stable host identifier."""
    if not confirmed:
        raise ValueError("Verify the guest and disk before --confirm-same-guest")
    if any(g["mode"]!="interval" or len(g["epoch_s"])!=2 or
           g["epoch_s"][1]<=g["epoch_s"][0] for g in (now,old)):
        raise ValueError("Need two timestamped guest intervals")
    if (now["epoch_s"][0]<=old["epoch_s"][1] or now["interval_s"]!=old["interval_s"]
            or now["platform_hint"]!=old["platform_hint"]):
        raise ValueError("Check interval order, duration and platform")
    def topology(g):
        return sorted(tuple(layer[k] for k in LAYER if k!="nr_requests") for layer in g["layers"])
    if topology(now)!=topology(old):
        raise ValueError("Guest device topology changed")
    differences = {}
    for name in COMPARE:
        current, previous = now["metrics"][name], old["metrics"][name]
        differences[name] = {"previous":previous, "current":current,
                             "delta":None if None in (current, previous) else round(current-previous, 4)}
    levels = ("unknown","low","medium")
    level = min(levels.index(g["confidence"]) for g in (now,old))
    return {"evidence": levels[level], "previous_epoch_s":old["epoch_s"],
            "identity":"operator_confirmed", "metrics":differences}


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f2f6fa;color:#15283b;font:15px/1.6 system-ui,sans-serif}
main{max-width:1140px;padding:24px;margin:auto}header,section{padding:24px;background:white;border-radius:16px;margin-bottom:18px}
header{background:#102942;color:#fff}small{color:#67e8d0;letter-spacing:.14em;font-weight:700}
h1,h2,p{margin:0 0 10px}h2{font-size:19px}p{overflow-wrap:anywhere}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:14px 0}
.grid div{background:#edf6f6;padding:14px;border-radius:10px}b{display:block;color:#05665f;font-size:21px;overflow-wrap:anywhere}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;white-space:nowrap}
th,td{padding:10px;text-align:right;border-bottom:1px solid #dbe4eb}th:first-child,td:first-child{text-align:left}
th{background:#edf3f8}meter{width:90px;vertical-align:middle}summary{cursor:pointer;color:#125a92;font-weight:600}
.note{border-left:4px solid #d99016;background:#fff6df;padding:12px}details{margin-top:14px}
@media(max-width:600px){main{padding:8px}header,section{padding:14px}h1{font-size:24px}}
@media print{main{padding:0}header{color:black;background:white}table{font-size:10px}td,th{padding:3px}tr{break-inside:avoid}}
"""


def render(data, lang):
    def t(ko,en):
        return ko if lang=="ko" else en

    def fmt(x):
        return "N/A" if x is None else escape(str(x))

    def grade(value):
        return {"high":t("높음","High"),"medium":t("중간","Medium"),
                "low":t("낮음","Low"),"unknown":t("판단 불가","Unknown")}[value]

    def table(cols, rows):
        heading = "".join("<th scope=col>"+fmt(c)+"</th>" for c in cols)
        body = "".join("<tr>"+"".join("<td>"+value+"</td>" for value in row)+"</tr>" for row in rows)
        return '<div class=scroll tabindex="0"><table><thead><tr>'+heading+'</tr></thead><tbody>'+body+'</tbody></table></div>'

    def cards(items):
        return '<div class=grid>'+''.join('<div>'+label+'<b>'+fmt(value)+'</b></div>' for label,value in items)+'</div>'

    title=t("디스크 관측 보고서","Disk observations")
    parts=['<!doctype html><html lang="'+lang+'"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
           """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">""",
           '<title>'+title+'</title><style>'+CSS+'</style><body><main><header><small>ES DISK PROBE / OFFLINE</small><h1>'+title+'</h1>',
           t("신뢰도는 관측 근거의 완전성을 나타냅니다. 장애 확률이나 원인 판정에는 사용할 수 없습니다.",
             "Confidence describes evidence coverage. It does not establish a fault or its cause.")+'</header>']
    if data["nodes"]:
        rows=data["nodes"]
        parts.append('<section><h2>Elasticsearch · '+t("가용 공간 및 작업량","Space and activity")+'</h2>')
        parts.append(cards([(t("노드","Nodes"),len(rows)),(t("실패 노드","Failed"),data["failed_nodes"]),
                            (t("수집 범위","Coverage"),data["coverage"])]))
        if data["coverage"]!="complete":
            parts.append('<p class=note>'+t("전체 노드 수집 여부를 확인하세요.","Node coverage is partial or unverified.")+'</p>')
        if "identity" in data:
            parts.append('<p>Baseline · '+fmt(data["identity"])+' · '+fmt(data["baseline_coverage"])+' · '+
                         t("이전 자료에만 존재","Previous only")+' '+str(data["baseline_only_nodes"])+'</p>')
        def space(row):
            value=row["available_pct"]
            if value is None:
                return "N/A"
            return '<meter min="0" max="100" value="'+str(value)+'"></meter> '+str(value)+'%'
        def delta(row):
            v=row.get("available_change_bytes")
            return "N/A" if v is None else f"{v/2**30:+,.3f}"
        parts.append(table([t("노드","Node"),t("가용률","Available"),"Δ GiB","Merge","Write queue",
                            t("비교","Comparison"),t("근거","Evidence")],
                           [[str(r["ordinal"]),space(r),delta(r),fmt(r["merge_current"]),fmt(r["write_queue"]),
                             fmt(r.get("comparison")),grade(r["confidence"])] for r in rows]))
        if "peer" in data:
            parts.append('<h2>'+t("기준 노드 대비 차이","Difference from peer")+' #'+str(data["peer"])+'</h2>')
            parts.append(table(["Node","Δ pp","Δ Merge","Δ Write queue"],
                               [[str(r["ordinal"])]+[fmt(r.get(k+"_vs_peer")) for k in ("available_pct","merge_current","write_queue")] for r in rows]))
        parts.append('<details><summary>'+t("시각과 가용 공간 원본","Timestamps and available bytes")+'</summary>'+
                     table(["Node","fs epoch ms","Available bytes","Capacity bytes"],[[fmt(r[k]) for k in
                           ("ordinal","fs_timestamp_ms","available_bytes","capacity_bytes")] for r in rows])+'</details></section>')
    if "guest" in data:
        guest=data["guest"]
        m=guest["metrics"]
        parts.append('<section><h2>Linux VM · '+fmt(guest["platform_hint"])+' / '+fmt(guest["mode"])+'</h2>')
        parts.append('<p class=note>'+t("게스트 자료는 특정 ES 노드에 자동 연결되지 않습니다. 대상과 시각을 확인하세요.",
                                        "Guest data is independent. Verify the node and time window separately.")+'</p>')
        parts.append(cards([("Read await (ms)",m["read_await_ms"]),("Write await (ms)",m["write_await_ms"]),
                            ("Avg queue",m["avg_queue"]),(t("구간 근거","Interval evidence"),grade(guest["confidence"]))]))
        parts.append('<p>Epoch (s) · '+(' / '.join(map(str,guest["epoch_s"])) or "N/A")+' · '+fmt(guest["continuity"])+' · '+fmt(guest["topology"])+'</p>')
        if guest["layers"]:
            parts.append('<figure><figcaption>'+t("게스트 장치에서 하위 장치로","Guest to backing devices")+'</figcaption>')
            depth = {"none":-1}
            for layer in guest["layers"]:
                level = depth[layer["parent"]]+1
                depth[layer["layer"]] = level
                label = " · ".join(fmt(layer[k]) for k in ("name","layer","interface","driver")
                                   if layer[k]!="unknown")
                parts.append(f'<div style="margin:5px 0 5px {level*12}px;padding:6px 10px;border-left:3px solid #0c837a;background:#eef6fa;overflow-wrap:anywhere">'+
                             ("↳ " if level else "")+label+"</div>")
            parts.append("</figure>")
            parts.append(table(LAYER,[[fmt(layer[k]) for k in LAYER] for layer in guest["layers"]]))
        if "guest_comparison" in data:
            comp = data["guest_comparison"]
            parts.append('<h2>'+t("게스트 구간 비교","Guest interval comparison")+'</h2>')
            parts.append('<p>Baseline · '+fmt(comp["previous_epoch_s"][0])+' / '+fmt(comp["previous_epoch_s"][1])+
                         ' · '+grade(comp["evidence"])+'</p>')
            parts.append('<p>'+t("변화량은 현재 값에서 이전 값을 뺀 값입니다. 부하 차이와 I/O 구성도 확인하세요.",
                                  "Delta is current minus previous. Check workload and I/O mix before drawing conclusions.")+'</p>')
            def diff_row(name, item):
                delta=item["delta"]
                ceiling = max(item["previous"] or 0, item["current"] or 0, .001)
                def bar(key):
                    value=item[key]
                    if value is None:
                        return "N/A"
                    color="#6889a2" if key=="previous" else "#087c74"
                    return f'<span style="display:inline-block;height:8px;background:{color};width:{80*value/ceiling:.1f}px"></span> '+fmt(value)
                return [name,bar("previous"),bar("current"),"N/A" if delta is None else f"{delta:+.4f}"]
            parts.append(table(["Metric",t("이전","Previous"),t("현재","Current"),"Δ"],
                               [diff_row(k,v) for k,v in comp["metrics"].items()]))
        parts.append('<h2>'+t("동일 시각에 대조할 항목","Correlate in the same window")+'</h2><ul>')
        if m["psi_io_some_avg10_pct"] or m["avg_queue"]:
            parts.append('<li>'+t("스토리지 담당자 · 가상 디스크와 데이터스토어 지연, QoS, 재구축 및 네트워크를 대조하세요.",
                                   "Storage team · compare virtual disk and datastore latency, QoS, rebuild and network activity.")+'</li>')
        if m["guest_steal_pct"] or m["psi_cpu_some_avg10_pct"]:
            parts.append('<li>'+t("가상화 담당자 · CPU ready 및 호스트 경합을 확인하세요.",
                                   "Virtualization team · check CPU ready and host contention.")+'</li>')
        if m["guest_Writeback_KiB"] or m["psi_memory_some_avg10_pct"]:
            parts.append('<li>'+t("OS 담당자 · Dirty, Writeback, 메모리 회수 및 balloon 기록을 확인하세요.",
                                   "OS team · check dirty pages, writeback, reclaim and balloon history.")+'</li>')
        parts.append('<li>'+t("단일 관측값으로 HCI 장애나 물리 디스크 포화를 확정하지 마세요.",
                               "A single sample cannot establish HCI faults or physical saturation.")+'</li></ul>')
        parts.append('<details><summary>'+t("게스트 지표 전체","All guest metrics")+'</summary>'+
                     table(["Metric","Value"],[[key,fmt(value)] for key,value in m.items()])+'</details></section>')
    return ''.join(parts)+'</main></body></html>'
