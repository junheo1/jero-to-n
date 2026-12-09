# jverify

에이전트가 만든 코드 변경을 검증하는 스킬 모음입니다. 검사 하나가 스킬 하나이고, 각 스킬은 다른 스킬
없이 혼자 돕니다. 필요한 스킬만 골라 설치하면 됩니다. 계획과 단계는 `plan.md`에 있습니다.

## 스킬과 단계 상태

| 단계 | 스킬 | 하는 일 | 상태 |
|---|---|---|---|
| V0 | `jverify-basics` | 검증의 기본: 완료의 정의, 순서, 금지 사항, 보고 형식 (md만) | 머지됨 |
| V1 | `jverify-intake` | 1층: diff로 테스트 삭제·skip·약화, 이유 없는 suppression, 설정 완화, 새 의존성을 잡는다 | 머지됨 |
| V2 | `jverify-grade` | 0층: diff로 위험 등급(green/yellow/red)과 다음에 돌릴 스킬 목록을 낸다 | 머지됨 |
| V3 | `jverify-tests` | 3층: 변경된 Go 패키지의 테스트를 head와 base에서 돌려 새 실패, 빌드 깨짐, 사라지거나 skip된 테스트, 불안정한 테스트만 낸다 | 머지됨 |
| V4 | `jverify-static` | 2층: head와 base에서 Go 빌드, vet, tidy, staticcheck, govulncheck, gofmt, gitleaks를 돌려 변경이 새로 만든 결과만 낸다 | 머지됨 |
| V5 | `jverify-mutation` | 4층: base 테스트를 head 코드에서(M-0), 바뀐 줄의 gremlins 변이를 잡는지(M-1), base 테스트가 잡던 변이를 놓치지 않는지(M-4), 새 테스트가 base 코드에서 실패하는지(M-2) | 머지됨 |
| V6a | `jverify-review` | 7층: jreview 실행 폴더의 finding마다 재현 테스트를 head와 base에서 돌려, head에서만 실패하면 fail, 보여 주지 못한 finding은 사람 확인 | 머지됨 |
| V6b | `jverify-review` | 재현 테스트를 쓰는 단계: 구현하지 않은 서브에이전트가 finding마다 재현 테스트를 쓰고(`repro.md`), `repros.py`가 답을 검사해 finding마다 한 번만 저장한다 | 머지됨 |
| V7a | `jverify-acceptance` | 수용 파일 형식(A-0), 테스트 작성 서브에이전트(`writer.md`), 잠금(`lock.py`, `.git/jverify/locks/`), 잠금과 다른 수용 테스트·빠진 수용 파일(I-7), 수용 파일과 구현을 섞은 커밋(H-1) | 머지됨 |
| V7b1 | `jverify-acceptance` | 항목 상태(A-1): jverify-tests의 head 결과와 jverify-mutation의 base 결과로 항목마다 verified, failed, unverified, needs-human을 정한다. 버그 수정 테스트는 base에서 실패해야 하고, refactor와 port는 통과해야 한다 | 머지 대기 |
| V7b2a | `jverify-acceptance` | 이의 제기: 구현자가 `objection.py`로 항목에 이의를 열면 그 항목은 disputed(A-1 unknown)이고, 테스트 작성 쪽이나 사람이 결정을 `[[objections]]`에 적고 다시 잠가야 닫힌다 | 머지 대기 |
| V7b2b | intake, tests, mutation, grade | 다른 스킬에서 `[[replaces]]`와 수용 테스트 처리, 수용 파일이 있는 변경의 등급 | 예정 |
| V8 | `jverify-run` | grade를 먼저 돌리고 그 추천 목록의 스킬을 같은 커밋에 차례로 돌려 판정 하나(pass, fail, person)를 낸다. 인계 문서와 confirm/waive는 나중에 | 첫 판 머지됨 |

스크립트가 있는 스킬은 결과를 `.git/jverify/<head-sha>/<스킬>/result.json`에 씁니다. 종료 코드는
0 pass, 1 fail, 2 unknown, 3 오류입니다. 형식은 `plan.md` 4장에 있습니다.

남은 순서는 V7b1 → V7b2a → V7b2b입니다. 한 번에 검증하려면 `jverify-run`을 씁니다(종료 코드 0 pass, 1 fail, 2 person, 3 오류). `jverify-intake`, `jverify-grade`, `jverify-acceptance`는 Python 3.11 이상이
필요합니다(`jverify-tests`, `jverify-static`은 3.9 이상). `python3`가 그보다 오래됐으면 PATH의
`python3.13`, `python3.12`, `python3.11` 가운데 실제로 3.11 이상인 첫 것으로 스스로 다시 실행하고,
없으면 3으로 끝납니다.

## 설치

복사하지 않고 링크합니다. 이 폴더를 고치면 설치된 스킬에 바로 반영됩니다.

```bash
jun-harness/jverify/install.sh                                # 무엇을 할지 보기 (기본: dry run)
jun-harness/jverify/install.sh --apply                        # 모든 스킬을 ~/.claude/skills에
jun-harness/jverify/install.sh --apply --only jverify-basics  # 한 스킬만
jun-harness/jverify/install.sh --check                        # 설치 상태 확인 (맞으면 0)
jun-harness/jverify/install.sh --remove                       # 설치한 링크만 지우기
```

다른 폴더에 설치하려면 `--skills-dir <절대 경로>`를 씁니다. 스크립트가 만들지 않은 폴더나 파일은
건드리지 않고, 그런 것이 있으면 아무것도 바꾸지 않고 멈춥니다.

## 테스트

```bash
python3.12 -m unittest discover -s jun-harness/jverify/tests                       # 설치와 스킬 모양
python3.12 -m unittest discover -s jun-harness/jverify/skills/jverify-intake/tests # 스킬마다
python3.12 -m unittest discover -s jun-harness/jverify/skills/jverify-grade/tests
python3.12 -m unittest discover -s jun-harness/jverify/skills/jverify-tests/tests  # Go가 필요합니다
python3.12 -m unittest discover -s jun-harness/jverify/skills/jverify-static/tests # Go와 gitleaks가 필요합니다
python3.12 -m unittest discover -s jun-harness/jverify/skills/jverify-mutation/tests # Go와 gremlins가 필요합니다
python3.12 -m unittest discover -s jun-harness/jverify/skills/jverify-review/tests   # Go가 필요합니다
python3.12 -m unittest discover -s jun-harness/jverify/skills/jverify-acceptance/tests
python3.12 -m unittest discover -s jun-harness/jverify/skills/jverify-run/tests      # 위 도구가 모두 필요합니다
shellcheck -x -S style jun-harness/jverify/install.sh jun-harness/jverify/skills/jverify-static/scripts/update-vulndb.sh
```

스킬마다 자기 테스트가 `skills/<스킬>/tests/`에 있습니다. 실제 저장소가 필요한 테스트는
`testkit/`의 Go 픽스처(sessiond)와 심은 결함 사례(`testkit/cases/`)를 씁니다. 픽스처 저장소를
만드는 테스트 도우미는 `testkit/repo.py`입니다. `gitread.py`, `globs.py`, `codemap.py`, `tree.py`, `gotest.py`는 쓰는 스킬마다 같은 사본을 두고,
사본이 같은지는 `tests/test_skills.py`가 봅니다.
