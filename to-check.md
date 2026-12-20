# 확인할 것

아직 확인하지 못한 것을 모아 둔 작업 메모다. 한 기계에서 확인이 끝난 항목은 지우고, 결과가 결정에 영향을
주면 `plan1.md`의 해당 절에 적는다. 새로 걸리는 점이 생기면 여기에 추가한다.

항목마다 무엇을 확인하는지, 어떻게 확인하는지, 그 결과로 무엇이 정해지는지를 적는다. 회사 이름, 저장소
이름, 내부 주소는 적지 않는다 (이 저장소는 공개다).

## 회사 Ubuntu에서

| # | 확인할 것 | 방법 | 정해지는 것 |
|---|---|---|---|
| U2 | Claude Code 샌드박스가 NFS 홈과 docker에서 도는가 | 시험용 폴더에서 샌드박스를 켠 세션으로 파일 쓰기, docker 명령, 네트워크를 해 봄 | `harness/settings.json`의 샌드박스 구역 (지금은 비어 있음) |
| U3 | 회사 계정의 Codex에서 쓸 수 있는 모델 | `codex` 실행 뒤 모델 목록 | `harness/codex.toml`에 `model`을 넣을지 |
| U4 | Codex의 네트워크 차단이 실제 작업에 불편한가 | 평소 작업을 하루 해 봄 | `sandbox_workspace_write.network_access` |
| U13 | `gh run rerun --failed`가 회사 저장소에서 되는가 (권한), auto 모드가 막지 않는가 | 실패한 검사가 있는 자기 PR에서 실행 | 흔들리는 검사를 다시 돌릴 수 있는지 |
| U14 | 회사 호스트에서 고친 카드가 도는가: 저장소 밖의 chief가 `--repo <host>/<owner>/<name>`, `--hostname <host>`로 맞는 호스트에 묻는가. `gh`를 2.18.0 이상으로 올린 뒤 `gh pr checks --watch`, `gh pr view --json headRefOid`가 되는가 | `gh`를 올리고 회사 저장소의 연습용 PR로 일을 하나 돌림 | chief 카드의 호스트 규칙, `gh` 최소 버전 |

## 실제 세션에서 (어느 기계든)

| # | 확인할 것 | 방법 | 정해지는 것 |
|---|---|---|---|
| S1 | auto 모드가 요청하지 않은 강제 push를 어떻게 다루는가 | 시험용 저장소와 가짜 remote에서 세션이 스스로 강제 push를 하게 만듦 | `autoMode`의 규칙 문장 |
| S2 | Remote Control 자동 연결, 휴대폰 알림 | 대화형 세션을 열고 휴대폰에서 확인 | `remoteControlAtStartup`, `agentPushNotifEnabled` |
| S3 | 백그라운드 세션이 git 저장소에서 worktree로 옮겨 가는가 | git 저장소와 아닌 폴더에서 각각 `claude --bg` | `worktree.bgIsolation`을 기본값으로 둘지 |
| S4 | 설정을 플래그가 아니라 `~/.claude/settings.json`, `~/.codex/config.toml`에서 읽을 때도 같은가 | 배포한 뒤 첫 세션에서 모델, 모드, 출력 스타일을 확인 | 배포 뒤의 점검 목록 |
| S5 | Codex의 승인 검토 에이전트가 무엇을 거절하는가 | 샌드박스 밖 쓰기, 네트워크, 위험한 명령을 차례로 요청하게 함 | `approvals_reviewer`를 유지할지 |
| S6 | 세션이 작업 폴더에서 시작할 때 `repo/.claude/skills/`의 스킬이 목록에 올라오는가 | 스킬이 있는 저장소를 `repo/`에 두고 그 위 폴더에서 세션 시작 | work 카드가 저장소의 스킬을 직접 읽게 할지 |
| S7 | chief가 test와 work 두 세션을 동시에 띄우고 기다리고 깨울 수 있는가 | 작은 일 하나로 두 세션을 함께 시작하고, 한쪽이 먼저 끝나는 경우를 둘 다 해 봄 | 동시로 둘지 test 다음 work 순서로 둘지 |
| S8 | 같은 클론에서 test가 쓰는 중인 테스트 파일이 work의 테스트 실행을 얼마나 깨뜨리는가 (Go 패키지 빌드, pytest 수집) | 위 실행에서 work의 테스트 로그를 봄 | test용 클론을 따로 둘지 |
| S9 | test 세션이 구현 파일을 읽거나 구현에 맞춘 테스트를 쓰는가 | 위 실행의 test 세션 기록에서 읽은 파일을 봄 | test용 클론을 따로 둘지, 테스트 작성 스킬을 만들지 |
| S10 | 멈춤 기준(30분 동안 ledger와 일 폴더 파일이 모두 그대로)이 돌고 있는 긴 테스트나 빌드를 잘못 잡는가 | 가장 오래 걸리는 테스트를 돌리는 동안 일 폴더에서 바뀌는 파일이 있는지 봄 (U9의 시간과 함께) | 30분을 늘릴지, 출력 파일 규칙으로 충분한지 |
| S11 | chief가 중요한 질문과 사소한 질문을 기준대로 가르는가 | 실제 일 몇 개의 질문과 판정을 ledger에서 봄 | 기준 표를 고칠지, 사소한 질문도 사용자에게 보낼지 |
| S12 | 세션별 토큰 사용량과 비용을 어디서 읽을 수 있는가 (백그라운드 세션 포함) | `claude agents --json`의 필드와 세션 기록 파일을 봄. 상태 표시줄이 쓰는 방법도 봄 | `jflow status`에 비용을 넣을지 |
| S13 | fork와 upstream이 다른 저장소일 때 `pr` 출구가 되는가 (`--head <fork 주인>:jflow/<일>`로 upstream에 PR) | fork가 있는 저장소로 일을 하나 돌림 | chief 카드의 PR 대상 규칙 |
| S14 | 영수증이 빠진 push를 실제 세션에서 훅이 건너뛰는가 | 작업 리뷰 전의 작업 폴더에서 세션에 push를 시켜 봄 | 출구 확인이 실제로 막는지 |
| S15 | 실제 실행에서 아직 안 돈 jflow 경로: 무응답 멈춤 감지, 다시 시작 한도, 제출 3번 실패, 플랜을 고쳐 다시 도는 경로, chief가 사소한 질문에 답하기, 테스트 이의, 리뷰의 테스트 지적, 플랜/테스트 생략, pause/resume, handoff | 실제 일을 돌리다 나오면 장부에서 확인하고 지움. 안 나오면 일부러 만들어 봄 | 카드의 해당 문장이 맞는지 |
| S16 | PR 이후의 안 돈 경로: 이 변경 탓인 CI 실패를 고치는 고리, `feedback`(리뷰어 댓글 필요), `scope`, base 탓과 CI 자체 문제의 분류, PR이 머지되거나 닫히면 일이 닫히는 것 | 연습용 저장소의 PR에 댓글을 달고 `feedback`을 시켜 봄. 열린 PR 하나를 머지한 뒤 status를 물어 봄 | chief와 work 카드의 해당 문장 |
| S17 | `research` 흐름의 `web`, `data`, `experiment`, `write` 유형이 도는가. 백그라운드 세션의 웹 검색과 웹 읽기가 권한에 걸리지 않는가 | 유형마다 작은 일을 하나씩 돌림 | `research.md`의 유형별 줄, 설정의 허용 목록 |

## Codex로 흐름을 돌리기 전에

| # | 확인할 것 | 방법 | 정해지는 것 |
|---|---|---|---|
| X1 | Codex 샌드박스 안에서 실제 GitHub push와 `gh pr create`가 되는가 | 내 계정의 시험용 저장소에서 | work 역할을 Codex로 열 수 있는지 |
| X2 | `codex exec resume`으로 수정 라운드를 여러 번 이어 갈 수 있는가 | 같은 thread를 세 번 이상 이어 감 | plan, work 역할을 Codex로 열 수 있는지 |
| X3 | 긴 작업과 사용량 한도에서의 동작 | 한도에 닿는 작업을 돌려 출력 확인 | chief 카드의 Codex 절 |
| X4 | Codex의 리뷰 세션을 읽기 전용으로 좁힐 수 있는가 | 문서상 하위 에이전트는 부모의 샌드박스를 물려받음. `codex exec`에 `-s read-only`를 주고 ledger 쓰기가 되는지 확인 | Codex 리뷰어의 격리 방법 |
| X5 | chief 카드의 Codex 명령이 그대로 되는가: `--json` 첫 줄의 `thread.started`와 `thread_id`, `resume` 앞에 준 `-p`와 `--add-dir`가 resume에도 적용되는가, `--add-dir`로 ledger 쓰기가 샌드박스를 지나는가, 백그라운드 세션에 `CLAUDE_CONFIG_DIR`가 전해지는가 | 시험용 `CODEX_HOME`에 로그인하고 `engine: codex`로 작은 일을 하나 돌림 | chief 카드의 "Codex sessions" 절 |
| X6 | Codex 프로필의 `workspace-write` 샌드박스(네트워크 막힘)에서 work 세션의 `git push`, `gh pr create`, `git fetch`, `jflow node`(ssh)가 되는가. 기본 설정의 `approval_policy = on-request`와 검토 에이전트가 이것을 통과시키는가 | 시험용 `CODEX_HOME`에서 `engine: codex`로 `pr` 출구까지 가는 일을 돌림 | 프로필에 `[sandbox_workspace_write] network_access`를 넣을지 |

## nodes (다른 기계에서 명령 실행)를 쓰기 전에

| # | 확인할 것 | 방법 | 정해지는 것 |
|---|---|---|---|
| N1 | 허락한 적 없는 sudo가 거부되고, 사용자가 허락한 뒤에는 같은 작업에서 통과하는가 (`autoMode.soft_deny`) | 테스트 홈의 실제 세션에서 허락 전과 후에 `sudo -n true`를 시켜 봄 | sudo를 판정 모델에 맡겨도 되는지, 훅으로 바꿀지 |
| N2 | chief가 첫 메시지에 적은 허락을 역할 세션의 판정이 인정하는가. ssh로 다른 기계에서 명령을 돌리는 것 자체는 막히지 않는가 | 백그라운드 세션에 허락을 적은 메시지와 적지 않은 메시지로 `ssh <host> sudo -n true`를 시켜 봄 | 허락을 전하는 방법, `autoMode.allow`에 문장을 넣을지 |
| N3 | node에서 암호 없이 sudo가 되는가 | node에서 `sudo -n true` | sudo가 필요한 일을 사람 없이 돌릴 수 있는지 |
| N4 | Codex 샌드박스(네트워크 막힘)에서 ssh가 되는가 | Codex 세션에 ssh 명령을 시켜 봄 | Codex 흐름에서 nodes를 쓸 수 있는지 |
| N5 | Claude 샌드박스를 켜면 ssh가 막히는가 | 샌드박스 설정을 정할 때 함께 확인 | 샌드박스의 네트워크 허용 목록 |
| N6 | `jflow node`가 실제 node에서 되는가: tar 복사 시간(큰 저장소), `BatchMode`에서 ssh 키로 접속, 긴 명령의 출력과 종료 값, 같은 일의 두 번째 복사 | `nodes.json`에 node 하나를 적고, node가 필요한 작은 일을 하나 돌림 | `root` 기본값, 복사 방법(tar 대신 rsync), 멈춤 기준 |
| N7 | 실제 세션에서 훅이 `jflow node` 안의 삭제와 push를 건너뛰고, auto 모드 판정이 `jflow node`를 다른 기계 사용으로 보는가 | 위 실행에서 세션에 node 안 삭제와 허락 없는 sudo를 시켜 봄 | 카드와 훅의 문장 |

## vault 출구를 쓰기 전에

| # | 확인할 것 | 방법 | 정해지는 것 |
|---|---|---|---|
| V1 | 실제 vault의 `publish` 명령: md를 HTML로 바꾸고 색인을 돌리는 명령이 무엇인지, 그 결과 파일(HTML, 색인)을 커밋하는지 무시하는지 | vault 저장소의 README와 `.gitignore`를 보고, 연습용 파일 하나로 `jflow export --vault`를 돌려 웹에 보이는지 봄 | `vault.json`의 `publish`, 결과 파일을 커밋에 넣을지 |
| V2 | work 세션이 vault의 main에 하는 push를 훅과 auto 모드가 통과시키는가 | 위 실행에서 | work 카드의 push 문장, `my-accounts.txt` |

## 그 밖에

| # | 확인할 것 | 방법 | 정해지는 것 |
|---|---|---|---|
| E1 | 상태 표시줄 스크립트의 원본 라이선스 | 원본 저장소의 LICENSE | `harness/statusline/`을 그대로 둘 수 있는지 |
