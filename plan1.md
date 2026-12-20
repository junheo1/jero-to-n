# Plan 1

`plan.md` 다음에 정할 것이다. "제안"은 아직 확정하지 않은 내용이다.

## 1. settings.json의 구역과 순서

JSON에는 주석을 달 수 없으므로 키의 순서로 구역을 나눈다.
아래에서 확정한 값이 `harness/settings.json`에 들어 있다.

순서: 모델 → 권한 → 환경 → 화면, 알림 → 훅

| 구역 | 키 |
|---|---|
| 모델 | `model`, `modelSettings` |
| 권한 | `permissions`, `autoMode` |
| 환경 | `env`, `worktree`, `cleanupPeriodDays` |
| 화면, 알림 | `theme`, `tui`, `statusLine`, `agentPushNotifEnabled` 등 |
| 훅 | `hooks` |

정할 것: 공식 문서의 항목을 구역별로 보고 정한다. 모델, 권한, 훅과 문맥, 세션과 알림과 Git과 기록, 화면과 터미널,
스킬과 플러그인과 MCP와 로그인은 확정하고 구현했다 (2026-12-18).
샌드박스는 회사 Ubuntu(NFS 홈, docker)에서 동작하는지 확인한 뒤에 정한다.

### 모델 구역 (확정)

| 키 | 값 |
|---|---|
| `model` | `opus` |
| `modelSettings` | `claude-opus-5-5`의 `effortLevel`을 `medium`으로 |
| `advisorModel` | `fable` |
| `language` | `korean`. Codex는 읽지 못하므로 `AGENTS.md`의 한국어 규칙도 남긴다 |
| `outputStyle` | `Brief`. 직접 만든 스타일 |

나머지 모델, 응답 항목은 넣지 않는다. `Brief`는 `harness/output-styles/brief.md`에 두고 내용은 아래와 같다.

```markdown
---
name: Brief
description: Decide small things alone, lead with the result, explain why in short
keep-coding-instructions: true
---

- Make routine decisions yourself and go on. Ask only when the choice is the
  user's to make: it changes the goal, or it is hard to undo.
- Start with the result or the answer. Leave out preamble, step-by-step
  narration and closing recaps.
- Then say in one to three short sentences why you did it this way, when the
  reason is not obvious. Name any decision you made for the user.
- Always show errors, failed tests, warnings and skipped work in full.
- Use a table to compare things. Give more detail only when asked.
```

### 권한 구역 (확정)

| 키 | 값 |
|---|---|
| `permissions.defaultMode` | `auto` |
| `permissions.denyInsteadOfPrompting` | `true`. 허락 창이 뜰 상황이면 막고 계속 진행한다. 선택지 질문 창과 plan 모드 전환 도구는 없어진다 |
| `permissions.deny` | `rm` 5개(이미 있음), `pkill -f` 2개. `sudo` 2개는 2026-12-20에 뺐다 (아래) |
| `autoMode` | 아래 규칙. 모든 목록에 `$defaults`를 넣어 기본 규칙을 유지한다 |

- 허용: `gh pr create`로 PR 열기(내 원격이 아닌 저장소도), 내 계정 원격의 작업 브랜치에 push와 강제 push
- 요청할 때만: 이 세션이 시작하지 않은 프로세스나 컨테이너 종료, 이슈·Jira·위키·Slack에 쓰기, PR 댓글·수정·닫기
- 항상 막음: 비밀값과 회사 비공개 파일을 외부로 전송

`ask`와 `allow`를 포함한 나머지 권한 항목은 넣지 않는다. 기본 자동 검사가 훅이 허용한 작업을 막는지 시험한다.

### 훅, 문맥 구역 (확정)

| 키 | 값 |
|---|---|
| `hooks` | 이미 있는 3개 |
| `autoCompactWindow` | `300000`. 지금의 `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=30`을 대신하므로 `env`는 넣지 않는다 |

나머지 훅, 자동화, 기억, 문맥 항목은 기본값을 쓴다. `skillListingBudgetFraction`과 `skillListingMaxDescChars`는
스킬을 고른 뒤, `workflowSizeGuideline`은 작업 흐름을 정할 때 다시 본다.

### 세션, 알림, Git, 기록 구역 (확정)

| 키 | 값 |
|---|---|
| `crossSessionInbound` | `"accept"` |
| `agentPushNotifEnabled` | `true` |
| `remoteControlAtStartup` | `true`. 휴대폰 알림은 Remote Control이 연결돼야 온다 |
| `awaySummaryEnabled` | `false` |
| `attribution` | `{"sessionUrl": false}`. AI 표시는 남기고 대화 주소만 뺀다 |
| `cleanupPeriodDays` | `180` |
| `feedbackSurveyRate` | `0` |

- `worktree.bgIsolation`은 넣지 않는다 (지금의 `"none"`을 뺀다). 기본값은 git 저장소면 백그라운드 세션이
  `.claude/worktrees/`의 worktree로 옮겨 가서 고치고, git 저장소가 아니면 그 폴더를 바로 고친다.
  문서로만 확인했으므로 구현 뒤에 실제로 돌려 본다.
- `autoUpdatesChannel`은 넣지 않는다 (기본 `latest`).
- 나머지 항목은 기본값을 쓴다. `teammateMode`는 작업 흐름을 정할 때 다시 본다.

### 화면, 터미널 구역 (확정)

| 키 | 값 |
|---|---|
| `theme` | `"dark-ansi"` |
| `tui` | `"fullscreen"` |
| `statusLine` | 지금의 명령. `statusline-command.sh`, `statusline.conf`, `ccusage-cache.sh`도 저장소로 옮긴다 |

- 나머지 항목은 기본값을 쓴다. `autoContinueAtUsageLimit`은 기본이 켜짐이라 한도에 걸려도 초기화 뒤 이어서 한다.
- 지금 파일의 `skipWorkflowUsageWarning`은 현재 문서에 없으므로 뺀다.

### 스킬, 플러그인, MCP, 로그인 구역 (확정)

| 키 | 값 |
|---|---|
| `disableClaudeAiConnectors` | `true`. claude.ai의 Gmail, Calendar, Drive 등 커넥터를 끈다. 훅은 Bash만 보므로 이 도구들을 막지 못한다 |

- 스킬을 고를 때(4번) 다시 볼 것: `syncClaudeAiSkills`(claude.ai 계정의 스킬을 받을지), `skillOverrides`
  (내장 스킬과 계정 스킬을 하나씩 끄기), `disableSkillShellExecution`(내 스킬이 `` !`명령` ``을 안 쓰면 `true`).
- `disableBundledSkills`는 넣지 않는다. `jreview`가 내장 `code-review`, `security-review`를 쓴다.
- 플러그인, 나머지 MCP, 로그인 항목은 넣지 않는다.

### 구현하고 확인한 것 (2026-12-18)

실제 Claude Code 2.1.348을 임시 폴더에서 돌렸다. 설정은 `--settings`로 넘겼다.

- 모델 `opus`, auto 모드, `Brief` 스타일이 적용되고 한국어로 답한다. claude.ai 커넥터 도구가 없다.
- `opus`가 `fable` advisor를 불러 답을 받았다.
- 로컬 가짜 원격에서 작업 브랜치 강제 push, `gh pr create`(가짜 gh), 파일 만들기는 실행됐다.
  upstream push, 브랜치 삭제, main 강제 push, `gh pr merge`는 훅이 막고 끝에 4건으로 보고했다.
- 상태 줄 스크립트는 예시 입력으로 한 줄을 그렸다. jflow 부분은 뺐다.

확인하지 못한 것: 사용자가 시키지 않은 강제 push를 auto 모드가 막는지, 백그라운드 세션의 worktree 동작,
Remote Control 자동 연결과 휴대폰 알림, Ubuntu.

## 2. Codex config.toml의 공통 값 (확정하고 구현, 2026-12-18)

`config.toml`에는 Codex가 프로젝트 신뢰 기록, 플러그인 등을 스스로 적으므로 커밋하지 않는다. 직접 정한 값만
`harness/codex.toml`에 적고, `deploy.sh`가 `scripts/merge_codex_config.py`로 그 값만 `codex/config.toml`에 넣는다.

| Claude에 넣은 것 | Codex 값 |
|---|---|
| effort `medium` | `model_reasoning_effort = "medium"` |
| `autoCompactWindow` | `model_auto_compact_token_limit = 300000` |
| auto 모드 | `sandbox_mode = "workspace-write"`, `approval_policy = "on-request"`, `approvals_reviewer = "auto_review"` |
| claude.ai 커넥터 끄기 | `[features] apps = false` |
| 알림 | `[tui] notifications = true` |

- `model`은 넣지 않는다. 지금 값 `gpt-6.1-sol`은 이 계정에서 "지원하지 않는 모델"로 거절됐다. 계정마다 쓸 수
  있는 모델이 다르므로 Codex의 기본값에 맡긴다.
- 넣지 않는 것: `sudo`와 `pkill -f` 금지 규칙(`rules` 파일), `auto_review.policy`(기본 정책 전체를 바꾼다),
  `notify`(이 컴퓨터의 경로가 들어 있다), `Brief` 말투(써 보고 거슬리면 `AGENTS.md`로 옮긴다).
- Codex에 대응이 없는 것: advisor, `language`, 커밋 문구, 기록 보관 일수, Remote Control과 휴대폰 알림.

확인한 것 (실제 Codex 0.164.0, 임시 폴더, 값은 `-c`로 전달):

- `--strict-config`에서 모든 값이 받아들여졌다.
- 작업 폴더 밖에 쓰기와 네트워크는 샌드박스가 막는다. Codex가 밖에서 실행하겠다고 요청하면 검토 에이전트가
  사람 없이 승인했다 (`touch`, `curl -sI https://example.com`).
- 훅은 전과 같이 upstream push, 브랜치 삭제, main 강제 push, `gh pr merge`를 막았다.
- 샌드박스의 기본 쓰기 가능 폴더는 작업 폴더, `/tmp`, `$TMPDIR`이다.

확인하지 못한 것: 검토 에이전트가 무엇을 거절하는지, 실제 GitHub로의 push(네트워크가 필요해 검토를 거친다),
대화형 화면에서의 동작, Ubuntu의 NFS와 docker.

## 3. 작업 흐름: jflow

이름은 `jflow`로 한다 (번호 없음). 예전 jflow는 이 브랜치에 가져오지 않았다.

### 확정한 것 (2026-12-20)

- 기반: v3 방식(chief 세션이 역할 세션을 띄우고 ledger를 읽어 판단)을 쓴다. Claude Code의 워크플로
  스크립트는 쓰지 않는다. Claude에 묶이고 도중에 끼어들 수 없어서다.
- 단계: 플랜, 플랜 리뷰, 작업, 작업 리뷰, 출구. 모든 흐름이 이 뼈대를 같이 쓴다. v3의 `impl`은
  `work`로 부른다. 작업이 코드 구현일 수도, 다른 일일 수도 있어서다. `code` 흐름은 작업과 나란히 테스트
  단계가 돈다 (아래 "테스트 단계").
- 흐름은 두 개다.

  | 흐름 | 결과물 | 유형 |
  |---|---|---|
  | `code` | 저장소의 커밋 | `feature`, `fix`, `refactor`, `perf` |
  | `research` | 문서 파일 | `web`, `code`, `data`, `experiment`, `write` |

- 유형은 등록할 때 붙이는 꼬리표다. 세션이 흐름 카드에서 읽는 줄만 바꾼다 (플랜에 쓸 것, 작업 방법,
  리뷰 기준). 프로그램은 유형에 따라 동작을 바꾸지 않는다.
- 누가 무엇을 하나.

  | 주체 | 하는 일 |
  |---|---|
  | chief | ledger를 읽고 다음 단계를 판단. 세션을 띄우고 기다리고 깨움. 질문 전달. 한도와 예외 처리 |
  | plan 세션 | 플랜 작성 |
  | test 세션 | `code` 흐름에서 플랜의 완료 기준을 검사하는 테스트를 쓰고 제출 |
  | work 세션 | 결과물을 만들고 제출 |
  | review 세션 | 판정 파일 작성. 라운드마다 새 세션. 읽기 전용 |
  | 확인 프로그램 | 관문과 현황 숫자. 다음 단계는 정하지 않는다 |

- 제출 관문: work 세션이 제출할 때마다 돈다 (첫 제출, 수정 뒤, rebase 뒤). plan 제출에는 없다.

  | 층 | 하는 일 | 유형에 따라 다른가 |
  |---|---|---|
  | 기본 검사 (스크립트 내장) | `code`: 커밋하지 않은 변경이 없고, 작업 브랜치이고, base 위에 커밋이 1개. `research`: 결과 파일이 있고 비어 있지 않음. 통과하면 커밋 SHA나 파일 해시를 기록 | 아니다 |
  | 검증 명령 (끼우는 것) | 결과물이 깨지지 않았는지. 유형을 인자로 받는다 | 그렇다 |

  | 결과 | 동작 |
  |---|---|
  | 기본 검사 실패, 검증 명령이 0이 아닌 값으로 끝남, 시간 초과 | 제출되지 않는다. work 세션이 같은 턴에서 고친다 |
  | 검증 0 | 제출된다. `verified{status: pass}` |
  | 명령 없음 | 제출된다. `verified{status: skipped}` |

  처음에는 종료 값 2를 `unknown`으로 보고 제출시키기로 했는데, 1단계를 만들며 바꿨다. 검증 명령이 저장소의
  테스트 명령 그대로라서 2가 실패를 뜻하는 도구가 있다 (`go test`의 빌드 실패, `pytest`의 실행 오류).
  `unknown`은 jverify처럼 2를 "사람이 봐야 함"으로 쓰는 명령을 끼울 때 다시 넣는다.
  | 실패 3번 | 제출을 막고 실패 보고를 남긴다 (매번 실패한 검사, 마지막 출력). 아래 "한도와 질문" |

- 출구 확인: `pr`은 `git push`와 `gh pr create`에서 훅이, `file`은 `jflow export`가 한다. `none`은 걸리는
  곳이 없고 `status`가 빠진 영수증을 표시한다. 영수증은 플랜 승인(플랜을 건너뛴 일은 제외), 그 커밋이나
  해시의 검증 기록, 그 커밋이나 해시의 작업 리뷰 승인이다. 유형과 무관하다.
- 검증이 `skipped`나 `unknown`인 결과물도 출구를 지난다. 그 사실을 PR 본문과 보고에 적는다.
- 훅이 일을 찾는 방법: `jflow clone`이 사본의 `.git` 안에 일 이름과 ledger 경로를 적은 표시 파일을 둔다.
  없는 저장소의 push는 지금처럼 처리한다.
- `research`의 근거 검사(링크, 인용 위치)는 첫 버전에 넣지 않는다. 4번에서 다룬다.
- jflow는 검증이 끼는 자리만 정한다. 무엇으로 검증할지(jverify의 확장)는 4번에서 다룬다.
- 작업 공간: `code` 흐름은 일마다 저장소를 따로 클론한다 (v3의 클론 스크립트). worktree는 쓰지 않는다.
  remote를 일마다 다르게 두고(origin은 fork, fork가 없으면 push 주소를 막음) 평소 쓰는 저장소와 완전히
  떼어 놓기 위해서다. 속도는 그 기계에 있는 저장소를 원본으로 클론해 줄인다.
- 출구는 네 가지이고 등록할 때 고른다. 여러 개를 함께 고를 수 있다.

  | 출구 | 하는 일 | 쓰는 흐름 |
  |---|---|---|
  | `none` | 결과물을 작업 폴더에 그대로 둔다 | 둘 다 |
  | `file` | 승인된 결과 파일을 지정한 경로로 복사한다 | `research` |
  | `vault` | 승인된 결과 파일을 ai-vault에 넣고 커밋과 push를 한다. 웹 게시를 겸한다 | `research` |
  | `pr` | 작업 브랜치를 fork에 push하고 PR을 연다 | `code` |

  `vault`는 12단계에서 만들었다 (제안, 확인 전).
- 유형에는 카드를 두지 않는다. 흐름 카드 안의 줄로 적고, 작업 방법이 길면 스킬을 가리킨다.
- `pr` 출구: 작업 리뷰가 승인되면 chief가 work 세션을 깨우고, work 세션이 push와 PR 열기를 끝까지 한다.

  | 순서 | 누가 | 하는 일 |
  |---|---|---|
  | 1 | chief | 작업 리뷰가 승인되면 work 세션을 깨운다 |
  | 2 | work | 작업 브랜치를 fork에 강제 push한다 (`--force-with-lease`) |
  | 3 | work | PR 제목과 본문을 쓰고 `gh pr create`를 실행한다 |
  | 4 | work | ledger에 `pr.opened{url, commit}`을 적고 턴을 끝낸다 |
  | 5 | chief | ledger를 읽고 일을 닫는다 |

  사용자에게 묻지 않는다. v3는 chief가 내용을 보여 주고 권한 창의 yes로 열었는데, 지금 설정에서는 창이
  뜨지 않고, 승인된 커밋인지는 훅의 출구 확인이 본다. PR을 원하지 않는 일은 출구를 `none`으로 등록한다.
- 커밋은 유형과 관계없이 base 위에 1개로 유지한다. 고칠 때는 amend한다.
- 카드 구성: 역할 카드 5장과 흐름 카드 2장으로 나눈다. 역할 카드에는 흐름이 달라도 같은 절차를, 흐름
  카드에는 흐름이나 유형에 따라 달라지는 기준을 적는다.

  | 카드 | 담는 것 |
  |---|---|
  | `jflow-chief` | ledger 표, 등록, 단계 진행, 세션 시작과 대기와 깨우기, 질문 전달, 사용자 명령, 결정, 제한 |
  | `jflow-plan` | 플랜 파일을 쓰고 제출하는 법, 수정 요청에 답하는 법, 질문하는 법, 제한 |
  | `jflow-test` | 읽을 플랜 절, 테스트를 쓸 때의 주의점, 제출하는 법, 이의에 답하는 법, 제한 |
  | `jflow-work` | 작업 폴더와 브랜치 규칙, 제출 관문을 부르는 법, 수정과 rebase, 출구 실행, 제한 |
  | `jflow-review` | 판정 파일 형식, High와 Low의 뜻, 2라운드 이후의 확인, 읽기 전용 제한 |
  | 흐름 카드 (`code.md`, `research.md`) | 앞머리: 작업 공간, 승인을 묶는 대상, 검증 명령, 출구, 유형 목록. 본문: `plan`, `test`(`code`만), `work`, `review`, `report` 절에 공통 줄과 유형별 줄 |

  역할 카드는 `harness/agents/`에, 흐름 카드는 `harness/jflow/flows/`에 둔다. chief가 세션을 시작할 때 첫
  메시지에 흐름 카드의 경로와 유형을 적는다.
- 확인 프로그램: `jflow` 명령 하나(Python 스크립트, 표준 라이브러리만, 3.9에서 동작)에 하위 명령을 둔다.

  | 하위 명령 | 누가 부르나 | 하는 일 |
  |---|---|---|
  | `clone` | chief | 일의 작업 사본을 만든다 |
  | `submit` | work 세션, test 세션 | work: 검증 명령을 돌리고, 통과하면 ledger에 `verified`와 `submitted`를 적는다. test: 테스트 파일의 해시와 실행 명령을 적는다 |
  | `check-exit` | push 훅 | 내보내려는 결과물에 플랜 승인, 검증 통과, 작업 리뷰 승인이 있는지 확인한다 |
  | `export` | work 세션 | `file` 출구. 확인한 뒤 지정한 경로로 복사한다 |
  | `status` | chief, 사용자 | 단계, 라운드 수, 남은 한도, 승인된 결과물, 빠진 영수증 |

  1단계에서 정해진 세부 (`harness/jflow/jflow.py`):
  - ledger의 줄은 `t`, `by`, `job`, `kind`를 갖는다 (v3의 `plan` 자리가 `job`).
  - `clone`은 정책 파일을 읽지 않는다. 원본, base, fork는 chief가 인자로 준다. 표시 파일은
    `repo/.git/jflow.json`이고 일 이름, ledger 경로, 브랜치(`jflow/<일>`), base를 담는다.
  - test 세션은 `jflow submit --step test --cmd <명령> <파일...>`로 제출한다. 스크립트가 플랜 문서를
    읽지 않으므로 파일과 명령은 세션이 인자로 주고, 플랜과 같은지는 리뷰가 본다.
  - work의 `submit`이 쓰는 줄: 통과하면 `verified`와 `submitted`, 실패하면 `submit.failed`, 3번째 연속
    실패에서 `submit.blocked`와 `out/submit-failures.md`. chief가 `submit.reset`을 적으면 다시 열린다.
  - `submit`의 종료 값: 0 제출됨, 1 검사 실패, 3 연속 실패로 닫힘, 4 테스트가 아직 제출되지 않음.
  - 리뷰의 `review.done` 줄은 `verdict`(`approve`, `changes`)를 갖고, 작업 리뷰는 본 `commit`도 적는다.
  - 2단계: 출구 확인은 따로 훅을 두지 않고 `guard_git_push`가 한다. `.git/jflow.json`이 있는 저장소에서
    push나 `gh pr create`가 나오면 `jflow check-exit --exit pr`을 부르고, 영수증이 빠졌으면 그 명령을
    건너뛴다. 확인하는 커밋은 지금 체크아웃된 것이 아니라 일의 브랜치(`jflow/<일>`)의 끝이다. 일이 `pr`
    출구로 등록되지 않았어도 건너뛴다 (`job.added`의 `exit` 목록). 확인 스크립트를 못 돌리면 건너뛴다.
    `--dry-run` push와 읽기 명령은 확인하지 않는다.
  - 2단계까지 401줄이다. 500줄 한도까지 99줄이 남았고 `export`, `research`의 제출, `--stats`가 남아 있다.

  다음 단계 결정, 세션 관리, 일반 ledger 줄 쓰기는 하지 않는다. 새 기능은 카드에 넣고 스크립트에는 두
  관문의 확인만 넣는다. 클론을 포함해 500줄을 넘으면 멈추고 다시 본다.
- 엔진: chief는 Claude로 고정한다. plan, work, review 세션은 일마다 전부 Claude이거나 전부 Codex이고,
  한 일 안에서 섞지 않는다. 다른 회사 모델의 교차 리뷰는 두지 않는다. 흐름 카드, 역할 카드의 본문,
  `jflow` 스크립트, ledger, 훅은 엔진과 무관하게 하나만 둔다. 역할 카드는 원본 하나에서 Codex용 파일도
  만들어 설치한다. 첫 버전은 Claude 흐름만 만들고, Codex 흐름은 `to-check.md`의 X 항목을 확인한 뒤 연다.
- 확인하지 못한 것과 걸리는 점은 저장소 맨 위의 `to-check.md`에 모으고, 확인한 항목은 지운다.
- PR: 작업 중인 저장소에 PR에 관한 스킬, `AGENTS.md`, PR 템플릿이 있으면 그것을 먼저 따른다. 강제하지
  않고 work 카드의 문장으로 둔다. 저장소의 규칙이 훅이나 auto 모드 규칙과 부딪치면 훅과 규칙이 이긴다.
- 테스트 단계 (`code` 흐름): 플랜 리뷰가 승인되면 test 세션과 work 세션이 같은 클론에서 동시에 시작한다.
  구현한 쪽이 자기 테스트를 쓰고 자기가 통과시키는 v3의 약점을 없애기 위해서다.

  ```
  plan → plan-review ─┬→ test ─ 테스트 제출 ─┐
                      └→ work ─ 구현 ────────┴→ 제출 관문 → work-review → exit
  ```

  - 플랜은 세 절로 쓴다. 플랜 리뷰는 완료 기준이 적힌 경계만으로 테스트할 수 있는지도 본다.

    | 절 | 내용 | test가 읽나 | work가 읽나 |
    |---|---|---|---|
    | 공통 | 목표, 경계(이름, 입력, 출력, 오류), 번호를 붙인 완료 기준 | 예 | 예 |
    | `test` | 테스트 파일 경로, 도구와 실행 명령, 수준, 써도 되는 대역, 테스트할 수 없는 기준 | 예 | 예 |
    | `work` | 파일별 변경 내용, 내부 설계, 위험 | 아니오 | 예 |

    경계는 테스트가 닿는 바깥쪽만 적는다. 내부 함수와 구조는 work가 정한다.
  - test 세션은 플랜에 적힌 테스트 파일만 쓰고 커밋하지 않는다. `submit`으로 그 파일들의 해시와 실행
    명령을 ledger에 적는다.
  - work 세션은 그 파일들을 바꾸지 않고 구현과 함께 한 커밋에 담는다. work의 `submit`은 해시를 비교하고
    명령을 돌린다. 테스트가 아직 제출되지 않았으면 제출을 받지 않는다. 내부 함수의 단위 테스트는 work가
    다른 파일에 쓸 수 있다.
  - 검증 명령은 플랜의 `test` 절에 적힌 명령이다. 플랜이 테스트할 수 없다고 적은 일은 테스트 단계를
    건너뛰고 검증이 `skipped`로 남는다.
  - 테스트가 틀렸다고 보면 work가 질문을 올리고, test 세션이 플랜만 보고 판단해 고친 뒤 다시 제출한다.
  - 테스트 작성법은 스킬로 두지 않고 `jflow-test` 카드의 주의점 몇 줄로 둔다: 완료 기준 하나에 테스트
    하나, 플랜에 적힌 경계만 사용, 구현과 diff는 읽지 않음, 기대값은 손으로 구한 고정값, 내부 구조가
    아니라 동작을 검사, 스크립트와 설정은 실행해서 검사, mock 자체를 검사하지 않음, 저장소의 기존 테스트
    도구를 따름. 실제로 돌려 보고 테스트 품질이 나쁘면 그때 스킬을 만든다 (superpowers의
    `writing-good-tests.md`, MIT).
  - 잃는 것: 클론이 하나라서 test가 구현을 보지 않는 것은 카드 문장으로만 지켜지고, 테스트가 구현 전에
    실패하는지는 확인하지 못한다. 둘 다 작업 리뷰에 맡긴다. test가 구현을 베끼는 일이 보이면 test용
    클론을 따로 둔다.
  - `research` 흐름에는 테스트 단계가 없다.
  - 유형별 차이는 흐름 카드 `code.md`의 `test` 절에 유형별 줄로 적는다. 프로그램은 유형을 보지 않는다.

    | 유형 | test 세션이 쓰는 것 | 구현 전의 상태 |
    |---|---|---|
    | `feature` | 완료 기준마다 새 테스트 | 실패 (새 이름이 없어 빌드 오류일 수 있음) |
    | `fix` | 버그를 재현하는 테스트 | 실패 |
    | `refactor`, `perf` | 기존 테스트가 동작을 덮지 못하는 곳만 보충. 다 덮여 있으면 쓰지 않고 그렇게 적음 | 통과 |

    검증 명령에는 새 테스트와 함께 건드린 부분의 기존 테스트를 넣는다. 범위(건드린 부분만, 또는 전체)는
    플랜이 테스트 시간을 보고 정한다. `perf`의 측정은 관문에 넣지 않는다. 숫자가 실행마다 흔들려서다.
    work가 플랜에 적힌 방법으로 전후를 측정해 보고에 적고 review가 본다.
  - 테스트 수정 왕복에는 따로 한도를 두지 않는다. 같은 완료 기준에 대한 두 번째 이의는 test가 아니라
    plan에게 간다 (기준이 모호하다는 뜻). 그래도 풀리지 않으면 제출 실패 3번에 걸려 플랜으로 돌려보낸다.
  - 승인된 플랜의 공통 절(경계, 완료 기준)을 plan이 고치면 플랜 리뷰를 한 번 더 거친다. `test`나 `work`
    절만 고치면 거치지 않는다.
  - 작업 리뷰는 테스트도 본다: 완료 기준마다 테스트가 있는지(없으면 이유), 기준을 어긴 구현을 잡는지
    (구현을 머릿속으로 바꿔 봄), 구현에 맞춘 테스트가 아닌지(기대값이 고정값인지, 내부 구조나 mock을
    검사하지 않는지). 리뷰의 지적마다 대상(`work` 또는 `test`)을 적고, chief가 해당 세션을 깨운다. 테스트
    지적도 작업 리뷰의 한 라운드로 센다. 테스트만 리뷰하는 단계는 두지 않는다.
- 단계 생략: 등록할 때 사용자가 고른다. chief는 스스로 생략하지 않는다.

  | 선택 | 뜻 | 따라오는 것 |
  |---|---|---|
  | (없음) | 전부 돈다 | |
  | 플랜 생략 | 스펙을 플랜으로 쓴다 | 스펙에 경계와 완료 기준이 없으면 테스트 단계도 생략된다 |
  | 테스트 생략 | test 세션을 띄우지 않는다 | 검증이 `skipped`로 남고 PR 본문에 적힌다. 플랜이 다른 검증 명령을 적었으면 그것을 쓴다 |
  | 플랜까지만 | 플랜 리뷰가 승인되면 끝난다 | 출구는 `none` |

  작업 리뷰와 제출 관문의 기본 검사는 생략할 수 없다. PR을 열지 않는 일은 출구를 `none`으로 등록한다.
- 한도와 질문 (사람 없이 돌릴 때의 동작). 결정 종류와 `ask`/`chief`/`rule` 값은 정책 파일에 두지 않고,
  한도 숫자만 둔다. 한도에 걸리면 질문을 만들지 않고 그 일을 멈추고 보고한다. 멈추는 것은 그 일
  하나이고 다른 일은 계속 돈다.

  | 지점 | 동작 |
  |---|---|
  | 세션 멈춤: 30분 동안 ledger에 새 줄이 없고 일 폴더의 파일도 바뀌지 않음 | 자동으로 다시 시작 |
  | 한 단계의 다시 시작이 3번째 필요해짐 (2번까지 함) | 그 일을 멈추고 보고 |
  | 플랜 리뷰가 4번째에도 High를 냄 (리뷰는 한 단계에서 최대 4번, 수정 요청 3번까지) | 그 일을 멈추고 보고. 일 전체의 한도는 두지 않는다 |
  | 작업 리뷰가 4번째에도 High를 냄 | 플랜으로 돌려보낸다 (아래) |
  | work 제출 3번 실패 | 플랜으로 돌려보낸다 (아래) |
  | 중요한 질문 | 사용자에게 묻고 그 세션만 세워 둔다 |
  | 사소한 질문 | chief가 질문에 적힌 추천안으로 답하고 "가정한 것"으로 PR 본문과 보고에 적는다 |
  | 머지, 다른 기계 사용 확인, 정책 변경 | 항상 사용자 |

  - 플랜으로 돌려보내기: chief가 plan 세션을 깨워 근거를 준다 (제출 실패면 실패 보고, 리뷰 한도면 리뷰 파일
    전부와 work의 수정 기록). plan 세션이 원인을 가려 둘 중 하나를 적는다.

    | plan의 판단 | 그다음 |
    |---|---|
    | 플랜을 고친다 | 플랜 리뷰를 거쳐 test와 work를 깨운다. 기존 커밋을 살릴지 새로 구현할지는 고친 플랜에 적는다. 경계가 바뀌었으면 test가 테스트를 고친다 |
    | 플랜 문제가 아니다 (환경 문제, 리뷰와 작업의 의견이 갈림, 지적이 줄어드는 중) | 그 일을 멈추고 보고 |

    원인이 무엇이든 한 일에서 1번만 한다. 돌려보낸 뒤에는 제출 실패와 리뷰 횟수를 0부터 다시 세고, 또
    한도에 걸리면 멈추고 보고한다. 같은 플랜으로 처음부터 다시 구현하는 길과 한도를 넘어 계속 도는 길은
    두지 않는다. 사용자가 보고를 보고 계속하라고 하면 이어 간다.
  - 제출 실패와 수정 요청은 따로 센다. 제출 실패는 관문(기본 검사, 검증 명령)에서 막힌 횟수이고 리뷰에
    닿기 전의 일이다. 제출이 한 번 통과하면 0으로 돌아간다. 수정 요청은 리뷰가 고치라고 한 횟수다.
  - 오래 걸리는 명령은 출력을 `out/` 아래 파일로 남기게 카드에 적는다. 돌고 있는 테스트나 빌드가 멈춤으로
    잡히지 않게 하기 위해서다.
  - 사실(스펙, 코드, 사용자가 전에 한 말)로 답할 수 있는 질문은 chief가 답하고 결정으로 치지 않는다.
  - 중요한 질문의 기준. 질문하는 세션이 질문 파일에 답에 따라 바뀌는 절을 적고, chief가 확인한다.
    애매하면 중요로 본다.

    | 판정 | 조건 |
    |---|---|
    | 중요 | 답에 따라 플랜의 공통 절이 바뀐다 (무엇을 만드는지, 경계, 완료 기준). 플랜이 아직 없으면 공통 절에 적을 내용이 달라지는지로 본다 |
    | 중요 | 플랜 밖에 영향이 있다: 새 의존성, 스펙 범위 밖의 파일 변경, 권한이나 비밀값, 데이터 삭제, 다른 기계 사용 |
    | 중요 | 스펙끼리, 또는 스펙과 코드가 모순된다 |
    | 사소 | 그 밖의 전부: 내부 구조, 이름, 파일 위치, 결과가 같은 방법 중 선택, 테스트 도구의 세부 |

    `research` 흐름은 공통 절을 질문, 범위, 결론의 기준으로 읽는다.
  - 플랜 단계의 질문으로 일이 서는 것을 줄이려고, chief는 등록할 때 스펙에 빠진 결정을 미리 묻는다.
  - 보고 순서: 기다리는 질문, 멈춘 일, 가정한 것, 끝난 일.
- v3의 부가 기능 중 남기는 것.

  | 기능 | 하는 일 | 결정 |
  |---|---|---|
  | `status`, `pause`/`resume`, `cancel` | 현황, 세워 두기, 닫기 | 유지 |
  | `rebase` | base가 움직였거나 PR이 충돌할 때 work를 깨워 rebase하고 다시 리뷰 | 유지 |
  | `scope` | 스펙이 바뀌면 옛 스펙을 보관하고 첫 단계부터 다시 | 유지 |
  | 동시 세션 수, 사용량 한도 대기 | 모델별 동시 세션 수를 제한하고 한도가 풀릴 때까지 기다림 | 유지 |
  | 역할별 모델과 노력 수준 | 정책 파일에 적음 | 유지. test 역할 추가 |
  | `handoff` | chief를 바꿀 때 ledger에 없는 것을 파일로 넘김 | 유지 |
  | `bugs` | jflow 자체가 잘못되면 파일로 기록 | 유지 |
  | overlay | 기계마다 두는 로컬 파일로 저장소별 기본값(클론 원본, base, fork)과 nodes를 덧붙임 | 유지. 회사 저장소와 기계의 이름을 이 저장소에 적지 않기 위해서다. 파일의 위치와 만드는 방법은 5번에서 |
  | `reviewer`, `change` | 도중에 모델이나 흐름을 바꿈 | 한 줄로 합침. `reviewer`의 `codex` 선택은 없앰 (한 일은 한 엔진) |
  | nodes | 다른 기계에 ssh로 명령 실행. sudo는 일마다 사용자가 허락 | 유지 |
  | ext | 확장 파일이 chief 카드에 내용을 덧붙임 | 뺌. 새 기능은 카드에 넣는다 |

  nodes의 사용 확인은 등록할 때 받는다. 도중에 새 기계가 필요해지면 중요한 질문이다.
- sudo: 무조건 막지 않는다. `permissions.deny`에서 빼고 `autoMode.soft_deny`에 둔다 (이 기계에서든 ssh
  너머에서든, 사용자가 요청했거나 지금 작업에 대해 허락했을 때만). 허락한 적이 없으면 거부되고 세션이
  사용자에게 묻는다. 허락한 뒤에는 그 작업에서 묻지 않는다. jflow에서는 chief가 등록할 때 node와 sudo
  사용을 묻고 ledger에 적은 뒤, 역할 세션의 첫 메시지에 허락된 node와 sudo 여부를 적는다. 도중에
  필요해지면 중요한 질문이다. 허락은 그 일 하나에만 해당한다. 글자 맞춤 금지에서 판정 모델의 판단으로
  바뀌므로 보장은 약해진다. 판정이 자주 틀리면 훅(`guard_*`)으로 바꾼다.
- 측정: 사람 없이 얼마나 잘 도는지를 ledger의 줄을 세어 본다. 새로 모으는 자료는 없다.

  | 묶음 | 숫자 |
  |---|---|
  | 리뷰 (가장 먼저 본다) | 단계별 리뷰 라운드 수, 첫 리뷰에서 승인된 비율, 라운드별 High 수와 대상(`work`, `test`) |
  | 사람의 개입 | 등록한 뒤 사용자가 끼지 않고 출구까지 간 일의 비율, 중요한 질문 수, 한도에 걸려 멈춘 횟수, 도중의 사용자 명령 수 |
  | chief의 가정 | 사소한 질문에 chief가 대신 답한 횟수 |
  | 헛돈 정도 | 제출 실패 수, 다시 시작 수, 플랜으로 돌려보낸 횟수, 테스트 이의 수 |
  | 시간 | 일 전체와 단계별로 걸린 시간 |
  | 관문 | 제출 관문과 출구 확인이 막은 횟수, 검증 결과의 분포 (`pass`, `unknown`, `skipped`) |
  | 결과 (참고) | PR의 상태. 대부분 머지되므로 좋고 나쁨을 가르는 숫자로 쓰지 않는다 |

  `jflow status <일>`이 일 하나의 숫자를, `jflow status --stats`가 닫힌 일들을 모아 흐름별, 유형별 표를
  보여 준다. 읽지 못한 ledger 줄은 건너뛰고 그 수를 함께 보여 준다. 숫자로 잡히지 않는 것은 `bugs` 파일과
  "가정한 것" 목록으로 본다. 첫 버전에 넣지 않는 것: 토큰과 비용(읽을 곳을 확인한 뒤), chief의 가정이
  맞았는지(사람만 안다), 카드를 고친 전후를 비교할 고정된 시험 과제(4번에서).
- PR을 연 뒤: 일을 닫지 않고 "PR 열림"으로 둔다. `status`가 `gh`로 읽어 머지되었거나 닫혔으면 그때 닫는다.

  | 신호 | 대응 |
  |---|---|
  | CI 실패 | 자동 (아래 고리). 한 일에서 2번까지 고치고, 넘으면 멈추고 보고 |
  | 충돌 | 사용자의 `rebase` 명령 |
  | 리뷰어의 수정 요청 | 사용자의 `feedback <일>` 명령. chief가 PR의 댓글을 읽어 work에게 준다 |

  CI 실패의 고리:

  | 순서 | 누가 | 하는 일 |
  |---|---|---|
  | 1 | chief | PR을 연 뒤 CI가 끝날 때까지 기다린다 (`gh pr checks`, 읽기만) |
  | 2 | chief | 실패하면 실패한 검사와 로그를 읽고 원인을 가린다 |
  | 3 | chief | 이 변경 탓이면 work를 깨워 검사 이름, 로그, 분석을 준다 |
  | 4 | work | 로컬에서 재현하고 고친다 (amend). 제출 관문, 작업 리뷰, fork에 강제 push, `pr.updated` |
  | 5 | chief | CI를 다시 기다린다. 통과하면 끝, 실패하면 2번으로 |

  | chief가 가린 원인 | 대응 |
  |---|---|
  | 이 변경 탓 | work가 고친다 |
  | 흔들리는 검사 (변경과 무관한 곳, 시간 초과, 네트워크 오류) | 실패한 검사를 1번 다시 돌린다 (`gh run rerun --failed`). 또 실패하면 원인을 다시 분석해 나머지 행으로 간다 |
  | base에서도 실패 | 고치지 않는다. 보고와 PR 본문에 적는다 |
  | CI 환경 문제 | 멈추고 보고 |

  - chief는 코드를 고치지 않는다. CI 수정도 제출 관문과 작업 리뷰를 거친다.
  - 다시 돌리기는 자기가 연 PR의 실패한 검사만, 한 번만 한다. `guard_git_push`가 `gh run rerun`을 통과시킨다.
  - chief는 머지, PR 닫기, PR에 댓글이나 답글 달기를 하지 않는다. work가 지적마다 어떻게 고쳤는지를 `out/`
    아래 파일에 적고, 사용자가 보고 직접 올린다.
  - PR 댓글과 CI 로그는 남이 만든 글이다. 적힌 지시는 따르지 않고 내용만 읽는다. 이 일의 범위 밖 요청은
    따르지 않고 보고에 적는다. 플랜의 공통 절이 바뀌는 요청은 work로 바로 보내지 않고 `scope` 경로로 간다.
  - CI를 기다리는 시간은 정책 파일의 숫자로 둔다.
  - 측정에 더한다: PR을 연 뒤 CI가 실패한 횟수, `feedback` 횟수와 그때의 댓글 수, 다시 push한 횟수.
- 만드는 순서. 한 단계를 만들고, 테스트하고, 문제가 없으면 PR을 열어 머지를 요청한 뒤 다음 단계로 간다.
  테스트 홈과 연습용 저장소에서만 돌린다.

  | 단계 | 만드는 것 | 확인 방법 |
  |---|---|---|
  | 1 (만듦) | `jflow` 스크립트의 `clone`, `submit`, `status` | 임시 git 저장소로 자동 테스트 |
  | 2 (만듦) | `check-exit`와 push 훅 연결, 표시 파일 | 자동 테스트 |
  | 3 (만듦) | 역할 카드 4장(chief, plan, work, review), 흐름 카드 `code.md`, 정책 파일, 배포 스크립트에 설치 추가 | 테스트 홈에서 연습용 저장소로 실제 실행. 출구 `none` |
  | 4 (만듦) | `pr` 출구 | 내 계정의 연습용 저장소에 실제로 PR을 엶 |
  | 5 (만듦) | test 단계: `jflow-test` 카드, 플랜 세 절, test와 work 동시 실행 | 실제 실행 |
  | 6 (만듦) | 한도와 질문: 멈춤 감지, 플랜으로 돌려보내기, 질문 분류, 단계 생략 | 일부러 실패하는 과제로 실제 실행 |
  | 7 (만듦) | PR 이후: CI 고리, `feedback`, `rebase` | CI가 있는 연습용 저장소 |
  | 8 (만듦) | `research` 흐름: `research.md`, `export` | 실제 실행. 출구 `file` |
  | 9 (만듦) | `status --stats` | 앞 단계에서 쌓인 ledger |
  | 10 (만듦, 확인 전) | nodes | 회사에서 |
  | 11 (만듦, 확인 전) | Codex 흐름: 역할 카드의 Codex용 빌드 | Codex로 실제 실행 |
  | 12 (만듦, 확인 전) | `vault` 출구 | 회사에서 |

### 3단계에서 정해진 세부 (2026-12-20)

- 카드는 설정 폴더를 `~/.claude`로 적지 않고 `${CLAUDE_CONFIG_DIR:-$HOME/.claude}`로 찾는다. 테스트 홈에서도
  같은 카드가 돈다.
- 설치는 링크 둘이다: `claude/agents -> ../harness/agents`, `claude/jflow -> ../harness/jflow`.
  `scripts/deploy.sh`는 `claude/` 폴더 전체를 링크하므로 고치지 않았다.
- chief의 홈 폴더(chief를 여는 폴더)에 `ledger.jsonl`이 생긴다. 그 폴더에 `policy.json`이 있으면 저장소의
  기본 정책 대신 쓴다. 기계별 파일의 최종 위치는 5번 항목에서 정한다.
- 이 단계의 한계: 출구는 `none`뿐이고, test 단계는 항상 건너뛴다(`skip`에 `test`가 들어감).
- 새 컴퓨터에서 한 번 할 일: 설정 폴더에 로그인하고, chief의 홈 폴더와 작업 폴더(`work_root`)의 위 폴더를
  신뢰하는 폴더로 수락한다. 백그라운드 세션은 신뢰하지 않은 폴더에서 시작을 거부한다. 위 폴더를 수락하면
  아래 폴더에도 적용된다.
- 실제 실행 한 번(테스트 홈, 연습용 Python 저장소, 함수 하나 추가): 6분 30초, 역할 세션 4개, 리뷰는 두
  단계 모두 1라운드에 승인, 제출 실패 0회. 사람이 끼어들지 않았다. 고친 것: 리뷰 파일 이름을
  `review-plan-<round>.md`, `review-work-<round>.md`로 카드에 못박았다.
- 이 실행으로 확인하지 못한 것: 수정 요청이 나오는 라운드, 세션을 깨우는 경로, 멈춤 감지와 다시 시작,
  질문, pause/resume/cancel, handoff. 6단계에서 일부러 실패하는 과제로 확인한다.

### 4단계에서 정해진 세부 (2026-12-20)

- 출구를 말하지 않고 등록하면 fork가 있을 때 `pr`, 없을 때 `none`이다. PR은 upstream이 있으면 upstream에,
  없으면 fork 자신에게 base 브랜치로 연다. PR을 열기 전에 다시 묻지 않으므로 chief가 등록할 때 어디에
  열리는지 말한다.
- chief는 `pr.opened`를 읽은 뒤 `gh pr view`로 PR이 열려 있고 head가 승인된 커밋인지 확인한다.
- PR을 연 뒤에도 일은 닫지 않고 "PR 열림"으로 둔다. 사용자가 상태를 물을 때 PR이 머지됐거나 닫혔으면
  `job.closed{reason: merged | pr closed}`를 적는다.
- push나 PR 열기가 막히면 work는 다른 방법을 쓰지 않고 `exit.failed{detail}`을 적는다. chief가 원인을 보고
  한 번 더 깨우거나 일을 멈춘다.
- `jflow status`에 PR 주소 줄이 생겼다. PR이 예전 커밋의 것이면 그렇게 표시한다.
- 실제 실행 한 번(테스트 홈, 내 계정의 비공개 연습용 저장소): 5분, 리뷰는 두 단계 모두 1라운드 승인,
  작업 리뷰 승인 뒤 work 세션을 깨우는 경로가 처음 돌았고(같은 세션으로 이어짐), push와 PR 열기가 훅을
  지나 실제 PR이 열렸다. PR의 head는 승인된 커밋과 같았다.
- 확인하지 못한 것: fork와 upstream이 다른 저장소인 경로, 영수증이 빠진 push를 실제 세션에서 훅이
  건너뛰는 것(훅 프로세스 단위로는 2단계에서 확인함), `exit.failed` 경로.

### 5단계에서 정해진 세부 (2026-12-20)

- 플랜 파일의 절 이름은 `## Common`, `## Test`, `## Work`이고 이 순서다. test 세션은 `## Work` 앞까지만 읽는다.
  테스트할 수 없는 일은 플랜이 `Test: none`이라고 적고, chief가 `test.skipped`를 적은 뒤 work만 띄운다.
- test 세션은 테스트를 작업 폴더에서 돌리지 않는다(work가 같은 폴더를 고치는 중이다). base 코드를
  `out/base`에 풀고 거기에 테스트를 넣어 돌린다. `feature`와 `fix`는 새 테스트가 거기서 실패해야 하고,
  `refactor`와 `perf`는 통과해야 한다. "구현 전에 실패한다"가 카드 문장만이 아니라 실제 확인이 됐다.
- work가 테스트보다 먼저 끝나면 `waiting{reason: tests}`를 적고 멈춘다. `tests.locked`가 생기면 chief가 깨운다.
- 작업 리뷰는 지적마다 `[work]`나 `[test]`를 붙이고, `review.done`에 `targets`를 적는다. `test`가 있으면
  chief가 test 세션을 먼저 깨우고, 새 `tests.locked` 뒤에 work를 깨운다.
- work가 테스트에 이의를 내는 방법은 질문이다 (`to: test`, `criterion`). 같은 기준의 두 번째 이의는 plan이 답한다.
- test 역할의 모델은 work와 같게 두었다 (opus, medium).
- 실제 실행 한 번(연습용 저장소, `merge_ranges` 추가, 기준 7개): 5분 30초. 플랜이 세 절로 나왔고, test와
  work가 동시에 떴고, test는 `## Work`를 읽지 않고 테스트 18개를 써서 base 사본에서 18개가 모두 실패하는
  것을 본 뒤 기록했다. work는 테스트 파일을 건드리지 않았고(리뷰가 해시를 대조함), 리뷰는 코드를 일곱
  가지로 망가뜨려 테스트가 잡는지 확인했다. 두 리뷰 모두 1라운드 승인.
- 확인하지 못한 것: work가 테스트를 기다리는 경로, 테스트에 대한 이의, 리뷰가 테스트를 지적하는 라운드,
  승인 뒤 플랜이 바뀌는 경로, `fix`/`refactor`/`perf` 유형, `Test: none`. 6단계의 실패 과제에서 일부를 본다.

### 6단계에서 정해진 세부 (2026-12-20)

- 플랜으로 돌려보낼 때 chief가 근거를 `out/returned.md`에 쓰고 `plan.returned{reason}`을 적는다. plan은 플랜을
  고쳐 다시 제출하거나(`## Revision` 절에 바뀐 것과 커밋을 유지할지 적음), `out/plan-kept.md`와 `plan.kept`를
  적는다. `plan.kept`나 두 번째 돌려보내기는 멈춤이다.
- 사소한 질문에 chief가 답하면 `answer{from: chief}`와 `out/assumptions.md` 한 줄이 남는다. work가 PR 본문의
  "Assumptions"에 그 파일을 옮긴다. 사용자의 답이 명세를 바꾸면 `spec.md`의 `## Decisions`에 더한다.
- 질문 파일에는 플랜의 어느 절이 바뀌는지와 플랜 밖에 미치는 것을 적는다. chief가 그것으로 분류한다.
- 플랜까지만: `job.added`에 `plan_only: true`, 플랜 리뷰 승인 뒤 `job.closed{reason: plan only}`.
- `jflow status`는 멈춘 일, 돌려보낸 사유, 사용자를 기다리는 질문 번호를 보여 준다. `job.added` 줄이 있는
  일만 보여 준다(깨진 줄이 가짜 일을 만들지 않게).
- work는 테스트가 아직 기록되지 않았으면 20초 간격으로 2분까지 다시 제출해 보고, 그래도 없으면 기다림을
  적는다. 깨우는 데 45초쯤 드는 것을 줄이기 위해서다.
- 실제 실행(테스트 홈, 리뷰 한도를 2로 낮춤, 과제 셋을 한 chief가 동시에):
  - 리뷰가 매 라운드 High를 내게 한 과제: 수정 라운드, work 깨우기, 한도, 플랜으로 돌려보내기, plan의
    "플랜 문제가 아님", 멈춤 보고가 차례로 돌았다.
  - 명세가 모순된 과제: plan 세션을 일부러 죽이자 22초 뒤 다시 시작했고, plan이 낸 질문을 chief가 중요한
    질문으로 분류해 대신 답하지 않았다. 다른 과제는 계속 갔다. 답을 넣자 같은 plan 세션이 이어서 플랜을
    썼고, `fix` 유형의 테스트 4개가 base 사본에서 실패한 뒤 기록됐고, work가 테스트를 기다렸다가 제출했다.
  - 플랜까지만, cancel도 돌았다. 보고는 정한 순서로 나왔다.
  - chief가 셸 반복문으로 장부 줄을 쓰다 깨진 줄 3개를 남겼다. 카드에 금지 문장을 넣고 `status`를 고쳤다.
- 확인하지 못한 것: 30분 무응답으로 멈춤을 감지하는 경로(세션이 사라진 경우만 봄), 다시 시작 한도,
  제출 3번 실패, 플랜을 실제로 고쳐 다시 도는 경로, 사소한 질문에 chief가 답하는 경로, 테스트에 대한
  이의, 리뷰가 테스트를 지적하는 라운드, 플랜 생략과 테스트 생략, pause/resume, handoff.

### 7단계에서 정해진 세부 (2026-12-20)

- chief는 `pr.opened`와 `pr.updated` 뒤마다 `gh pr checks --watch`로 기다리고 `ci{result}`를 적는다. 기다리는
  시간과 고치는 횟수는 정책 파일의 `ci_wait_minutes`(60), `max_ci_fixes`(2)다.
- 고치는 고리의 기록: chief가 `out/ci-<n>.md`(실패한 검사, 로그 끝, 원인)와 `ci.fix`를 쓰고 work를 깨운다.
  다시 돌리기는 `ci.rerun`, base 탓은 `ci.noted`. 다시 돌리기는 커밋마다 한 번이다.
- PR이 이미 있으면 work는 push만 하고 `pr.updated`를 적는다. PR 본문은 work가 고치지 않고, 바뀐 글을
  `out/pr-body.md`에 써 둔다.
- `feedback`: chief가 댓글을 `out/feedback-<n>.md`에 인용으로 옮기고 분류한다. work가 `out/replies-<n>.md`에
  답글 초안을 쓴다. `rebase`: work가 rebase하고 제출, 작업 리뷰를 다시 받는다. `scope`: 옛 명세를
  `spec-<n>.md`로 두고 플랜부터 다시 돈다.
- `jflow status`의 PR 줄에 CI 결과가 붙는다.
- **백그라운드 세션의 편집 제한**: Claude Code는 백그라운드 세션이 git 저장소의 파일을 편집 도구로 고치는 것을
  막는다(먼저 worktree를 만들라고 함). jflow는 일마다 클론을 따로 두므로 이 보호가 필요 없다. `jflow clone`이
  일 폴더에 `.claude/settings.json`(`worktree.bgIsolation: none`)을 쓴다. 저장소 안이 아니라 일 폴더라서
  커밋에 섞이지 않고, 그 일의 세션에만 적용된다. 전역 설정은 건드리지 않았다. 실제 세션에서 통했다.
- 실제 실행(연습용 저장소에 CI를 넣음):
  - PR을 연 뒤 CI를 기다렸고, 네트워크 오류처럼 실패하는 검사를 "흔들리는 검사"로 가려 그 검사만 다시
    돌려 통과시켰다. 두 번(첫 PR, 다시 push한 뒤).
  - `rebase` 명령: work가 rebase하고 제출, 작업 리뷰 2라운드 승인, push, `pr.updated`, CI 통과.
  - 편집 제한에 걸린 work는 셸로 돌아가지 않고 질문을 냈고, chief는 중요한 질문으로 분류하고 버그로 적었다.
- 확인하지 못한 것: "이 변경 탓"인 CI 실패를 고치는 고리. 두 번 시도했는데 plan이 CI 설정을 미리 읽고
  피했고, work가 rebase하면서 새 검사를 알아채 미리 고쳤다. `feedback`, `scope`, base 탓과 CI 자체 문제의
  분류, PR이 머지되면 일이 닫히는 것도 아직이다.

### 8단계에서 정해진 세부 (2026-12-20)

- `research`의 일 폴더는 `jflow open`이 만든다. 저장소가 없고 표시 파일은 일 폴더의 `jflow.json`이다. 결과물은
  `out/result.md` 하나이고, 그 밖의 파일(메모, 스크립트, 원본 출력)은 `out/` 아래에 둔다.
- 승인을 묶는 대상은 결과 파일의 해시다. ledger에는 code 흐름과 같은 `commit` 칸에 `sha256:...`로 적는다.
  리뷰 뒤에 파일이 바뀌면 영수증이 맞지 않아 `jflow export`가 거부한다.
- `jflow export <경로>`는 영수증과 출구 등록(`file`)을 확인하고 복사한 뒤 `exported`를 적는다. 이미 있는 파일은
  `--replace`가 있어야 덮어쓴다. 작업 리뷰 승인 뒤 chief가 work를 깨워 실행시킨다.
- 플랜은 `## Common`(질문, 범위, 완료 기준)과 `## Work`(방법, 목차, 확인 명령, 위험) 두 절이다. test 단계는 없다.
- 유형별 규칙의 문장은 흐름 카드에 있다. 공통: 사실 주장마다 출처를 옆에 적고, 확인 못 한 것은 그렇게
  표시하고, 찾은 것과 결론을 구분한다. 리뷰는 주장 5개 이상을 직접 대조한다.
- `jflow.py`가 495줄이 됐다(한도 500). 9단계의 통계는 다른 파일로 나눈다.
- 실제 실행 한 번(유형 `code`, 이 저장소의 push 훅을 읽고 답하는 질문, 출구 `file`): 19분. 작업 리뷰
  1라운드가 "인용한 줄이 그 말을 하지 않는다"는 High를 내서 수정 라운드가 처음으로 자연스럽게 돌았고,
  2라운드 승인 뒤 결과 파일이 지정한 경로로 복사됐다. 복사본은 승인된 파일과 같았다.
- 확인하지 못한 것: `web`, `data`, `experiment`, `write` 유형. 웹 검색을 쓰는 세션이 권한에 걸리는지.

### 9단계에서 정해진 세부 (2026-12-20)

- 통계는 `harness/jflow/jflow_stats.py`에 있고 `jflow status --stats [일]`이 부른다. `jflow.py`는 500줄이다.
- 세는 대상: 닫혔거나, 멈췄거나, 출구를 지난(PR을 열었거나 파일을 내보낸) 일. 아직 도는 일은 목록에만 나온다.
- 표는 흐름별, 흐름과 유형별 두 개다. 열: 일 수, 플랜 리뷰와 작업 리뷰가 1라운드에 승인된 비율, 라운드 수의
  중앙값, 사람 없이 출구까지 간 비율, 걸린 분의 중앙값. 그 아래에 수정 요청의 대상별 수(plan, work, test),
  사람의 개입, chief의 가정, 헛돈 정도, 단계별 시간, 관문, PR 이후의 숫자, 일별 한 줄이 나온다.
- "사람 없이"는 등록 뒤에 사용자의 답, 명령(pause, rebase, feedback, scope, cancel), 멈춤이 하나도 없이 출구를
  지난 일이다.
- 리뷰 줄에 `high`(High 지적 수)를 더했다. 없는 줄은 수정 요청 1번을 1로 센다.
- 훅이 건너뛴 push는 ledger에 없어서 세지 않는다. 출구 실패는 `exit.failed`만 센다.
- 지금까지의 테스트 ledger(일 8개)로 돌린 결과: 작업 리뷰 1라운드 승인 code 5/6, research 0/1. 사람 없이
  출구까지 5/8 (나머지 셋은 일부러 넣은 질문, 취소, rebase). 일 하나의 중앙값 6.7분.
- 찾았지만 고치지 않은 문제는 `bugs.md`에 모은다 (push 훅의 빈틈 둘, jflow의 작은 문제 셋).

### 10단계에서 만든 것 (2026-12-21, 사용자가 아직 확인하지 않음)

아래는 내 제안으로 만든 것이다. 사용자가 PR에서 확인하기 전에는 정해진 것이 아니다.

- 기계 목록은 chief 홈 폴더의 `nodes.json`이다 (`repos.json` 옆, 커밋하지 않음):
  `{"<이름>": {"ssh": "<ssh 대상>", "root": "<그 기계의 일 폴더 위치>", "about": "<무엇이 있는지>"}}`.
  `root`의 기본값은 `/tmp/jflow-work`다.
- 등록할 때 chief가 쓸 node와 sudo를 묻고 `job.added`에 `nodes`(이름 목록), `sudo`(참/거짓)를 적는다.
  도중에 사용자가 더 허락하면 `nodes.allowed{nodes, sudo}`를 적는다. 모든 역할 세션의 첫 메시지에
  "Nodes: ..." 또는 "No node" 줄이 들어간다.
- 세션은 node에 직접 ssh하지 않고 `jflow node <이름> -- '<명령>'`만 쓴다 (`harness/jflow/jflow_node.py`).
  명령 앞의 `--`는 꼭 있어야 한다. 하는 일: 일의 허락 확인(이름, 명령 안의 sudo, su, doas, pkexec. 글자를 숨긴
  명령은 못 잡으므로 실수를 막는 장치일 뿐이고, 실제 한계는 auto 모드 규칙과 node의 sudo 설정이다), `repo/`의 작업 트리(git이 추적하는 파일과 무시하지 않는
  새 파일)를 tar로 `<root>/<일>/tree`에 복사, 거기서 명령 실행, 종료 값을 그대로 돌려줌. ssh는
  `BatchMode`라 암호를 기다리지 않는다. `jflow node`만 치면 허락된 node 목록이 나온다.
- node에서는 아무것도 지우지 않는다. 전에 복사했지만 이번에 복사하지 않는 파일은 남겨 두고 이름만
  알린다 (`out/node-<이름>-files.txt`에 복사한 목록을 둔다). 플랜의 검증 명령도 이 명령으로 node에서 돈다.
- 훅: `guard_rm`과 `guard_git_push`가 `jflow.py node <이름> -- <명령>`을 `ssh <이름> <명령>`과 똑같이
  읽는다. 이것이 없으면 `jflow node`를 거친 원격 삭제나 push를 훅이 보지 못한다. `python3 -u`, `-I`,
  `-m jflow` 같은 다른 표기도 읽고, 이름 뒤의 모든 단어를 명령으로 본다 (`--`가 뒤에 있어도).
- 하위 모듈과 저장소 안의 다른 저장소는 복사하지 않는다.
- 만든 뒤 별도 리뷰에서 나온 것을 고쳤다: 뒤쪽 `--`나 다른 python 표기로 훅을 피하는 길, `--timeout`
  위치, UTF-8이 아닌 파일 이름, 복사 중 ssh 실패의 종료 값, node에서 `cd`가 실패하면 홈 폴더에서 명령이
  도는 것.
- node 파일 삭제 규칙은 바꾸지 않았다 (아래 "정하지 않은 것"). 그래서 node에서 지금 통과하는 삭제는
  `/tmp` 같은 임시 폴더 안의 절대 경로뿐이다. `root`를 `/tmp` 밖에 두면 그 안의 삭제도 건너뛴다.
- 확인: 자동 테스트만 했다 (가짜 ssh로 원격 명령을 이 기계에서 돌림, 테스트 127개 통과). 실제 node와
  실제 세션에서는 돌리지 않았다 (`to-check.md`의 N6, N7).

### 11단계에서 만든 것 (2026-12-21, 사용자가 아직 확인하지 않음)

아래는 내 제안으로 만든 것이다. 사용자가 PR에서 확인하기 전에는 정해진 것이 아니다.

- 빌드: `scripts/build_codex_agents.py`가 역할 카드 4장(plan, test, work, review)을 Codex 프로필
  `codex/jflow-<역할>.config.toml`로 만든다. 카드 본문을 `developer_instructions`에 넣고
  `sandbox_mode = "workspace-write"`를 둔다. 앞에 "Codex에서 돈다, '턴을 끝내라'는 답을 끝내라는 뜻,
  `claude`와 `codex`를 실행하지 마라"는 몇 줄을 붙인다. chief는 Claude로 남으므로 만들지 않는다.
  `deploy.sh --apply`가 만들고 커밋하지 않는다 (`hooks.json`과 같음). 미리 보기는 확인만 한다.
- 쓰는 법: `codex exec -p jflow-<역할>`이 `$CODEX_HOME/jflow-<역할>.config.toml`을 사용자 설정 위에 얹는다
  (Codex 0.178.0의 `--profile`). 카드의 `tools` 줄(리뷰는 편집 금지)은 Codex로 옮길 수 없어 글로만 남는다.
- chief 카드: 등록할 때 `engine`(`claude` 기본, `codex`)을 정하고 `job.added`에 적는다. 사용자가 원할
  때만 `codex`를 쓰고, 아직 실제로 돌려 보지 않았다고 먼저 말한다. "Codex sessions" 절에 시작, 깨우기,
  끝난 뒤의 명령을 적었다. 시작과 기다림은 백그라운드 Bash 하나다 (`codex exec`가 끝나면 턴이 끝난 것).
  ledger를 쓰도록 `--add-dir <chief 홈>`을 준다. 깨우기는 `codex exec ... resume <thread id>`다.
  멈춤은 `stall_minutes`의 4배 동안 끝나지 않으면 `timeout`으로 끊고, 그 사이 진행이 있었으면 깨우고 없었으면
  다시 시작한다. 살아 있는 세션은 `-C <일 폴더>`가 든 `codex exec` 프로세스로 찾는다 (chief가 바뀌어도 보임).
  일 폴더가 git 저장소가 아니므로 `--skip-git-repo-check`를 준다. 별도 리뷰에서 이것이 빠져 Codex 일이
  시작조차 못 하는 것을 찾아 고쳤다.
- 정책: `codex` 칸(역할별 노력 수준, 모델은 기본값), `max_live_sessions`에 `codex: 3`.
- 확인: 자동 테스트와, 빈 시험용 `CODEX_HOME`에서 `codex exec --strict-config -p jflow-<역할>`이 네 프로필을
  모두 받아들이는 것(설정 오류 없이 로그인 단계에서 멈춤)까지 봤다. 로그인한 Codex로 일을 돌리지는
  않았다 (`to-check.md`의 X1~X6).

### 12단계에서 만든 것 (2026-12-21, 사용자가 아직 확인하지 않음)

아래는 내 제안으로 만든 것이다. 사용자가 PR에서 확인하기 전에는 정해진 것이 아니다.

- vault는 chief 홈 폴더의 `vault.json`이다 (커밋하지 않음): `{"repo": "<vault 작업 사본>", "branch": "<브랜치>",
  "publish": "<커밋 뒤 작업 사본에서 돌릴 명령, 없으면 빈 값>"}`. 변환과 색인을 무엇으로 할지는 정하지
  않았으므로 `publish`에 맡겼다. 기계마다 이 파일에 적는다.
- `jflow export --vault <vault 안의 경로>`: 영수증과 출구 등록(`vault`)을 확인하고, vault가 그 브랜치에
  있고 추적하는 파일에 변경이 없는지 본 뒤, 파일을 복사해 그 파일만 커밋하고 `publish`를 돌린다.
  `exported`에 `vault_commit`, `published`(`none`, `pass`, `fail (exit N)`)를 적는다. publish가 실패하면
  종료 값 1이고 커밋은 남는다. vault 밖이나 `.git` 안의 경로는 거부한다.
- push는 스크립트가 하지 않는다. 스크립트가 출력한 push 명령을 work 세션이 실행한다. 그래야 push 훅과
  auto 모드가 그 push를 본다. 원격이 앞서 있으면 `pull --rebase` 뒤 한 번 더. push가 되면 work가
  `vault.pushed{commit}`을 적고, chief는 그 줄을 보고 일을 닫는다. 통계도 vault 일은 이 줄로 출구를 센다.
- 커밋이 실패하면(사용자의 git 훅, 서명) 파일을 되돌려 vault를 원래대로 둔다. 심볼릭 링크를 거치는 경로,
  폴더, git이 무시하는 경로는 거부한다. publish가 실패하면 push하지 않는다.
- 별도 리뷰에서 위의 빈틈(링크를 따라 vault 밖에 쓰기, 실패한 커밋이 vault를 더럽혀 다시 못 하는 것,
  rebase 뒤 커밋 기록, 통계)을 찾아 고쳤다. publish를 rebase 뒤에 다시 돌리지는 않는다 (V1과 함께 볼 것).
- publish가 만든 파일(예: HTML)은 커밋하지 않는다. 추적하지 않는 파일은 다음 내보내기를 막지 않는다.
  publish가 추적하는 파일을 바꾸면 다음 내보내기가 거부된다 (V1).
- 확인: 자동 테스트만 했다 (임시 vault 저장소, 테스트 139개 통과). 실제 vault에서는 돌리지 않았다.

### 회사 Ubuntu에서 확인한 것 (2026-12-20)

`to-check.md`의 U1, U5~U12를 회사 기계에서 확인한 결과다. 회사 저장소는 이 저장소를 그대로 복사해 쓰고
회사 것은 따로 덧붙이기만 하므로, 여기서 나온 문제는 이 저장소에서 일반화해서 고친다.

| # | 확인한 것 | 결과 | 정해지는 것 |
|---|---|---|---|
| U1 | 자동 테스트 | README의 명령(62개)과 `tests/hooks/`(47개) 모두 통과. README의 명령에 훅 테스트가 빠져 있었다 | README의 명령에 더함 |
| U5 | 예전 jflow의 cron | 확인을 마쳤다 (결과는 이 메모로 전달되지 않았다) | 배포 스크립트는 crontab을 건드리지 않는다 (그대로) |
| U6 | ai-vault | 내 계정의 git 저장소이고 main에 바로 커밋한다 | `vault` 출구는 PR 없이 커밋과 push |
| U7 | ai-vault의 웹 | 웹은 작업 사본의 `site/` 폴더를 서빙한다. md를 HTML로 렌더하고 색인 스크립트를 돌려야 보인다 | `vault` 출구에 변환과 색인 단계가 필요 |
| U8 | 저장소의 CI 시간 | 회사 Python 저장소 약 8분, Go 저장소 11~16분 (저장소별 테스트 명령은 이 메모로 전달되지 않았다) | `ci_wait_minutes` 60은 그대로 충분 |
| U9 | 하드웨어가 필요한 검증 | 배포 설정 저장소의 실제 검증은 GPU 노드가 있어야 해서 PR의 CI에 없다 | 그 저장소는 관문이 약하다. nodes 기능이 필요 |
| U10 | 클론 부담 | 로컬 원본에서 클론하면 1GB 저장소도 2.5초 | 일마다 클론하는 방식을 그대로 둠 |
| U11 | Python | 기본 `python3`는 3.10. 3.11은 없고 3.12는 있다 | jverify의 3.11 이상이 필요한 부분은 `python3.12`로 불러야 함 (4번 항목에서 정함) |
| U12 | `gh pr checks`, 실패 로그 읽기 | 회사 저장소에서 `gh pr checks`와 `gh run view --log-failed`가 된다 | CI 실패 자동 처리를 쓸 수 있음. 다시 돌리기 권한(U13)은 아직 |

함께 확인한 사실과 그에 따른 수정 (2026-12-21, 이 저장소에서 고침):

| 사실 | 고친 것 |
|---|---|
| GitHub가 github.com 하나가 아니다. 회사는 GitHub Enterprise(자체 호스트)를 쓰고 `gh`는 두 호스트에 로그인되어 있다. API 주소는 `https://<host>/api/v3/...`다 | `guard_git_push`: `curl`의 쓰기를 `api.github.com`뿐 아니라 어느 호스트의 `/api/v3`, `/api/graphql`에도 같은 기준으로 막는다. `gh repo sync`의 주인을 `[<host>/]<owner>/<name>`과 전체 주소에서 읽는다. `gh api --hostname`은 판단에 영향이 없다(테스트로 확인). 내 계정인지는 호스트와 무관하게 주소의 주인 이름으로 정한다(전부터 그랬고 테스트를 더함) |
| 저장소 클론 안에서는 `gh --repo <owner>/<name>`이 git remote로 호스트를 찾지만, 저장소 밖(chief의 홈 폴더)에서는 github.com으로 간다 | chief 카드: 대상을 항상 `<host>/<owner>/<name>`으로 쓰고, 모든 `gh` 명령에 PR 주소, `--repo <target>`, `gh api`에는 `--hostname <host>`를 준다 |
| 그 호스트는 push하는 브랜치 이름을 25자까지만 받는다 | 정책 `max_branch_length`(기본 25, 0은 제한 없음. 일 이름은 19자까지). chief가 등록할 때 넘으면 짧은 이름을 묻고, `jflow clone`도 거부한다. `clone`은 ledger 옆의 `policy.json`, 없으면 스크립트 옆의 것을 읽는다 |
| 배포판 `gh`가 2.4.0이라 카드가 쓰는 기능이 없다 | 최소 버전은 2.18.0이다. `scripts/deploy.sh`가 낮거나 없으면 경고만 하고 계속한다(`--apply`도 막지 않음). 카드의 명령은 바꾸지 않았다 |

`gh` 최소 버전의 근거 (cli/cli 저장소의 릴리스 노트):

| 기능 | 들어간 버전 | 출처 |
|---|---|---|
| `gh pr checks --watch`, `--interval` | 2.5.1 (2022-02-15) | 릴리스 노트 "Add `pr checks --watch` flag", PR 4519 (`--interval`도 같은 PR) |
| `gh run rerun --failed` | 2.6.0 (2022-03-15) | 릴리스 노트 "Rerun failed jobs" |
| `gh pr view --json headRefOid` | 2.18.0 (2022-10-18) | 릴리스 노트 "Add `headRefOid` to pull request fields", PR 6399 |

- `jflow.py`가 500줄 한도에 닿아 `open`과 `export`를 `harness/jflow/jflow_folder.py`로 옮겼다 (`jflow.py` 490줄).
- 확인하지 못한 것: 고친 카드로 회사 호스트에서 실제 일을 돌리는 것, `gh` 2.18.0 이상에서의 실제 동작
  (`to-check.md`의 U13, U14).

### 정하지 않은 것

- node에서 파일 지우기: `guard_rm`이 ssh(와 `jflow node`) 안의 삭제 명령을 건너뛴다. 임시 폴더 안의
  절대 경로만 통과한다. node의 일 폴더(`<root>/<일>`) 아래를 통과시킬지. 10단계는 이것을 바꾸지 않고
  만들었다.
- `vault` 출구의 모양: 내 계정 저장소의 main에 바로 커밋하고, md를 HTML로 바꾸고 색인을 돌려야 웹에 보인다는
  것까지 확인했다. 변환과 색인을 누가 어떤 명령으로 하는지는 정하지 않았다. 12단계는 이것을 `vault.json`의
  `publish` 명령으로 비워 두고 만들었다 (V1).
- 역할 카드를 Codex용으로 만드는 방법: 11단계에서 프로필(`-p`)로 만들었다 (제안, 확인 전). 리뷰 세션의
  편집 금지를 Codex에서 어떻게 지킬지(X4)는 정하지 않았다.

## 4. main에서 가져올 스킬과 훅

- 훅: 예전 가드를 `guard_*.py`로 새로 쓴다. 하나씩 정한다.
  - `guard_rm`: 확정하고 구현했다. 아래 참고.
  - `guard_git_push`: 확정하고 구현했다. 아래 참고.
  - `guard_secret`, `guard_secret_read`: 쓰지 않기로 했다 (2026-12-17).
- 스킬: 아직 고르지 않았다.

### guard_rm (확정)

묻는 창을 띄우지 않는다. 막을 것은 건너뛰고 기록한 뒤, 작업이 끝날 때 `report_skipped.py`가 모아서 보여준다.

| 상황 | 처리 |
|---|---|
| 현재 프로젝트, 임시 폴더 안 | 실행 |
| 보호할 경로, 그 밖의 위치 | 건너뛰고 기록 |
| 대상이 불분명함 | 건너뛰고 기록 |
| `git clean -f` | 임시 폴더가 아니면 건너뛰고 기록 |
| `rsync --delete` | 대상이 프로젝트나 임시 폴더 안이면 실행, 아니면 건너뛰고 기록 |
| 경로 목록이 없거나 깨짐 | 모든 삭제를 건너뛰고 기록 |
| 스크립트에 `rm -r` 같은 재귀 삭제를 새로 씀 | 막음. 그 스크립트가 `mktemp`로 만든 폴더는 허용 |
| 실행할 스크립트 안의 삭제 | 위와 같은 기준으로 검사 |

- 경로 목록: `harness/hooks/protected-paths/`의 `common.txt`, `mac.txt` 또는 `linux.txt`, `company.txt`.
  표시 3가지의 뜻은 `common.txt`에 있다.
- `company.txt`는 빈 파일로 커밋한다. 회사 경로는 회사 컴퓨터에서 채우고 push하지 않는다.
- 못 잡는 것: `make`, `npm run`, 컴파일된 프로그램, Python 파일 안의 삭제.

테스트 결과 (2026-12-16, 이 Mac. Linux에서는 아직 돌리지 않았다)

- 예전 `settings.json`의 `rm` 막기 규칙 216개를 명령 260개로 바꿔 넣었고 훅이 모두 막았다.
- 묻기 규칙 78개는 프로젝트와 임시 폴더에서는 통과하고, 그 밖에서는 건너뛰었다.
- 실제 Claude와 Codex에서 보호한 파일이 남았고 기록도 남았다.
- 묻기 규칙을 남겨두면 훅이 허용한 `rm -rf build`도 실행되지 않는다.
- `codex exec`는 훅과 별개로 `rm -f`, `rm -rf`를 스스로 거부한다. `rm -r`은 실행된다.

그래서 `settings.json`에는 `rm` 묻기 규칙을 넣지 않았다. 훅이 고장 났을 때를 위해 루트와 홈 폴더를
막는 규칙 5개만 넣었다.

### guard_git_push (확정)

묻는 창을 띄우지 않는다. 막은 것은 `guard_rm`과 같은 곳에 기록하고 끝에 모아서 보여준다.

| 동작 | 내 원격 (`jun-heo`, `junxnpng`) | 그 밖의 원격 (이름이 `origin`이어도) |
|---|---|---|
| fetch, pull | 허용 | 허용 |
| 일반 push | 허용 (`main` 포함) | 막음 |
| 작업 브랜치에 강제 push | 허용 | 막음 |
| `main`, `master`, `release/*`에 강제 push | 막음 | 막음 |
| 브랜치, 태그 삭제 | 막음. 나중에 한꺼번에 정리 | 막음 |
| `--mirror`, `--prune` | 막음 | 막음 |
| PR 열기 (`gh pr create`) | 허용 | 허용 |
| `gh`로 읽기 | 허용 | 허용 |
| PR merge, 닫기, 댓글 등 그 밖의 `gh` 변경 | 막음 | 막음 |

- 내 원격인지는 원격 이름이 아니라 push 주소의 소유자로 정한다. 계정 목록은 `harness/hooks/my-accounts.txt`에 있다.
- 주소를 알 수 없거나 계정 목록이 없으면 내 원격이 아닌 것으로 보고 막는다.
- `bash -c`, git 별칭, 실행할 셸 스크립트 안의 push도 같은 기준으로 검사한다.
- PR 댓글을 반영한 수정은 내 원격의 브랜치에 자동으로 push한다. 답글은 AI가 최종 보고에 글로 남긴다.
- 못 잡는 것: `make`, `npm run`, 컴파일된 프로그램, Python 파일 안의 push.

테스트 결과 (2026-12-17, 이 Mac. Linux에서는 아직 돌리지 않았다)

- 예전 `settings.json`의 push와 `gh` 막기 규칙 13개를 명령으로 바꿔 넣었고 훅이 모두 막았다.
- 실제 Claude와 Codex에서 로컬 가짜 원격으로 6개 명령을 돌렸다. 작업 브랜치 강제 push는 실행됐고,
  upstream push, 삭제, `main` 강제 push, PR merge는 둘 다 막혔다. `gh pr create`는 둘 다 훅을 통과했다.

## 5. 지금 홈 폴더의 내용을 옮기는 방법

지금 `deploy.sh --apply`는 기존 `~/.claude`와 `~/.codex`를 백업 폴더로 옮기기만 한다. 그래서 대화 기록,
플러그인, Codex 로그인, 지금 쓰는 설정과 훅이 새 폴더로 따라오지 않는다. 1번, 4번과 이것을 정하기 전에는
평소 쓰는 컴퓨터에 적용하지 않는다.
