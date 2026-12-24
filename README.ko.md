[English](README.md) · **한국어**

# es-disk-probe

**운영 서버에서 자원 사용과 변경이 모두 금지되면 서버에 아무것도 복사하거나 실행하지 마세요.** 이미 수집한 자료만 별도 분석 PC에서 확인하세요. 이 저장소는 비공식 진단 도구입니다.

[Engineering Notes](https://munsik.github.io/engineering-notes/) · [클러스터 성능 저하 점검](https://munsik.github.io/engineering-notes/operations/05-slow-cluster/) · [도구](https://munsik.github.io/engineering-notes/tools/#disk)

## 먼저 실행 경로를 선택하세요

| 제약 | 사용할 경로 | 결과 |
|---|---|---|
| 운영 서버에서 추가 작업 금지 | 기존 Nodes Stats JSON과 기존 모니터링 기록을 분석 PC에서 확인 | 파일시스템 가용량, 이전 대비 변화, 당시 merge와 쓰기 대기열 |
| 고객이 짧은 게스트 관측을 허용 | Linux VM에서 `es_disk_collect.sh`만 사용 | 표준 출력, 한 번 읽기 또는 지정한 장치 두 번 읽기 |
| 테스트 환경에서 전체 번들 필요 | [기존 번들 안내](BUNDLE.ko.md) | 파일 생성, 추가 조회, 압축 및 리포트. 운영용이 아닙니다. |

**호환성 변경** 기존 v0.11.1과 명령 이름이 같습니다. 구버전, 기존 설치본, 다운로드한 이전 ZIP은 파일을 생성합니다. 이 변경이 적용된 버전인지 분석 PC에서 먼저 확인하세요. 기존 번들 옵션은 새 수집기에서 오류로 종료합니다. `--light`, `--no-es` 등은 무변경 보장이 아닙니다. 운영 서버에서 `es_disk_bundle.sh`, `es_cluster_probe.sh`, 렌더러, 테스트 스크립트는 실행하지 마세요.

## 분석 PC에서 시작하기

기존 내보내기 파일이 있다면 `es_disk_offline.py`부터 사용하세요. `--peer 1`을 적용하기 전에 이번 파일의 첫 노드가 비교 대상과 역할과 부하 면에서 비슷한지 확인하세요. 노드 번호는 파일마다 달라질 수 있습니다.

**운영 서버에 추가 작업이 허용되지 않는다면 이 절과 기존 자료 해석까지만 진행하세요.** 이미 보관 중인 [Nodes Stats 응답](https://www.elastic.co/docs/api/elasticsearch/operation/operation-nodes-stats)이 없으면 기존 모니터링 화면만 확인하고 종료합니다. 자료를 채우기 위해 새 API 요청을 보내지 마세요.

1. 고객이 승인한 분석 PC의 별도 비공개 폴더에 같은 버전의 `es_disk_offline.py`와 `es_disk_report.py`를 둡니다. Python 3.8 이상과 표준 라이브러리만 사용합니다. `-B`는 파이썬 바이트코드 캐시 생성을 막습니다.
2. 이미 확보한 JSON 응답 본문 한 건을 `current.json`으로 준비합니다. 파일당 최대 64 MiB입니다. ZIP, 콘솔 요청문, 여러 응답을 이어 붙인 파일은 사용할 수 없습니다. `nodes` 아래에 노드 ID별 통계가 있어야 합니다. 가용률에는 `fs.total.total_in_bytes`와 `fs.total.available_in_bytes`가 모두 필요합니다.
3. 그 폴더에서 아래 명령으로 먼저 한 건만 확인합니다. 기본 출력은 터미널의 JSON입니다. `coverage`와 `failed_nodes`부터 확인하세요. `partial`이면 응답한 노드로 해석 범위를 좁히고, `unknown`이면 전체 수집 여부를 알 수 없습니다.

```bash
python3 -B es_disk_offline.py current.json
```

### 고객 데이터 없이 결과 확인하기

빈 연습 폴더에 두 Python 파일을 준비하고 아래 가상 데이터를 `current.json`으로 저장하세요. 실제 파일과 섞지 마세요.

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

예상 결과는 `coverage=complete`, 노드 1의 가용률 30%, 노드 2의 가용률 12%입니다. 노드 2의 `available_pct_vs_peer`는 -18%p입니다. 노드 1의 `write_queue`는 `null`(정보 없음), 노드 2는 `0`(해당 순간 대기 없음)입니다. 가용률 차이만으로 디스크 장애나 지연을 판단할 수 없습니다.

### 이전 시점과 비교하기

`previous.json`은 더 오래된 원본입니다. 두 파일의 `cluster_name`이 같고 양쪽에 동일한 `cluster_uuid`가 있으면 다음 명령을 사용합니다.

```bash
python3 -B es_disk_offline.py current.json --baseline previous.json
```

UUID가 빠져 있다면 수집 이력에서 같은 클러스터임을 별도로 확인한 경우에만 위 명령 끝에 `--confirm-same-cluster`를 붙이세요. 이름만 같으면 단일 파일만 분석하세요. UUID 충돌은 이 옵션으로도 무시할 수 없습니다.

- 각 응답 안에서 실패 노드가 있거나 집계 수가 실제 노드 수와 맞지 않으면 비교가 거부됩니다. 두 시점 사이의 노드 증감은 별도로 처리합니다. `node_unmatched`는 이전에 매칭되는 ID가 없는 노드이고 `baseline_only_nodes`는 이전에만 있던 노드 수입니다.
- 동일 노드 ID에서 `fs.timestamp`(밀리초)가 증가하고 총용량이 같아야 `available_change_bytes`가 계산됩니다. 예를 들어 50 GiB에서 42 GiB로 줄었다면 -8 GiB입니다. 같은 용량의 디스크 교체나 다른 프로세스의 쓰기도 가능하므로 ES가 쓴 양으로 간주하지 마세요.
- `merge_current`와 `write_queue`는 해당 시점의 값입니다. `devices`의 읽기·쓰기 횟수와 용량은 원본 누적값입니다. 이 값만으로 현재 지연이나 ES 전용 IOPS를 계산하지 않습니다.

### HTML 보고서와 기존 게스트 자료

아래는 **분석 PC 전용** 독립 예시입니다. 보유한 입력에 맞는 한 줄만 선택하세요. `>`는 명령이 실패해도 기존 파일을 비울 수 있습니다. 새 파일명을 사용하고 종료 코드가 0일 때만 결과를 여세요. HTML 언어는 분석 PC의 locale을 따르며 `--lang ko`나 `--lang en`으로 바꿀 수 있습니다.

```bash
python3 -B es_disk_offline.py current.json --peer 1 --html > nodes.html
python3 -B es_disk_offline.py --guest guest.txt --html > guest.html
python3 -B es_disk_offline.py current.json --guest guest.txt --html > review.html
```

- `--peer 1`은 현재 자료의 1번 노드를 기준으로 각 노드의 가용률 차이(%p), 진행 중인 merge 수와 write queue 차이를 표시합니다. 번호는 현재 파일의 노드 ID 정렬 순서로 1부터 시작합니다. 같은 역할과 부하의 노드를 선택하세요. 번호는 파일마다 달라집니다.
- `--guest`는 이미 확보한 정상 종료 passive-v2 표준 출력 한 건(최대 32 KiB)을 사용합니다. 구버전이나 중단된 출력은 거부합니다. ES와 게스트의 노드 및 시간대가 같은지 직접 대조하세요.
- 신뢰도는 공간 비교나 구간 관측에 필요한 데이터의 완전성입니다. 가용량과 전체 노드 수가 확인되면 높음, 확인이 제한적이면 중간, 일부 지표만 있거나 장치 연속성이 불확실하면 낮음으로 표시합니다. 근거가 없거나 비교할 수 없으면 판단 불가입니다. 게스트 구간 하나의 최대 신뢰도는 중간입니다.

### 게스트의 이전 구간과 비교

분석 PC에 이미 보관된 두 구간을 비교합니다. 게스트 식별자를 수집하지 않으므로 같은 VM과 같은 디스크임을 별도로 확인한 경우에만 아래 명령을 사용하세요. 두 자료 모두 passive-v2 구간 측정 시각이 있어야 하며 Bash 4.2 미만에서는 시각이 없을 수 있습니다. 시간 중복, 역순, 플랫폼 힌트, 측정 간격 또는 장치 계층 차이가 있으면 비교를 거부합니다. 장치 번호 재사용은 검출되지 않을 수 있습니다.

```bash
python3 -B es_disk_offline.py --guest current.txt --guest-baseline before.txt --confirm-same-guest --html > comparison.html
```

각 행의 두 막대는 해당 지표의 큰 값에 맞춰 표시합니다. 변화량은 현재 값에서 이전 값을 뺀 값이며 비율 지표는 %p입니다. 완료된 작업이 없는 방향의 await는 N/A입니다. 부하가 다르면 한 구간의 변화만으로 성능 개선을 판단하지 마세요.

## Linux VM 관측 전 승인 확인

**다음 중 하나라도 불확실하면 여기서 중단하세요.**

- 고객이 파일 반입 여부, 실행 계정, 대상 VM, 관측 범위와 시간을 승인했는지 확인합니다. 컨테이너 밖 Linux VM에서 ES와 같은 마운트 네임스페이스의 일반 계정만 사용합니다. 게스트에서도 CPU와 메모리를 조금이라도 쓰면 안 되는 경우 실행할 수 없습니다.
- 분석 PC에서 배포 대상 파일을 승인본과 대조하세요. 아래는 [검토 기준 원본 a14c433](https://github.com/Munsik/es-disk-probe/blob/a14c433fb7390ff0af6900ba06f61930b0e45885/es_disk_collect.sh)에만 해당합니다. 해시가 다르면 배포를 보류하고 버전과 줄바꿈을 확인하세요. 이후 버전은 해당 승인본과 다시 대조합니다. 운영 서버에서 `--help`로 구버전을 판별하지 마세요.

```bash
python3 -B -c "import hashlib; print(hashlib.sha256(open('es_disk_collect.sh','rb').read()).hexdigest())"
```

SHA-256 (a14c433)  `bcdf2a7c82ed4729f860cbb8500a2411bceb2e58afc72d584030dc3cbb5c705c`

- Linux Bash 3.2 이상이 필요합니다. 설치, sudo, chmod, 인증정보, ES 접속은 필요 없습니다. 운영 서버에서 `>`, `tee`, 자동 반복, 디버그 추적을 사용하지 마세요. `es_disk_bundle.sh`와 `es_cluster_probe.sh`는 격리된 실습 환경 전용입니다.
- 스크립트 앞의 `-p`는 Bash가 환경에서 시작 파일과 함수를 가져오는 동작을 제한합니다. 일반 사용자에게 root 권한을 부여하지 않습니다. 스크립트 뒤의 `-p`는 데이터 경로 옵션입니다. `--hci`는 HCI 환경으로 확인된 경우에만 남기세요.

### 승인된 관측 한 가지만 선택

B와 C는 담당자가 확인한 값을 각각 `ES_DATA_PATH`(실제 절대 경로), `BLOCK_ID`(숫자 major:minor)로 사용하는 예입니다. 값이 비어 있으면 셸이 실행을 막습니다. 기존 변수 값도 반드시 대조하세요. `--device`는 경로 검증을 생략하므로 마운트 오류를 우회하는 용도로 쓰지 마세요.

A. 게스트 전반의 메모리와 자원 대기만 한 번 확인합니다.

```bash
/bin/bash -p es_disk_collect.sh --hci
```

B. 경로에 대응하는 장치의 누적 카운터를 한 번 확인합니다.

```bash
/bin/bash -p es_disk_collect.sh --hci -p "${ES_DATA_PATH:?verify ES_DATA_PATH}"
```

C. 승인된 장치 하나를 10초 간격으로 두 번 읽습니다.

```bash
/bin/bash -p es_disk_collect.sh --hci --device "${BLOCK_ID:?verify BLOCK_ID}" --interval 10
```

- A는 게스트 전체의 PSI, 가용 메모리, Dirty, Writeback, swap과 가상화 힌트를 확인합니다. 디스크를 임의로 고르지 않습니다.
- B는 같은 마운트 네임스페이스의 절대 경로를 mountinfo에 문자열로 대조합니다. 경로를 열거나 symlink를 따라가지 않으므로 경로 존재와 실제 ES 소유 여부는 검증하지 않습니다. ext2/3/4, XFS, F2FS를 지원합니다. 루트에 실제 데이터가 있는 경우만 `-p /`를 사용하세요.
- C는 사전에 확인한 major:minor 한 개에 한해 5~60초 간격으로 두 번 읽습니다. 자동 반복은 없습니다. 경로에는 awk, 구간 측정에는 awk와 sleep이 필요합니다. 장치 계층은 최대 8개, 깊이 4까지 표시합니다. 게스트의 DM/LVM, 파티션, 상위 디스크 수치를 합산하지 마세요.
- 이 스크립트는 데이터 파일, 로그, 원시 블록 장치, ES 프로세스와 API를 조회하지 않습니다. 설정 변경, 네트워크 연결, 벤치마크, 출력 디렉터리, 임시 파일, 압축, SMART, RAID 조회가 없습니다. 커널 통계와 가상화 힌트를 읽습니다. 스크립트·실행 파일 로딩, CPU, 메모리와 OS 감사·접근 기록은 발생할 수 있습니다.

경로를 지정하면 두 시점의 마운트 ID, 장치 번호, 파일시스템을 다시 대조합니다. 장치 계층과 확인 가능한 diskseq도 비교합니다. 계층 한도 초과, 대상 변경, 요청 간격보다 0.021초 이상 짧거나 20%와 0.021초를 초과해 늦어진 구간은 종료 코드 4로 중단합니다. 두 시점 사이에 변경 후 복구된 상태까지 확인할 수는 없습니다. SCSI 드라이버가 노출되면 PVSCSI 또는 VirtIO SCSI 힌트를 표시합니다. NVMe 표기만으로 물리 매체 여부를 구분하지 않습니다.

### 종료 확인과 결과 보관

1. 실행 직후 같은 셸에서 `printf 'exit=%s\n' "$?"`로 종료 코드를 확인합니다. **0과 해당 끝 표시가 모두 있어야** 사용합니다. 시작은 `profile=passive-v2`, 마지막 줄 끝은 A `complete=guest`, B `complete=snapshot`, C `complete=interval`입니다. 중단되거나 오류가 나면 앞부분에 숫자가 있어도 폐기합니다. 재시도나 권한 확대는 하지 마세요.
2. 반출이 승인된 경우에만 기존 터미널 클라이언트에서 표준 출력 한 건을 분석 PC에 ASCII 텍스트로 보관합니다. 프롬프트, 명령, 표준 오류, 종료 코드, 화면 줄바꿈을 섞지 마세요. 원본 편집으로 누락된 줄을 채우지 마세요.
3. 담당자가 VM과 장치 대응 관계, 시각과 시간대, 버전, 종료 코드, 오류 한 줄을 별도로 기록합니다. ES의 `fs_timestamp_ms`는 밀리초, 게스트의 `sample_epoch_s`는 초입니다. 한 보고서에 나란히 표시해도 자동으로 대응시키지 않습니다.
4. 원본 JSON에는 이름, 경로, IP가 들어갈 수 있습니다. 분석 결과에서도 시각, 장치 구성, 용량으로 환경을 추정할 수 있습니다. 고객 보관·파기 정책을 적용하고 공개 이슈에 원본이나 보고서를 첨부하지 마세요.

### 영향과 판독 범위

[병합 후 CI 측정](https://github.com/Munsik/es-disk-probe/actions/runs/49742214896)에서 Ubuntu 22.04와 24.04의 기본 실행 최대 RSS는 각각 3,584 KiB와 3,676 KiB, 5초 구간은 각각 3,840 KiB와 3,992 KiB였습니다. 해당 실행의 `fs_output=0`은 고객 환경의 무변경이나 자원 사용 상한을 보증하지 않습니다.

예를 들어 10초 동안 읽기 200건이 완료되고 읽기 누적 시간이 800 ms 증가하면 `read_iops=20`, `read_await_ms=4`입니다. 쓰기 완료가 없으면 `write_await_ms=unknown`입니다. `psi_io_some_avg10_pct`는 최근 10초 동안 일부 작업이 I/O로 대기한 시간의 비율을 나타내는 이동 평균입니다. 별도 구간 계산과 관측 창이 다를 수 있습니다.

| 메시지 | 조치 |
|---|---|
| 분석 PC의 `E_INPUT` 또는 종료 2 | 파일 종류, 크기, 비교 순서, 확인 옵션을 점검하고 실패한 HTML은 사용하지 않습니다. |
| `E_ROOT_FALLBACK`, `E_MOUNT`, `E_FILESYSTEM` | 기존 마운트 구성과 실제 데이터 경로를 대조합니다. 임의로 루트나 다른 장치를 선택하지 않습니다. |
| `E_REMOUNT`, `E_REPLACED`, `E_TOPOLOGY`, `E_DELTA` | 구간을 폐기하고 같은 시간대의 변경 이력과 지연 기록을 확인합니다. |
| `continuity=diskseq_unavailable` 또는 `topology=limited` | 장치 연속성이나 계층 확인이 제한됩니다. 장치 교체를 배제하지 마세요. |

## 수집기 오류와 과거 장애 확인

이전 고객 환경에서 발생한 오류의 원인은 아직 확인되지 않았습니다. 아래는 코드에서 확인한 실패 경로입니다. 기존에 남은 종료 코드, 오류 한 줄과 당시 옵션 중 민감 정보를 제거한 내용만 확인하세요. 운영 중 재실행이나 권한 확대부터 시도하지 마세요.

| 증상 | 후보 원인과 처리 |
|---|---|
| 시작 전 실패 | sh 실행, CRLF, noexec 또는 Bash 부재. 실행 정책을 바꾸지 말고 분석 PC에서 원본 확인 |
| 기존 번들 중단 | 쓰기 금지, 여유 공간 50 MB 미만, 임시 경로, 누락된 tar. 새 수집기는 자체 출력 파일을 만들지 않습니다. |
| 멈춘 것처럼 보임 | 기존 300초 측정, ES 인증 입력, 주소 탐색, 하드웨어 조회. 새 수집기는 이 단계를 모두 생략합니다. |
| 장치 누락 | 기존 PID 접근 제한, 다중 JVM, 네임스페이스, LVM 또는 잘못된 경로. 명시적인 대상만 사용하세요. |
| 종료 2 | 옵션 오류 또는 구버전 호출 방식. `--help`는 분석 PC에서 확인하세요. |
| 종료 3 | 루트로만 추정, 중복 마운트, 마운트 1,024개 초과, 16 KiB 초과 행, NFS·overlay·미지원 파일시스템 또는 장치 미노출 |
| 종료 4 | procfs 제한, 도구·카운터 누락, 시간 역전 또는 장치 교체·리셋 의심. 부분 결과로 성능을 판정하지 마세요. |

## VM과 HCI 판독

`--hci`는 사용자가 제공하는 환경 정보입니다. VMware, Nutanix, KVM, Hyper-V 등의 DMI 힌트만으로 vSAN, AHV, 물리 매체, 장애 위치를 확정하지 않습니다. 한 시점의 누적값은 현재 지연 시간이 아닙니다. 완료된 I/O가 없으면 해당 await는 unknown입니다. 구간 평균은 p95가 아닙니다.

| 게스트에서 관찰한 내용 | 같은 시간대에 기존 관리 화면에서 확인할 내용 |
|---|---|
| read/write await와 avg_queue 동반 상승 | VM 가상 디스크와 데이터스토어 지연, 정책 한도, 백엔드 대기열 |
| 여러 VM 동시 악화 | 공통 호스트, 스토리지 재동기화·재구축, 네트워크 혼잡, 다른 VM 부하 |
| guest steal 또는 CPU PSI 증가 | 하이퍼바이저 CPU ready와 과할당. steal 0만으로 호스트 경합을 배제할 수 없습니다. |
| Dirty, Writeback, 메모리 PSI 증가 | 기존 swap, balloon, 메모리 회수 지표와 ES merge 시각 |
| busy_pct 상승 | 병렬 장치의 포화율이나 장애로 단정하지 마세요. 다른 VM과 지연 시간을 함께 확인하세요. |

## 공식 참고 자료

[Elasticsearch 경로](https://www.elastic.co/docs/reference/elasticsearch/configuration-reference/path) · [Nodes Stats](https://www.elastic.co/docs/api/elasticsearch/operation/operation-nodes-stats) · [Linux 블록 통계](https://docs.kernel.org/admin-guide/iostats.html) · [PSI](https://docs.kernel.org/accounting/psi.html) · [procfs](https://www.kernel.org/doc/html/latest/filesystems/proc.html)

[MIT License](LICENSE)
