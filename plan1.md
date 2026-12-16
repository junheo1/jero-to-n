# Plan 1

`plan.md` 다음에 정할 것이다. "제안"은 아직 확정하지 않은 내용이다.

## 1. settings.json의 구역과 순서

JSON에는 주석을 달 수 없으므로 키의 순서로 구역을 나눈다. 지금 `harness/settings.json`에는
`permissions.deny` 5개와 `hooks`만 있다.

제안: 모델 → 권한 → 환경 → 화면, 알림 → 훅

| 구역 | 키 |
|---|---|
| 모델 | `model`, `modelSettings` |
| 권한 | `permissions`, `autoMode` |
| 환경 | `env`, `worktree`, `cleanupPeriodDays` |
| 화면, 알림 | `theme`, `tui`, `statusLine`, `agentPushNotifEnabled` 등 |
| 훅 | `hooks` |

정할 것: 지금 쓰는 `~/.claude/settings.json`에서 무엇을 가져올지. 특히 권한의 deny와 ask 목록.

## 2. Codex config.toml의 공통 값

`config.toml`에는 Codex가 프로젝트 신뢰 기록, 플러그인, 훅 승인 등을 스스로 적으므로 커밋하지 않는다.

제안: 직접 정한 값만 `harness/codex.toml`에 적고, `deploy.sh`가 그 값만 `~/.codex/config.toml`에 넣는다.
후보는 `model`, `model_reasoning_effort`, `approval_policy`, `sandbox_mode`이다.

정할 것: `notify`를 넣을지 (이 컴퓨터의 경로가 들어 있는지 확인 필요), 명령 금지 규칙(`rules/*.rules`)을 쓸지.

## 3. harness/에 더 담을 것

- 에이전트: 역할 설명은 공유할 수 있다. Claude는 `.md`, Codex는 `.toml`이라 변환이 필요하고, Claude의
  도구 제한은 Codex로 옮길 수 없다.
- 작업 흐름: jflow를 대신할 것. v3에서 아쉬웠던 점을 먼저 정리한다.

## 4. main에서 가져올 스킬과 훅

- 훅: 예전 가드를 `guard_*.py`로 새로 쓴다. 하나씩 정한다.
  - `guard_rm`: 확정하고 구현했다. 아래 참고.
  - `guard_git_push`: 확정하고 구현했다. 아래 참고.
  - `guard_secret`, `guard_secret_read`: 아직 정하지 않았다. 비밀값 훅은 Codex의
    `apply_patch` 입력도 읽어야 한다.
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
