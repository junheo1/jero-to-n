# Plan 1

`plan.md` 다음에 정할 것이다. "제안"은 아직 확정하지 않은 내용이다.

## 1. settings.json의 구역과 순서

JSON에는 주석을 달 수 없으므로 키의 순서로 구역을 나눈다. 지금 `harness/settings.json`에는 빈 `hooks`만
있다.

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

- 훅 후보: `rm_guard`, `git_push_guard`, `secret_guard`. `secret_guard`는 Codex의 `apply_patch` 입력을 읽는
  코드를 추가해야 한다.
- 스킬: 아직 고르지 않았다.

## 5. 지금 홈 폴더의 내용을 옮기는 방법

지금 `deploy.sh --apply`는 기존 `~/.claude`와 `~/.codex`를 백업 폴더로 옮기기만 한다. 그래서 대화 기록,
플러그인, Codex 로그인, 지금 쓰는 설정과 훅이 새 폴더로 따라오지 않는다. 1번, 4번과 이것을 정하기 전에는
평소 쓰는 컴퓨터에 적용하지 않는다.
