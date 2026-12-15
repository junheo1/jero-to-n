# Plan

이 저장소는 Claude Code와 Codex의 **전역 설정**을 담는다. 어느 컴퓨터에서든 저장소를 받고
`scripts/deploy.sh`를 돌리면 두 도구가 같은 지침과 스킬을 쓰게 하는 것이 목표다.

아래 내용은 구현했다. 아직 정하지 않은 것은 `plan1.md`에 있다.

## 확정

### 폴더 구조

```
AGENTS.md                     # 원본: 전역 지침
skills/<이름>/SKILL.md         # 원본: 스킬
harness/                      # 원본: 설정과 훅
├── settings.json             # Claude 설정, 훅 등록 원본
├── hooks-guideline.md        # 훅 만드는 규칙
├── hooks-list.md             # 훅 목록
└── hooks/                    # 훅 스크립트 (두 도구 공유)
claude/                       # ~/.claude가 가리키는 폴더
├── CLAUDE.md     -> ../AGENTS.md
├── settings.json -> ../harness/settings.json
├── hooks         -> ../harness/hooks
└── skills        -> ../skills
codex/                        # ~/.codex가 가리키는 폴더
├── AGENTS.md     -> ../AGENTS.md
├── hooks         -> ../harness/hooks
└── hooks.json                # deploy.sh가 생성, 커밋하지 않음
scripts/deploy.sh
scripts/build_hooks.py        # deploy.sh가 부르는 훅 검사와 hooks.json 생성
tests/test_deploy.py          # deploy.sh 시험
tests/hooks/                  # 훅 시험
README.md, README.ko.md
```

- 원본(SSOT)은 `AGENTS.md`, `skills/`, `harness/`이다. `claude/`와 `codex/`는 원본을 각 도구가
  읽는 이름으로 연결하는 층이다.
- 폴더 이름에 점을 붙이지 않는다. `.claude/`, `.codex/`로 두면 이 저장소에서 작업할 때
  프로젝트 설정으로도 읽힌다.

### 지침

- `AGENTS.md` 하나를 두 도구가 함께 쓴다.
- Claude는 `~/.claude/CLAUDE.md`, Codex는 `~/.codex/AGENTS.md`로 읽는다.
- 한쪽에만 있는 도구 이름은 쓰지 않고, 할 일을 적는다.
- 가볍게 둔다. 처음에는 언어 규칙만 넣는다.

```markdown
- Talk to the user in Korean.
- Write everything else in English: code, comments, commit messages, and files like `SKILL.md`.
- Documents for people to read, such as result reports, get two versions: English (`x.md`) and Korean (`x.ko.md`).
```

### 스킬

- `skills/` 하나를 두 도구가 함께 쓴다.
- Claude는 `~/.claude/skills/`, Codex는 `~/.agents/skills/`에서 읽는다. `~/.codex/skills/`는 Codex
  공식 문서에 없는 위치라 쓰지 않는다.
- `SKILL.md` 머리말은 `name`과 `description` 위주로 쓴다.

### 훅

- 같은 시점에 같은 결과가 나오는 공통 훅을 만든다.
- 규칙은 `harness/hooks-guideline.md`에 적고, 훅을 추가할 때마다 `harness/hooks-list.md`에 적는다.
- 등록은 `harness/settings.json`의 `hooks`에만 한다 (Codex 전용 훅은 예외, 아래 표). Codex의 `hooks.json`은 `deploy.sh`가 그 부분만
  꺼내 만든다. `settings.json`을 통째로 쓰면 Codex가 파일 전체를 거부한다 (0.164.0에서 확인).
- `settings.json`은 구역을 나눠 쓴다. 구역과 순서는 `plan1.md`에서 정한다.
- 스크립트는 각자의 폴더로 부른다. Claude는 `~/.claude/hooks/`, Codex는 `~/.codex/hooks/`이고,
  `deploy.sh`가 `hooks.json`을 만들 때 경로를 바꾼다.
- 공통 훅의 등록에는 `type`, `command`, `timeout`만 쓴다.
- 공통 훅은 두 도구에 모두 있는 이벤트 12개만 쓴다: `SessionStart`, `SessionEnd`, `UserPromptSubmit`,
  `PreToolUse`, `PermissionRequest`, `PostToolUse`, `Stop`, `Interrupt`, `SubagentStart`, `SubagentStop`,
  `PreCompact`, `PostCompact`.
- 한쪽 도구에만 필요한 예외 훅은 폴더로 구분한다. 폴더는 첫 예외가 생길 때 만들고, 예외인 이유를
  `hooks-list.md`에 적는다.

| 종류 | 스크립트 | 등록 | `deploy.sh`가 하는 일 | 공통 훅 규칙 |
|---|---|---|---|---|
| 공통 | `harness/hooks/` | `harness/settings.json` | 검사 후 `hooks.json`에 넣음 | 적용 |
| Claude 전용 | `harness/hooks/claude/` | `harness/settings.json` | `hooks.json`에서 뺌 | 적용 안 함 |
| Codex 전용 | `harness/hooks/codex/` | `harness/codex-hooks.json` | `hooks.json`에 합침 | 적용 안 함 |

- 훅 규칙을 읽으라는 지침은 `AGENTS.md`에 넣지 않는다. 대신 `deploy.sh`가 검사한다.

### scripts/deploy.sh

홈 폴더에 링크 세 개를 만든다.

| 홈 | 저장소 |
|---|---|
| `~/.claude` | `claude/` |
| `~/.codex` | `codex/` |
| `~/.agents/skills` | `skills/` |

- 기본은 미리보기이고, `--apply`일 때만 바꾼다.
- 바꾸기 전에 기존 파일을 백업한다.
- `harness/settings.json`의 `hooks`로 `codex/hooks.json`을 만든다.
- 배포 전에 훅을 검사하고, 규칙을 어기면 멈춘다. 오류 메시지로 `harness/hooks-guideline.md`를
  읽으라고 알린다.

#### 훅 검사

하나라도 어기면 배포하지 않는다.

| 검사 | 대상 |
|---|---|
| 공통 이벤트 12개만 쓴다 | 공통 훅 |
| 등록에 `type`, `command`, `timeout`만 쓴다 | 공통 훅 |
| 등록된 스크립트 파일이 실제로 있다 | 모든 훅 |
| `harness/hooks-list.md`에 적혀 있다 | 모든 훅 |
| 시험 파일이 있다 (`tests/hooks/test_<훅 이름>.py`) | 모든 훅 |
| 그 시험이 통과한다 | 모든 훅 |

시험은 도구가 넘기는 모양의 입력을 스크립트에 넣고, 막을 것은 exit 2, 나머지는 exit 0인지 본다. 공통
훅은 Claude 모양과 Codex 모양을 둘 다 넣는다. AI는 실행하지 않는다.

### 커밋하지 않는 것

링크 때문에 프로그램이 쓰는 파일(대화 기록, DB, 로그인 정보 등)도 `claude/`와 `codex/` 안에 생긴다.
이 파일들은 `.gitignore`로 제외한다. 이름을 하나씩 적지 않고, 두 폴더를 전부 무시한 뒤 관리할
파일만 허용한다. 그래야 도구가 업데이트되어 새 파일이 생겨도 실수로 커밋되지 않는다.

```gitignore
/claude/*
!/claude/CLAUDE.md
!/claude/settings.json
!/claude/hooks
!/claude/skills

/codex/*
!/codex/AGENTS.md
!/codex/hooks

# Written by the Claude Code skill sync
/skills/.trash/
```

관리할 파일이 늘면 `!` 줄을 추가한다.

주의: 이 파일들은 `git clean -fdx`를 하거나 저장소 폴더를 지우면 함께 사라진다.
