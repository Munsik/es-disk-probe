[English](README.md) · **한국어**

# es-disk-probe

Elasticsearch 노드가 느릴 때 원인이 디스크인지, 다음은 누가 봐야 하는지(Elasticsearch, VM, 스토리지 담당자) 가려내는 도구입니다. 이미 가지고 있는 자료를 분석하거나 노드에서 잠깐 상태를 읽습니다. 설치할 것도 없고 설정도 바꾸지 않습니다.

## 어떤 도구를 쓸까요?

| 작업할 수 있는 곳 | 도구 | 결과 |
|---|---|---|
| 내 PC (저장해 둔 Nodes Stats JSON 필요) | `es_disk_offline.py` | 노드별 디스크 여유 공간, 진행 중인 merge, write queue. 다른 노드나 이전 파일과 비교할 수 있고 JSON이나 HTML로 나옵니다 |
| Elasticsearch가 도는 Linux VM (짧은 점검 승인 필요) | `es_disk_collect.sh` | Guest OS의 I/O 대기, 메모리, 디스크 카운터. 터미널에만 출력하고 파일은 만들지 않습니다 |
| 분리된 테스트 환경 | [`es_disk_bundle.sh`, `es_cluster_probe.sh`](BUNDLE.ko.md) | 전체 진단 번들과 리포트. 운영 서버에서는 실행하지 마세요 |

운영 서버에서 아무것도 실행할 수 없다면 첫 번째 도구만 쓰세요.

**도구는 `main` 브랜치에서 받으세요.** `git clone`이나 **Code > Download ZIP**을 쓰면 됩니다. [Releases](https://github.com/Munsik/es-disk-probe/releases)에 있는 v0.11.1 이하 파일에는 예전 `es_disk_collect.sh`가 들어 있습니다. 이름은 같지만 파일을 만들고 옵션도 다릅니다. 자세한 내용은 [변경 이력](CHANGELOG.md)에 있습니다.

## 내 PC에서 저장된 파일 분석하기

Python 3.8 이상이 필요합니다. `es_disk_offline.py`와 `es_disk_report.py`를 같은 폴더에 두세요. 입력은 [Nodes Stats](https://www.elastic.co/docs/api/elasticsearch/operation/operation-nodes-stats) 응답 하나를 저장한 JSON 파일이고 64 MiB까지 읽습니다. ZIP 파일이나 여러 응답을 이어 붙인 파일은 읽지 못합니다.

```bash
python3 -B es_disk_offline.py current.json
```

결과에서 `coverage`부터 확인하세요. `complete`는 모든 노드가 응답했다는 뜻이고, `partial`은 일부가 빠졌다는 뜻입니다. `unknown`이면 파일만으로는 알 수 없습니다.

### 샘플 데이터로 해 보기

빈 폴더에 Python 파일 두 개를 넣고 아래 내용을 `current.json`으로 저장하세요.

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

노드 1은 여유 공간이 30%, 노드 2는 12%입니다. 그래서 노드 2의 `available_pct_vs_peer`가 -18로 나옵니다. 노드 1의 `write_queue`는 파일에 값이 없어 `null`이고, 노드 2는 대기 중인 작업이 없어 `0`입니다.

### 비교하고 리포트 만들기

| 하려는 일 | 옵션 |
|---|---|
| 노드 하나를 기준으로 나머지 비교 | `--peer 1` |
| 같은 클러스터의 이전 파일과 비교 | `--baseline previous.json` |
| `es_disk_collect.sh`로 받은 기록 추가 | `--guest guest.txt` |
| 같은 VM, 같은 디스크의 Guest 기록 두 개 비교 | `--guest current.txt --guest-baseline before.txt --confirm-same-guest` |
| HTML 리포트 저장 | `--html > report.html` |

- `--peer` 번호는 현재 파일의 노드 ID를 정렬한 순서이고 1부터 시작합니다. 역할과 부하가 비슷한 노드를 고르세요. 파일이 바뀌면 번호도 달라질 수 있습니다.
- `--baseline`을 쓰려면 두 파일의 `cluster_name`과 `cluster_uuid`가 같아야 합니다. UUID가 빠져 있어도 같은 클러스터가 확실하면 `--confirm-same-cluster`를 붙이세요. UUID가 서로 다르면 비교하지 않습니다.
- `available_change_bytes`는 같은 노드의 여유 공간 변화입니다. 다른 프로세스도 디스크를 쓰므로 Elasticsearch가 쓴 양으로 보면 안 됩니다.
- `merge_current`와 `write_queue`는 그 순간의 값입니다. `devices`의 카운터는 누적값이라 파일 하나로는 현재 응답시간을 알 수 없습니다.
- `--guest`에는 정상으로 끝난 기록 하나(최대 32 KiB)를 넣습니다. `--guest-baseline`으로 비교하려면 두 기록 모두 구간 측정이어야 하고 시각이 있어야 합니다. 시각은 VM의 Bash가 4.2 이상일 때 기록됩니다.
- HTML 언어는 PC 설정을 따릅니다. `--lang ko`나 `--lang en`으로 바꿀 수 있습니다. 종료 코드가 0일 때만 결과 파일을 여세요.

결과의 `confidence`는 입력 자료가 얼마나 완전한지를 나타냅니다. 디스크 상태 점수가 아닙니다.

## Linux VM에서 상태 읽기

컨테이너가 아니라 VM에서 일반 계정으로 실행합니다. Bash 3.2 이상이면 되고 sudo, 비밀번호, Elasticsearch 접속은 필요 없습니다. 실행하기 전에 대상 VM, 계정, 시간을 승인받으세요.

복사할 파일이 검토를 마친 버전인지 PC에서 먼저 확인합니다.

```bash
python3 -B -c "import hashlib; print(hashlib.sha256(open('es_disk_collect.sh','rb').read()).hexdigest())"
```

[a14c433 버전](https://github.com/Munsik/es-disk-probe/blob/a14c433fb7390ff0af6900ba06f61930b0e45885/es_disk_collect.sh)의 SHA-256: `bcdf2a7c82ed4729f860cbb8500a2411bceb2e58afc72d584030dc3cbb5c705c`

VM에서는 아래 셋 중 하나만 실행합니다.

```bash
# A. VM 전체의 메모리, swap, I/O 대기
/bin/bash -p es_disk_collect.sh

# B. 데이터 경로가 있는 디스크의 누적 카운터
/bin/bash -p es_disk_collect.sh -p "${ES_DATA_PATH:?set ES_DATA_PATH}"

# C. 디스크 하나의 10초 동안 IOPS, 응답시간, 큐
/bin/bash -p es_disk_collect.sh --device "${BLOCK_ID:?set BLOCK_ID}" --interval 10
```

- 응답시간은 C에서만 나옵니다. A와 B는 한 번만 읽습니다. `--interval`은 5초에서 60초까지 지정할 수 있고 `-p`와도 같이 쓸 수 있습니다.
- `ES_DATA_PATH`에는 `path.data`의 실제 절대 경로를 넣습니다. symlink 경로는 안 됩니다. `BLOCK_ID`는 `lsblk`에 나오는 `8:16` 같은 장치 번호입니다.
- 지원하는 파일시스템은 ext2/3/4, XFS, F2FS입니다. LVM이나 파티션을 쓰면 연결된 장치를 8개까지 보여 줍니다. 각 장치의 수치를 더하지 마세요.
- HCI 환경이면 `--hci`를 붙이세요. 결과에 환경만 표시합니다.
- `/bin/bash` 바로 뒤의 `-p`는 Bash 시작 파일을 읽지 않게 합니다. 권한이 올라가지는 않습니다.

실행한 직후 `printf 'exit=%s\n' "$?"`로 종료 코드를 확인하세요. 코드가 0이고 마지막 줄이 `complete=guest`(A), `complete=snapshot`(B), `complete=interval`(C)로 끝날 때만 결과를 쓰세요.

PC에서 분석하려면 `profile=passive-v2`부터 마지막 줄까지 텍스트로 저장해 `--guest`에 넣습니다. 프롬프트와 명령은 빼고, VM에서 파일로 저장하지는 마세요.

이 스크립트는 커널 통계만 읽습니다. 데이터 파일이나 디스크를 직접 열지 않고, 프로세스를 조회하거나 네트워크를 쓰지도 않습니다. [Ubuntu 22.04와 24.04 CI](https://github.com/Munsik/es-disk-probe/actions/runs/49742214896)에서 메모리는 한 번 읽을 때 3,584~3,676 KiB, 5초 구간을 잴 때 3,840~3,992 KiB를 썼습니다.

## 결과 읽는 법

10초 동안 읽기 200건이 끝나고 읽기 시간 합계가 800 ms 늘었다면 `read_iops=20`, `read_await_ms=4`입니다. 끝난 쓰기가 없으면 `write_await_ms`는 `unknown`입니다. 모두 평균이며 p95가 아닙니다. `psi_io_some_avg10_pct`는 최근 10초 중 작업 하나 이상이 I/O를 기다린 시간의 비율입니다.

Guest OS에서는 물리 디스크가 보이지 않습니다. 아래 값이 오르면 담당자와 같은 시간대의 기록을 확인하세요.

| Guest에서 보이는 증상 | 호스트나 스토리지에서 확인할 것 |
|---|---|
| await와 평균 큐가 함께 증가 | 가상 디스크와 데이터스토어 응답시간, IOPS 제한, 백엔드 큐 |
| 여러 VM이 동시에 느려짐 | 같은 호스트 사용 여부, 스토리지 rebuild와 resync, 네트워크 혼잡, 다른 VM의 부하 |
| steal 또는 CPU 대기 증가 | CPU ready와 오버커밋. steal이 0이어도 경합이 있을 수 있습니다 |
| Dirty, Writeback, 메모리 대기 증가 | balloon, swap, 메모리 회수, Elasticsearch merge |
| `busy_pct`가 높음 | 같은 디스크의 응답시간. 이 값만으로 디스크가 포화됐다고 볼 수 없습니다 |

Elasticsearch 쪽 점검은 [클러스터 성능 저하 점검](https://munsik.github.io/engineering-notes/operations/05-slow-cluster/)을 참고하세요.

## 오류가 나면

| 종료 코드 | 뜻 | 할 일 |
|---|---|---|
| 2 | 옵션이나 입력 파일이 잘못됨 | PC에서 `--help`를 확인하세요. JSON이면 크기, 형식, 두 파일의 순서를 확인하세요 |
| 3 | 대상 디스크를 찾지 못함 | 마운트와 실제 데이터 경로를 확인하세요. 장치가 보이지 않거나 지원하지 않는 파일시스템일 수 있습니다 |
| 4 | 카운터가 없거나 측정 중에 바뀜 | 결과를 버리고 그 시간대에 바뀐 것이 있는지 확인하세요 |

- `E_ROOT_FALLBACK`: 경로가 root 파일시스템에 있습니다. 데이터가 정말 거기 있을 때만 `-p /`를 쓰세요.
- `E_MOUNT`, `E_FILESYSTEM`: 마운트가 없거나 중복되거나 지원하지 않는 방식입니다. NFS와 overlay는 지원하지 않습니다.
- `E_REMOUNT`, `E_REPLACED`, `E_TOPOLOGY`, `E_DELTA`: 측정 중에 디스크가 바뀌었거나 측정 시간이 지정한 간격과 맞지 않습니다.
- `continuity=diskseq_unavailable`: 커널이 디스크 교체 여부를 알려 주지 않습니다. 교체가 있었는지 따로 확인하세요.

JSON과 리포트에는 노드 이름, 경로, 시각, 용량이 들어갈 수 있습니다. 공개 이슈에는 첨부하지 마세요.

## 더 보기

[Engineering Notes](https://munsik.github.io/engineering-notes/) · [테스트 환경용 번들](BUNDLE.ko.md) · [판정 기준](GUARDLINE.ko.md) · [변경 이력](CHANGELOG.md) · [Elasticsearch 경로 설정](https://www.elastic.co/docs/reference/elasticsearch/configuration-reference/path) · [Linux I/O 통계](https://docs.kernel.org/admin-guide/iostats.html) · [PSI](https://docs.kernel.org/accounting/psi.html)

개인 프로젝트이며 Elastic 공식 제품은 아닙니다. [MIT License](LICENSE)
