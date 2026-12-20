# 알려진 문제

찾았지만 아직 고치지 않은 문제를 모아 둔 작업 메모다. 고치면 항목을 지우고, 고친 내용은 커밋에 남긴다.
아직 확인하지 못한 것은 여기가 아니라 `to-check.md`에 적는다.

항목마다 무엇이 문제인지, 어떻게 재현하는지, 영향, 고칠 방향을 적는다. 회사 이름, 저장소 이름, 내부
주소는 적지 않는다 (이 저장소는 공개다).

## 훅

| # | 문제 | 재현 | 영향 | 고칠 방향 |
|---|---|---|---|---|
| B1 | `guard_git_push`가 `--config-env=<이름>=<변수>`처럼 `=`로 붙여 쓴 옵션을 보지 못한다. 띄어 쓴 `--config-env <이름>=<변수>`와 `-c <이름>=<값>`만 잡는다 (`harness/hooks/guard_git_push.py`의 옵션 검사, `option in ("-c", "--config-env")`) | 내 저장소가 origin인 폴더에서 `git --config-env=remote.origin.url=X push origin main`을 훅에 넣으면 exit 0. 띄어 쓰면 exit 2 | 원격 주소를 명령 안에서 바꿔치기해도 훅이 설정에 적힌 원래 주소로 "내 저장소"라고 판단한다. 남의 저장소로 가는 push가 이 형태에서는 훅을 지난다. auto 모드의 판정 모델이 한 겹 더 있다 | `--config-env=`로 시작하는 옵션도 같은 검사에 넣고, 재현 테스트를 추가한다 |
| B2 | 파이프로 넘긴 Python은 훅이 읽지 않는다. `python3 -c '...'`와 here-document 안의 코드는 읽는다 | `echo 'import subprocess;subprocess.run(["git","push","<남의 주소>","main"])' \| python3`을 훅에 넣으면 exit 0. 같은 코드를 `python3 -c`로 주면 exit 2 | Python을 거쳐 push하는 명령이 이 형태에서는 훅을 지난다. 다른 인터프리터와 스크립트 파일도 같은 종류의 한계다 | 훅으로 다 막을 수 없는 종류다. 파이프 뒤에 인터프리터가 오고 앞쪽 글에 `push`가 있으면 건너뛰는 정도만 넣을지, 한계로 문서에 적고 둘지 정한다 |

두 항목은 jflow의 `research` 과제(8단계의 실제 실행)에서 리뷰 세션이 찾았고, 훅에 직접 넣어 재현했다
(2026-12-20).

## jflow

| # | 문제 | 재현 | 영향 | 고칠 방향 |
|---|---|---|---|---|
| B3 | chief가 `session.started`를 세션을 띄운 뒤 10~20초 늦게 적는다. 두 세션을 함께 띄우면 둘 다 띄운 뒤에 적는다 | 테스트 ledger에서 `session.started`와 그 세션의 첫 기록 시각을 비교 | ledger만 보면 세션이 실제보다 늦게 시작한 것으로 보인다. `--stats`의 단계별 시간은 `step.started`로 재서 영향이 없다 | 그대로 둔다. 시간을 `session.started`로 재지 않는다 |
| B4 | work 세션을 깨우는 데 25~45초가 든다 (멈추고, 프로세스가 끝나길 기다리고, 다시 엶) | 테스트 ledger의 `review.done`과 `session.woken` 사이 | 수정 라운드마다 그만큼 늦어진다 | Claude Code에 살아 있는 백그라운드 세션에 메시지를 넣는 방법이 생기면 바꾼다 |
| B5 | `jflow.py`가 500줄 한도에 닿았다 | `wc -l harness/jflow/jflow.py` | 다음에 명령을 더하려면 파일을 나눠야 한다 | `open`과 `export`를 `jflow_stats.py`처럼 다른 파일로 옮긴다 |

## 고친 것 (참고)

실제 실행에서 나와 같은 단계에서 고친 문제다. 자세한 내용은 `plan1.md`의 단계별 절에 있다.

| 단계 | 문제 | 고친 내용 |
|---|---|---|
| 3 | 리뷰 파일 이름이 카드에서 모호했다 | `review-plan-<라운드>.md`, `review-work-<라운드>.md`로 정함 |
| 6 | chief가 셸 반복문으로 깨진 ledger 줄을 남겨 `status`에 가짜 일이 보였다 | `status`가 `job.added`가 있는 일만 보여 줌. 카드에 금지 문장 |
| 7 | 백그라운드 세션이 git 저장소의 파일을 편집 도구로 고치지 못했다 | `jflow clone`이 일 폴더에 `worktree.bgIsolation: none` 설정을 씀 |
