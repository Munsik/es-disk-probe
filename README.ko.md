# es-disk-probe

[English](README.md) | 한국어

**운영 서버에서 자원 사용과 변경이 모두 금지되면 서버에 아무것도 복사하거나 실행하지 마세요.** 이미 수집한 자료만 별도 분석 PC에서 확인하세요. 이 저장소는 비공식 진단 도구입니다.

## 먼저 실행 경로를 선택하세요

| 제약 | 사용할 경로 | 결과 |
|---|---|---|
| 서버 추가 작업 0 | 기존 Nodes Stats JSON과 기존 모니터링 기록을 분석 PC에서 확인 | 파일시스템 가용량, 이전 대비 변화, 당시 merge와 쓰기 대기열 |
| 고객이 짧은 게스트 관측을 허용 | Linux VM에서 `es_disk_collect.sh`만 사용 | 표준 출력, 한 번 읽기 또는 지정한 장치 두 번 읽기 |
| 테스트 환경에서 전체 번들 필요 | [기존 번들 안내](BUNDLE.ko.md) | 파일 생성, 추가 조회, 압축 및 리포트. 운영용이 아닙니다. |

**호환성 변경** 기존 v0.11.1과 명령 이름이 같습니다. 구버전, 기존 설치본, 다운로드한 이전 ZIP은 파일을 생성합니다. 이 변경이 적용된 버전인지 분석 PC에서 먼저 확인하세요. 기존 옵션은 오류로 종료합니다. `--light`, `--no-es` 등은 무변경 보장이 아닙니다. 운영 서버에서 `es_disk_bundle.sh`, `es_cluster_probe.sh`, 렌더러, 테스트 스크립트는 실행하지 마세요.

## 1. 분석 PC에서만 실행

이미 확보한 Elasticsearch Nodes Stats 응답 JSON을 사용합니다. 새 API 요청을 보낼 필요가 없습니다. 파일이 없다면 기존 모니터링에서 같은 시각의 지표를 확인하세요. 원본은 외부로 전송하지 마세요.

```bash
python3 -B es_disk_offline.py current.json --baseline previous.json
```

Python 3.8 이상을 권장합니다. 단일 파일은 `--baseline`을 생략하세요. 각 입력은 64 MiB 이하입니다. 표준 출력의 노드 번호는 현재 파일 내 순번입니다. 이름, IP, 경로를 출력하지 않습니다. `null`은 근거 부족입니다. `failed_nodes`가 양수면 일부 노드는 빠졌습니다.

같은 클러스터인지 원본에서 먼저 확인하세요. 도구는 클러스터명, 노드 ID, fs 시각, 총용량이 비교 가능한 경우에만 가용량 변화(현재 - 이전)를 계산합니다. 동일한 이름과 용량도 같은 디스크임을 보장하지 않습니다. 장치별 카운터는 원본 값입니다. 여기서 지연 시간이나 ES 전용 IOPS를 추론하지 않습니다.

### 분석 PC에서 비교와 HTML 생성

분석 PC에서 `es_disk_offline.py`와 `es_disk_report.py`를 같은 폴더에 두세요. 아래 파일 저장 예시는 분석 PC 전용입니다. 고객 서버에 출력 파일을 만들지 마세요.

```bash
python3 -B es_disk_offline.py current.json --peer 1 --html > nodes.html
python3 -B es_disk_offline.py --guest guest.txt --html > guest.html
python3 -B es_disk_offline.py current.json --guest guest.txt --lang en --html > review.html
```

- `--peer 1`은 현재 자료의 1번 노드를 기준으로 각 노드의 가용률 차이(%p), 진행 중인 merge 수와 write queue 차이를 표시합니다. 같은 역할과 부하의 노드를 선택하세요. 번호는 파일마다 달라집니다.
- `--baseline`은 실패 노드가 있거나 노드 수가 맞지 않으면 비교를 중단합니다. UUID가 다르면 항상 거부합니다. 원본에 cluster_uuid가 없으면 두 자료의 출처를 독립적으로 확인한 후에만 `--confirm-same-cluster`를 추가하세요. 단일 파일은 실패 노드가 있어도 수집 범위를 표시합니다.
- `--guest`는 이미 확보한 정상 종료 passive-v2 표준 출력 한 건(최대 32 KiB)을 사용합니다. 구버전이나 중단된 출력은 거부합니다. ES와 게스트의 노드 및 시간대가 같은지 직접 대조하세요.
- 신뢰도는 공간 비교나 구간 관측에 필요한 데이터의 완전성입니다. 가용량과 전체 노드 수가 확인되면 높음, 확인이 제한적이면 중간, 일부 지표만 있거나 장치 연속성이 불확실하면 낮음으로 표시합니다. 근거가 없거나 비교할 수 없으면 판단 불가입니다. 게스트 구간 하나의 최대 신뢰도는 중간입니다.

### 게스트의 이전 구간과 비교

분석 PC에 이미 보관된 두 구간을 비교합니다. 게스트 식별자를 수집하지 않으므로 같은 VM과 같은 디스크임을 별도로 확인한 경우에만 아래 명령을 사용하세요. 두 자료 모두 passive-v2 구간 측정 시각이 있어야 하며 Bash 4.2 미만에서는 시각이 없을 수 있습니다. 시간 중복, 역순, 측정 간격 또는 장치 계층 차이가 있으면 비교를 거부합니다. 장치 번호 재사용은 검출되지 않을 수 있습니다.

```bash
python3 -B es_disk_offline.py --guest current.txt --guest-baseline before.txt --confirm-same-guest --html > comparison.html
```

각 행의 두 막대는 해당 지표의 큰 값에 맞춰 표시합니다. 변화량은 현재 값에서 이전 값을 뺀 값이며 비율 지표는 %p입니다. 완료된 작업이 없는 방향의 await는 N/A입니다. 부하가 다르면 한 구간의 변화만으로 성능 개선을 판단하지 마세요.\n\n## 2. 게스트 관측이 허용된 경우에만

비컨테이너 Linux VM의 일반 사용자로 실행합니다. 설치, sudo, chmod, 인증정보, ES 접속이 필요 없습니다. 표준 출력을 파일로 리다이렉트하지 마세요. 아래는 각각 독립적인 선택지입니다. 예시 경로는 실제로 확인된 경로로 바꾸세요.

```bash
/bin/bash -p es_disk_collect.sh --hci
/bin/bash -p es_disk_collect.sh --hci -p /data/elasticsearch
/bin/bash -p es_disk_collect.sh --hci --device 253:0 --interval 10
```

- 첫 명령은 게스트 전체의 PSI, 가용 메모리, Dirty, Writeback, swap과 가상화 힌트를 확인합니다. 디스크를 임의로 고르지 않습니다.
- 두 번째는 같은 마운트 네임스페이스의 절대 경로를 mountinfo에 문자열로 대조합니다. 경로를 열거나 symlink를 따라가지 않으므로 경로 존재와 실제 ES 소유 여부는 검증하지 않습니다. ext2/3/4, XFS, F2FS를 지원합니다. 루트에 실제 데이터가 있는 경우만 `-p /`를 사용하세요.
- 세 번째는 사전에 확인한 major:minor 한 개에 한해 5~60초 간격으로 두 번 읽습니다. 자동 반복은 없습니다. 경로에는 awk, 구간 측정에는 awk와 sleep이 필요합니다. 장치 계층은 최대 8개, 깊이 4까지 표시합니다. 게스트의 DM/LVM, 파티션, 상위 디스크 수치를 합산하지 마세요.
- 이 스크립트는 데이터 파일, 로그, 원시 블록 장치, ES 프로세스와 API를 조회하지 않습니다. 설정 변경, 네트워크 연결, 벤치마크, 출력 디렉터리, 임시 파일, 압축, SMART, RAID 조회가 없습니다. 커널 통계와 가상화 힌트를 읽습니다. 스크립트·실행 파일 로딩, CPU, 메모리와 OS 감사·접근 기록은 발생할 수 있습니다.

경로를 지정하면 두 시점의 마운트 ID, 장치 번호, 파일시스템을 다시 대조합니다. 장치 계층과 확인 가능한 diskseq도 비교합니다. 계층 한도 초과, 대상 변경, 요청 간격보다 0.021초 이상 짧거나 20%와 0.021초를 초과해 늦어진 구간은 종료 코드 4로 중단합니다. 두 시점 사이에 변경 후 복구된 상태까지 확인할 수는 없습니다. SCSI 드라이버가 노출되면 PVSCSI 또는 VirtIO SCSI 힌트를 표시합니다. NVMe 표기만으로 물리 매체 여부를 구분하지 않습니다.

## 실패 시 확인할 근거

고객 오류가 재현되지 않았습니다. 아래는 코드에서 확인한 실패 경로입니다. 기존에 남은 종료 코드, 오류 한 줄과 당시 옵션 중 민감 정보를 제거한 내용만 확인하세요. 운영 중 재실행이나 권한 확대부터 시도하지 마세요.

| 증상 | 후보 원인과 처리 |
|---|---|
| 시작 전 실패 | sh 실행, CRLF, noexec 또는 Bash 부재. 실행 정책을 바꾸지 말고 분석 PC에서 원본 확인 |
| 기존 번들 중단 | 쓰기 금지, 여유 공간 50 MB 미만, 임시 경로, 누락된 tar. 새 운영 경로는 파일을 만들지 않습니다. |
| 멈춘 것처럼 보임 | 기존 300초 측정, ES 인증 입력, 주소 탐색, 하드웨어 조회. 운영 경로는 모두 생략합니다. |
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
