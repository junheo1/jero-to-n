# Claude Code와 Codex 전역 설정

[English](README.md)

Claude Code와 Codex가 함께 쓰는 전역 지침, 스킬, 훅 한 벌이다. 어느 컴퓨터에서든 이 저장소를 받고
`scripts/deploy.sh`를 돌리면 그대로 쓸 수 있다.

## 배포

`bash`와 `python3`가 필요하다. Claude Code의 상태 줄에는 `jq`도 필요하다. jflow의 PR 단계에는 `gh` 2.18.0
이상이 필요하다. 더 낮거나 없으면 `deploy.sh`가 경고만 하고 계속한다.

```sh
scripts/deploy.sh          # 훅을 검사하고 무엇이 바뀔지 보여 준다
scripts/deploy.sh --apply  # 실제로 적용한다
```

`--apply`는 홈 폴더의 세 곳을 이 저장소로 링크한다.

| 홈 | 저장소 |
|---|---|
| `~/.claude` | `claude/` |
| `~/.codex` | `codex/` |
| `~/.agents/skills` | `skills/` |

`harness/settings.json`의 훅으로 `codex/hooks.json`도 만들고, `harness/codex.toml`의 값을
`codex/config.toml`에 넣는다. 그 파일의 나머지는 Codex가 스스로 적으므로 커밋하지 않고, 다른 내용은
그대로 둔다.

적용하기 전에 알아 둘 것:

- **지금 쓰는 환경은 합쳐지지 않고 따로 보관된다.** 기존 폴더는 `<이름>.backup-<시각>`으로 이름이 바뀐다.
  그 안의 설정, 권한, 훅, 스킬, 대화 기록, 플러그인, Codex 로그인은 따라오지 않는다. 옮기는 방법은 아직
  정하지 않았다(`plan1.md`).
- Claude Code와 Codex를 먼저 끈다.
- 받은 폴더의 위치를 바꾸지 않는다. 링크에 전체 경로가 들어 있으므로, 옮겼다면 `--apply`를 다시 돌린다.

되돌리려면 링크 세 개를 지우고 백업의 이름을 원래대로 바꾼다.

## 무엇을 고치나

| 바꿀 것 | 고칠 파일 |
|---|---|
| 전역 지침 | `AGENTS.md` |
| 스킬 | `skills/<이름>/SKILL.md` |
| Claude Code 설정과 훅 등록 | `harness/settings.json` |
| Codex 설정 | `harness/codex.toml`. 고친 뒤 `scripts/deploy.sh --apply`를 실행한다 |
| 훅 | `harness/hooks/`. 먼저 `harness/hooks-guideline.md`를 읽는다 |
| Claude Code 출력 스타일 | `harness/output-styles/brief.md` |
| Claude Code 상태 줄 | `harness/statusline/` |
| jflow 역할 카드 (Claude Code, 그리고 `deploy.sh --apply`가 이것으로 만드는 Codex 프로필 `codex/jflow-*.config.toml`) | `harness/agents/jflow-*.md` |
| jflow 스크립트, 흐름 카드, 기본 정책 | `harness/jflow/` |

`claude/`와 `codex/`는 이 파일들을 각 프로그램이 읽는 이름으로 연결할 뿐이다.

훅 등록을 바꾸면 `scripts/deploy.sh --apply`를 다시 돌리고, Codex에서 `/hooks`로 승인한다. 나머지는 다시
배포하지 않아도 새 세션부터 적용된다.

## 커밋하지 않는 파일

홈 폴더가 링크이므로 프로그램이 대화 기록, 캐시, Codex 로그인을 `claude/`와 `codex/` 안에 쓴다.
`.gitignore`는 관리하는 파일만 빼고 그 안을 모두 무시한다.

**`git clean -fdx`를 하거나 이 폴더를 지우면 대화 기록과 로그인도 함께 지워진다.**

## 시험

```sh
python3 -m unittest tests/test_deploy.py tests/test_merge_codex_config.py tests/test_build_codex_agents.py \
  tests/jflow/test_jflow.py tests/jflow/test_jflow_node.py tests/jflow/test_cards.py \
  tests/hooks/test_guard_git_push.py tests/hooks/test_guard_rm.py tests/hooks/test_report_skipped.py
```
