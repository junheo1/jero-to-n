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
| `permissions.deny` | `rm` 5개(이미 있음), `sudo` 2개, `pkill -f` 2개 |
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

## 3. harness/에 더 담을 것

- 에이전트: 역할 설명은 공유할 수 있다. Claude는 `.md`, Codex는 `.toml`이라 변환이 필요하고, Claude의
  도구 제한은 Codex로 옮길 수 없다.
- 작업 흐름: jflow를 대신할 것. v3에서 아쉬웠던 점을 먼저 정리한다.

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
