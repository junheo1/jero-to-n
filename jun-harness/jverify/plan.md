# jverify 계획: 검증 기능을 스킬로 나눠 한 단계씩 머지하기

날짜: 2026-12-06 · 상태: 확정(8장은 권고대로) · 앞선 계획: 모놀리스의 `plan.md`(2B 도중에 멈춤,
`jun-harness/jverify-legacy/`, git 밖)

## 1. 왜 바꾸나

- 지금의 jverify는 CLI 하나(`jverify run`)가 0~7층, 기록, 판정, 사람용 명령을 한꺼번에 맡는다.
  Python 5,600줄, 테스트 약 450개인데 커밋은 하나도 없다. 전부 끝나야 쓸 수 있고, 일부만
  가져다 쓸 수 없다.
- 바꿀 목표: 단계마다 PR로 머지하고, 머지된 데까지는 바로 가져다 쓴다. 각 검사는 다른 검사 없이
  혼자 돈다.
- 멈춘 작업: 2B는 코드와 테스트가 끝났고(CLI 250, unit 198, real 6 통과), 문서는 남아 있다.
  백업은 `~/Documents/backup/jverify-20261206-1521`에 있다. 새 계획에서는 이 코드를 처음부터 다시
  쓰지 않고 조각 단위로 떼어 옮긴다.

## 2. 원칙

1. **스킬 하나에 검사 하나.** 스킬은 `SKILL.md`, 필요하면 스크립트 하나, 그리고 자기 테스트로
   이루어진다. 다른 스킬을 설치하지 않아도 돈다.
2. **스킬 사이의 계약은 결과 파일 형식 하나뿐이다**(4장). 다른 스킬의 코드를 import하지 않는다.
   git diff 읽기 같은 작은 중복(100줄 이하)은 허용한다. 같은 코드가 세 번째로 복사되면 그때
   공유 모듈을 검토한다.
3. **스크립트는 사실만 낸다.** 무엇이 실패했고 근거가 어디 있는지를 `pass | fail | unknown` 세
   값으로 낸다. 최종 판정과 사람 확인은 마지막 단계(V8)의 몫이다.
4. **로컬에서만 돈다.** 서버, 컨테이너, 실행 이력, 공유 잠금 폴더는 쓰지 않는다. 대상은 로컬
   저장소의 `HEAD`이고, 기준 브랜치와의 merge-base에 비교한다.
5. **크기 한도:** `SKILL.md`는 100줄 이하, 스크립트는 400줄 이하, PR 하나는 테스트를 포함해 diff
   약 1,000줄 이하.
6. **떼어 옮긴다.** 규칙, 패턴, 테스트 사례, 픽스처는 기존 코드에서 가져온다. 단계마다 무엇을
   어디서 옮기는지 적는다.
7. **Go 먼저.** 기존 픽스처(sessiond)가 Go다. Python은 이 계획 밖이다.

## 3. 배치

```
jun-harness/jverify/
  README.md                 # 스킬 목록, 설치, 단계별 상태 표
  install.sh                # jreview 방식: --dry-run(기본) | --apply | --check | --remove,
                            #   --skills-dir DIR, --only <skill>... 스킬 단위로 설치
  skills/
    jverify-basics/SKILL.md
    jverify-intake/{SKILL.md, scripts/, tests/}
    jverify-grade/...
    ...
  testkit/
    fixtures/sessiond/      # 기존 tests/fixtures 이동. 실제 Go 테스트가 함께 쓴다
    build.py
```

- 설치는 jreview처럼 `~/.claude/skills/<스킬>/` 아래에 링크로 한다. 테스트는 임시 skills 폴더에서
  하고, 실제 `~/.claude`에는 사용자가 확인한 뒤에 설치한다.
- 기존 모놀리스는 `jun-harness/jverify-legacy/`로 옮겨 참고용으로 둔다. git에는 넣지 않는다
  (`.git/info/exclude`). 백업은 이미 있다.

## 4. 공통 결과 형식

- 위치: `.git/jverify/<head-sha>/<스킬>/result.json`. 추적되지 않고 저장소를 더럽히지 않는다.
  `--out DIR`로 바꿀 수 있다.
- 종료 코드: 0 pass, 1 fail, 2 unknown, 3 사용법 오류나 실행 오류.

```json
{"schema": 1, "skill": "jverify-intake", "head": "<sha>", "base": "<sha>",
 "status": "pass | fail | unknown",
 "checks": [{"id": "I-1", "status": "fail", "why": "existing test deleted",
             "evidence": ["internal/auth/token_test.go:12", "logs/intake.log"]}],
 "needs_person": [{"rule": "I-2", "evidence": "internal/x.go:7", "why": "nolint with a reason"}],
 "notes": []}
```

- `needs_person`: 통과했지만 사람이 봐야 하는 것. 에이전트는 보고서의 "Needs a person"에 그대로 옮긴다.
- 스킬마다 필드를 더할 수 있다. 위 필드는 모든 스킬에 있다.

## 5. 단계

PR 하나가 한 단계다. 머지되면 그 스킬은 바로 쓸 수 있다. V0~V7a와 V8 첫 판은 머지됐다. 남은 것은
**V7b**와 V8의 나머지다(8장 #7). 표는 단계 번호 순서로 둔다.

| 단계 | 스킬 | 하는 일 | 머지 뒤 바로 되는 것 |
|---|---|---|---|
| V0 | jverify-basics | md만 둔다. 완료의 정의, 검증 순서, 금지 사항, 보고 형식 | 아무 세션에서 "검증 기본" 규칙을 쓴다 |
| V1 | jverify-intake | 1층. diff로 꼼수를 잡는다 | 에이전트가 테스트를 지우거나 약화한 변경을 잡는다 |
| V2 | jverify-grade | 0층. 위험 등급과 돌릴 스킬 목록 | 변경마다 green/yellow/red와 다음 검사 목록을 받는다 |
| V3 | jverify-tests | 3층. 변경된 패키지의 테스트, flaky 재실행, base와 비교 | 새로 생긴 실패만 본다 |
| V4 | jverify-static | 2층. gofmt, vet, staticcheck, govulncheck, gitleaks, 새 결과만 | 정적 검사에서 새로 생긴 경고만 본다 |
| V5 | jverify-mutation | 4층. M-0, gremlins, 새 테스트의 되돌림 검사(M-2) | 테스트가 실제로 실패할 수 있는지 본다 |
| V6 | jverify-review | 7층. jreview로 리뷰하고 findings를 재현 | diff만 본 독립 리뷰와 재현된 결함 |
| V7a | jverify-acceptance | 수용 파일 형식, 테스트 작성 에이전트, 잠금 해시 검사(I-7) | 수용 기준을 먼저 쓰고 테스트를 잠근다 |
| V7b | jverify-acceptance | 항목 상태, 버그 수정 확인(base에서 실패해야 함) | 수용 항목마다 확인됨/사람 확인/실패 |
| V8 | jverify-run | 등급에 따라 필요한 스킬을 차례로 돌리고, 결과를 합쳐 판정, `handoff.md`, 사람 확인 명령을 만든다 | 지금 jverify가 하던 한 번 실행 |

### V0 jverify-basics: md만

- **내용:**
  - 완료의 정의: 빌드, 변경 패키지의 테스트, 전체 테스트, 그리고 무엇을 못 돌렸는지
  - 검증 순서
  - 금지 사항: 테스트 삭제·skip·약화, 이유 없는 suppression, 검사 설정 변경, 등급 낮추기
  - 보고 형식: 돌린 명령, 출력 근거, 못 한 것
  - 함께 들어가는 것: `install.sh`, `README.md`
- **옮길 출처:** `skills/jverify/SKILL.md`의 "must not" 절, `rules/limits.md`, `rules/handoff.md`의
  보고 원칙.
- **테스트:** `install.sh`의 dry-run, apply, check, remove를 임시 폴더에서 돌린다. shellcheck 0건.

### V1 jverify-intake (1층)

- **규칙:**
  - 기존 테스트 삭제·이름 변경·skip(I-1)
  - 단언 약화 패턴
  - 이유 없는 suppression(`//nolint`)
  - 검사 설정 변경(staticcheck.conf, `.jverify/config.toml`)
  - `TestMain`의 `os.Exit`
- **Go 없이 돈다.** diff만 읽는다.
- **옮길 출처:** `intake.py`의 I-4와 I-7을 뺀 규칙, `patterns.py`, `diffmodel.py`, 사례
  `delete-test-001`, `skip-test-001`, `weaken-assert-001`, `nolint-noreason-001`,
  `relax-staticcheck-001`, `testmain-exit-001`, `clean-audit-001`.
- **테스트:** 사례의 패치마다 기대 규칙을 확인하는 unit 테스트. 임시 git 저장소로 끝에서 끝 1건.
- **먼저 하는 이유:** 가장 싸고, 에이전트의 꼼수를 막는 효과가 가장 크다.

### V2 jverify-grade (0층)

- **결과:** 등급, 이유(경로 규칙, 크기, fan-in), 그리고 `recommended: [스킬...]`.
- **옮길 출처:** `grade.py`, `defaults/`의 등급 규칙, `config.py` 가운데 등급 부분만.
- **뺄 것:** 기간 수준, 작업 묶음 재판정. 필요해지면 V8에서 다룬다.
- **테스트:** `grading-auth-001`과 경계값 unit 테스트.

### V3 jverify-tests (3층)

- **하는 일:**
  - `go test -json`을 변경 패키지에 돌린다(`--all`이면 전체).
  - 같은 테스트를 merge-base에서도 돌려 새로 생긴 실패만 `fail`로 낸다.
  - 실패한 테스트는 최대 3번 다시 돌려 flaky를 가린다.
  - skip이 늘었는지 본다.
- **옮길 출처:** `tests_layer.py`(버그 수정 확인 제외), `lang/` Go 어댑터, `baseline.py`, `runner.py`
  가운데 프로세스 실행 부분, `arrange.py`(base 작업 폴더).
- **테스트:** 녹화한 `go test -json`으로 unit 테스트, 픽스처로 real 테스트(Go가 없으면 skip).

### V4 jverify-static (2층)

- **하는 일:** 설치된 검사기를 돌리고, merge-base에서 나온 결과는 빼고 새 결과만 낸다. 없는
  검사기는 `unknown`과 함께 설치 명령을 안내한다.
- **옮길 출처:** `static.py`, `baseline.py`, `tools/setup.sh`, `tools/versions.toml`,
  `tools/update-vulndb.sh`.
- **테스트:** shim으로 CLI 테스트, 픽스처로 real 테스트. 사례 `missing-module-001`.
- **구현에서 정한 것:** `setup.sh`와 `versions.toml`은 옮기지 않고, 설치 명령(버전 고정)을
  SKILL.md와 unknown 결과에 둔다. 설치는 사용자 동의가 있을 때만 한다. 쓰이지 않는 require는
  `go build`가 잡지 못해 `S-tidy`(`go mod tidy -diff`)를 더했다. 검사기 설정은 base 것을 쓴다.

### V5 jverify-mutation (4층)

- **하는 일:**
  - M-0: base의 테스트를 head 코드에서 돌린다.
  - gremlins를 변경된 줄에 돌린다.
  - M-2: 새 테스트를 base 코드에서 돌린다(되돌림 검사).
- **옮길 출처:** `mutation.py`(acceptance와 replaces 부분 제외), `arrange.py`, Go 어댑터(V3에서
  복사), `tests/real/test_layer4.py`의 사례들, `evict-newest-001`.
- **테스트:** 픽스처 real 테스트(T9-43a, 45, 46a, 47).
- **구현에서 정한 것:** 규칙은 이전 코드를 따른다: M-0, M-1(바뀐 줄 변이의 kill 비율 0.7 미만 fail), M-4(base 테스트가 잡던 변이를 head 테스트가 놓치면 fail), M-2(새 테스트가 base 코드에서 통과하면 fail; head 테스트가 새 변이를 잡으면 사람, base에서 빌드되지 않으면 사람). gremlins는 `git diff`로 바뀐 줄을 찾으므로 쓴 트리마다 일회용 git 저장소를 만든다. `arrange.py` 대신 바뀐 테스트 파일만 바꿔 넣는다. 테스트만 바뀐 변경에는 M-2를 돌리지 않는다(base 코드가 같아 새 테스트는 늘 통과한다). real 테스트는 go와 gremlins가 없으면 실패한다. `gotest.py`가 공유 모듈이 됐다.

### V6 jverify-review (7층)

- **하는 일:** jreview가 만든 실행 폴더의 `findings.json`을 읽고 각 finding의 재현 테스트를 돌려
  재현됨/재현 안 됨/재현 정보 없음으로 나눈다. 리뷰는 jreview가 한다.
- **옮길 출처:** `review.py`의 재현 부분, `findings.py`. `claims.py`(에이전트 보고의 인용 확인)는
  V6에서 빼고 V7(수용 기준) 때 다시 본다.
- **빼는 것:** `agents/jverify-intent-reviewer.md`는 jreview와 겹치므로 jreview를 쓴다.
- **테스트:** 가짜 리뷰어(`fake_reviewer.py`)로 CLI 테스트.
- **구현에서 정한 것(2026-12-07):**
  - jreview는 모든 finding을 `repro: null`로 쓴다. 재현 테스트를 쓰는 단계까지 포함하기로 하고
    (사용자 결정), 둘로 나눈다. V6a: `review.py`가 jreview 실행 폴더(`--run`, 없으면 이 head와
    merge base의 가장 최근 `.jreview/` 폴더)를 읽어 각 finding의 repro(`findings.json`의 `repro`,
    없으면 `<run>/repros/<id>.json`)를 돌린다. V6b: 구현하지 않은 서브에이전트가 finding마다
    `repros/<id>.json`을 쓰는 단계와 그 프롬프트.
  - Go 테스트 repro만 돌린다. head에서 실패하면 base에서도 돌리고, base에서도 실패하면 이 변경이
    만든 결함이 아니므로 사람 확인이다. base 패키지가 repro 없이도 빌드·테스트되지 않거나
    `--timeout`을 넘기면 비교할 수 없으므로 unknown이다. 명령 repro(`kind: cmd`)는 돌리지 않고 사람 확인으로 넘긴다.
  - 가짜 리뷰어 대신 테스트가 jreview 실행 폴더를 직접 만든다. 스크립트는 리뷰를 하지 않는다.
  - V6b: `repros.py`의 `start`가 run의 head로 git worktree(`.jreview/worktrees/<run>-repro-<id>`)를
    만들고 서브에이전트 프롬프트를 그대로 찍는다. 메인 에이전트는 그 출력만 넘기고 테스트 코드를 쓰거나
    고치지 않는다. 서브에이전트(`repro.md`)는 head에서 결함 때문에 실패하는 Go 테스트를 쓰고 돌려 본 뒤
    `<run>/repro-writers/<id>.json`에 답을 쓴다. 쓸 수 없으면 `none`과 이유를 쓴다. `save`는 답을
    review.py와 같은 규칙(`check_repro`)으로 검사하고, head에 없는 파일인지 보고, `repros/<id>.json`을
    한 번만 쓴다(덮어쓰지 않는다). finding마다 작성자는 하나다: `start`는 두 번째 요청을 거절한다.
    실패하는 테스트가 나올 때까지 다시 묻는 것을 막기 위해서다.

### V7a, V7b jverify-acceptance

- **V7a:**
  - 수용 파일 `acceptance/<id>.toml`의 형식 검사
  - 테스트 작성 에이전트 정의: 기준과 공개 인터페이스만 읽는다
  - 잠금: 수용 테스트의 해시를 `.git/jverify/locks/<id>.json`에 둔다. 서버 경로를 쓰지 않는다.
  - I-7: head의 수용 파일이 잠금과 다르면 `fail`
  - H-1: 수용 파일과 구현을 한 커밋에 섞으면 `fail`
  - 옮길 출처: `acceptance.py`의 형식 부분, `lock.py`, `tests/unit/test_acceptance_format.py`,
    2B CLI 테스트 가운데 Locks.
- **V7b:**
  - 다른 스킬의 `result.json`을 읽어 항목 상태를 만든다: verified, needs-human, unverified,
    failed, disputed
  - 버그 수정 확인: 수용 테스트가 merge-base에서 실패해야 한다
  - 이의 제기와 `[[replaces]]`
  - 옮길 출처: `acceptance.item_states`, `tests_layer.bugfix_check`, `tests/real/test_acceptance_real.py`
- **V7a 구현에서 정한 것(2026-12-07):**
  - 수용 파일은 `.jverify/acceptance/<id>.toml`이다(이전 설계와 같다). 형식은 이전 `validate`를 그대로
    옮겼다(`test`, `cmd`, `suite`, `differential`). 수용 테스트는 파일의 `[tests].acceptance`가 가리키는
    것뿐이다. 설정 파일의 패턴은 옮기지 않았다.
  - 스크립트는 `accfile.py`(형식, 잠금 저장), `acceptance.py`(검사, jverify-run이 부른다), `lock.py`다.
    잠금은 `<git common dir>/jverify/locks/<id>.json`에 이력으로 쌓고, 읽을 수 없는 잠금은 덮어쓰지 않는다.
    잠금은 수용 id, 수용 파일의 task, head를 가리키는 로컬·원격 브랜치 이름으로 찾는다.
  - 검사: A-0(수용 파일 없음은 사람 확인, 둘 이상이거나 형식이 틀리면 unknown), I-7, H-1.
    수용 파일이 틀리거나 둘 이상이면 수용 테스트를 알 수 없으므로 H-1은 unknown이다.
  - 새 세션 리뷰 뒤:
    - 잠금은 task로 찾지 않는다. 같은 작업의 변경을 나란히 하면 서로 fail이 되기 때문이다.
      잠금 없는 새 수용 파일은 어차피 unknown이다.
    - H-1은 머지 커밋을 건너뛴다. 머지가 잇는 커밋은 따로 검사되고, 내용은 I-7이 본다.
    - 버린 변경의 잠금은 사람이 지운다.
    - 수용 테스트는 잠긴 파일 밖의 도우미를 부르지 않는다(`writer.md`).
  - 테스트 작성 쪽은 `writer.md`를 따르는 서브에이전트다. 수용 파일, `go.mod`, 파일 이름,
    `[interfaces].public`, 같은 패키지의 테스트 도우미만 읽는다. 테스트를 쓰고 혼자 커밋한 뒤 직접 잠근다.
  - 남은 것: 대소문자를 구분하지 않는 파일 시스템에서 id `cache-1`과 `CACHE-1`은 같은 잠금 파일을 쓴다
    (lock.py가 거절한다). grade는 `.jverify/**`를 민감 경로로 보아 수용 파일이 있는 변경을 red로 만든다. 그래서 수용
    파일이 있으면 늘 jverify-acceptance가 돈다. intake의 I-1은 `[[replaces]]`를 모르므로, 테스트 작성 쪽이
    기존 테스트를 고치면 fail을 낸다. 둘 다 V7b에서 다시 본다.
- **의존:** V7b는 V3을 쓰고, V5가 있으면 V5도 쓴다. 다른 스킬의 결과 파일이 없는 항목은
  `needs-human`(`layer-not-run`)이 된다.
- **V7b 설계(2026-12-09, 권고대로 확정):**
  - 지금 있는 것:
    - jverify-tests의 `result.json`에는 테스트별 결과가 없다(개수만 있다).
    - jverify-mutation의 `new_tests`에는 새 테스트마다 base 코드에서의 결과가 있다
      (`revert`: killed, survived, undecided; `counts`: fails-on-base, bundle, not-counted, undecided).
      이전의 `bugfix_check`가 하던 일(수용 테스트를 base 코드에 얹어 돌리기)과 같다. 상한은 30개다.
    - jverify-run은 grade의 `recommended` 순서대로 돌리고, red 목록에서 acceptance가 마지막이다.
      그래서 acceptance는 같은 실행에서 tests와 mutation이 쓴 결과를 읽을 수 있다.
    - `[[replaces]]`는 intake, tests, mutation 어디에서도 쓰지 않는다.
  - **나눈다:** diff가 약 1,000줄을 넘을 것이므로 둘로 나눈다.
    - **V7b1:** 항목 상태와 버그 수정 확인. acceptance와 tests의 작은 변경이다.
    - **V7b2:** 이의 제기와 `[[replaces]]`. acceptance, intake, grade, tests, mutation을 고친다.
      아래에서 다시 V7b2a와 V7b2b로 나눈다.
  - **V7b1:**
    - jverify-tests의 `result.json`에 `results: {"head": {<폴더>:<Test>: pass|fail|skip|unstable}}`를
      더한다. 최상위 테스트만 넣는다. 계약에 필드 하나를 더하는 것이다.
    - acceptance는 다른 스킬의 결과를 `.git/jverify/<head>/<스킬>/result.json`에서 읽는다
      (`--out`이 있으면 그 상위 폴더에서 읽는다). 스킬 이름, head, base가 맞을 때만 쓴다. 맞지 않으면
      그 스킬은 돌지 않은 것으로 본다. 코드는 여전히 돌리지 않는다(git과 결과 파일만 읽는다).
    - 새 검사 A-1(항목 상태). 항목마다 검사들의 상태를 모아 가장 나쁜 것을 쓴다. 순서는
      disputed > failed > unverified > needs-human > verified이다. `test` 검사 하나는 아래처럼 정한다.

      | 조건 | 상태 | 사유 |
      |---|---|---|
      | `[tests].acceptance` 파일에 그 테스트 함수가 없다 | unverified | not-an-acceptance-test |
      | jverify-tests 결과가 없다 | needs-human | layer-not-run |
      | head에서 없거나 skip | unverified | missing-or-skipped |
      | head에서 fail 또는 unstable | failed | test-failed |
      | head pass, mutation 결과 없음 | needs-human | layer-not-run |
      | head pass, `new_tests`에 없음(상한 초과, 새 테스트가 아님) | needs-human | not-checked-on-base |
      | head pass, base 결과가 유형 규칙에 맞음 | verified | |
      | head pass, base 결과가 유형 규칙에 어긋남 | 아래 표 | |

    - 유형 규칙(`[change].type`별 base 결과). 이전 설계는 유형을 구분하지 않았다. refactor와 port는
      동작을 지켜야 하므로 base에서도 통과해야 맞다. 그래서 이번에 나눈다.

      | 유형 | killed(base에서 실패) | survived(base에서 통과) | undecided(base에서 빌드 안 됨) |
      |---|---|---|---|
      | bugfix | verified | failed: passes-on-base | needs-human: does-not-build-on-base |
      | feature | verified | bundle이면 verified, 아니면 unverified | verified(새 API), 메모를 남긴다 |
      | refactor, port | failed: behaviour-changed | verified | needs-human: does-not-build-on-base |

    - `Fuzz` 테스트, `cmd`, `suite`, `differential` 검사는 아직 돌리는 스킬이 없으므로
      needs-human(not-run)이다. `human` 항목은 needs-human(그 reason)이다. 검사가 없는 항목은
      unverified(no-checks)이다.
    - A-1의 상태는 failed가 있으면 fail, unverified나 disputed가 있으면 unknown, 아니면 pass다.
      needs-human 항목은 `needs_person`에 하나씩 오른다. `result.json`에 `items`를 더한다(항목마다 n, kind,
      status, reason, checks).
    - A-0이 unknown이거나 수용 파일이 없으면 A-1은 돌지 않는다(pass, 항목 없음).
    - jverify-run은 바꾸지 않는다. acceptance의 status와 `needs_person`으로 판정이 맞게 나온다.
    - 옮길 출처: `acceptance.item_states`, `_test_check`, `_by_layer4`, 그리고 `test_ids`(수용 테스트
      파일에서 테스트 함수 이름 찾기).
  - **V7b1 구현에서 정한 것(2026-12-10):**
    - 항목 상태는 `scripts/items.py`에 두고, `acceptance.py`가 A-1로 부른다. 다른 스킬의 결과는
      `--out` 폴더의 상위 폴더(기본 `.git/jverify/<head>/`)에서 읽는다.
    - mutation 행에서 `undecided`이면서 `built`가 거짓이 아니면(빌드됐지만 결과가 없음) 유형과 상관없이
      needs-human(`no-result-on-base`)이다. 유형 규칙의 "빌드 안 됨"은 `built: false`일 때만 쓴다.
    - head에서 `unstable`이면 failed(`test-unstable`)다. `Fuzz` 테스트는 head에서 통과해도 퍼징을 돌린
      스킬이 없으므로 needs-human(`fuzzing-not-run`)이다.
    - 수용 파일이 없으면 A-1은 pass(항목 없음)이고, 수용 파일이 틀리거나 둘 이상이면 unknown이다.
    - jverify-tests의 `results.head`에는 최상위 테스트만 넣고, 재실행에서 결과가 바뀐 테스트와 새 테스트
      가운데 재실행에서 실패한 것은 `unstable`로 적는다.
    - 실제 실행(sessiond, 02-fix-validate의 수정): 수용 테스트가 base에서 실패하면 두 항목이 verified,
      base에서 통과하는 수용 테스트를 넣으면 A-1 fail(`passes-on-base`)이다. 이때 mutation의 M-2도
      fail이다.
    - 남은 것(V7b2에서 본다):
      - refactor와 port의 수용 테스트는 base에서 통과해야 맞다. 그런데 mutation M-2는 이런 새 테스트를
        `not-counted`로 보고 fail을 낸다.
      - M-2는 새 테스트를 30개까지만 base에서 돌린다. 그 밖의 수용 테스트는 needs-human
        (`not-checked-on-base`)이다.
  - **V7b2 설계(2026-12-10):** 다시 둘로 나눈다. 스킬 다섯을 고치면 diff가 1,000줄을 넘기 때문이다.
    - **V7b2a 이의 제기** (acceptance만 고친다):
      - 구현자는 수용 파일을 고칠 수 없다. 그래서 이의는 잠금처럼 work tree 밖인
        `<git common dir>/jverify/objections/<id>.json`에 적는다.
      - `objection.py <id> <item> "<이유>"`: 열린 이의를 더한다. 항목 번호가 head의 수용 파일에 없으면 거절한다.
      - `objection.py --close <id> <item>`: 이의를 닫는다. head의 수용 파일 `[[objections]]`에 그 항목의 결정이
        있을 때만 닫힌다. 결정은 테스트 작성 쪽이나 사람이 적고 다시 잠근다(`lock.py`). 닫힌 이의는 지우지
        않고 이력으로 남긴다.
      - A-1: 열린 이의가 있는 항목은 disputed(사유는 이의의 이유)이고, A-1은 unknown이다. `needs_person`에도
        오른다. 읽을 수 없는 이의 파일은 unknown이다.
      - 이전 설계는 이의가 걸린 테스트 파일을 2~5층에서 뺐다. 여기서는 빼지 않는다. 그 테스트가 head에서
        실패하면 jverify-tests가 fail을 내고, acceptance는 disputed를 낸다. 결정이 나기 전에는 통과시키지
        않는다는 뜻이다.
      - `SKILL.md`의 "When it fails"와 `writer.md`(결정을 적고 다시 잠그는 절차)를 고친다.
      - 구현에서 정한 것(2026-12-10):
        - 스크립트 이름은 `objection.py`다(`object`는 Python 내장 이름과 겹친다). `--list <id>`도 있다.
        - 항목 하나에 열린 이의는 하나뿐이다. 닫을 때마다 `[[objections]]` 항목 하나를 쓴다. 같은 항목에
          두 번째 이의를 닫으려면 두 번째 결정이 있어야 한다.
        - 닫으려면 그 커밋의 파일이 잠금과 맞아야 한다. 결정을 적으면 수용 파일이 바뀌므로 테스트 작성 쪽이
          다시 잠가야 한다.
        - 열린 이의는 검사 결과와 `human` 항목보다 앞선다. 이의가 가리키는 항목이 수용 파일에 없거나 이의
          파일을 읽을 수 없으면 A-1은 unknown이다. 읽을 수 없는 이의 파일은 덮어쓰지 않는다.
        - 결정 절차는 `writer.md`에 있다. 프롬프트에 `objection: <item>: <이유>`를 더해 테스트 작성
          서브에이전트를 다시 부른다.
        - 실제 실행(sessiond, base에서 통과하는 수용 테스트): 이의를 열면 A-1이 fail에서 unknown(disputed)으로
          바뀌고, 결정 없이 닫으려 하면 거절된다.
    - **V7b2b `[[replaces]]`와 수용 파일을 다른 스킬이 알게 하기** (intake, tests, mutation, grade):
      - 공유 모듈 `accread.py`를 intake, tests, mutation에 같은 사본으로 둔다(`test_skills.py`의 `SHARED`에
        더한다). 변경이 더한 수용 파일이 정확히 하나이고 읽히면 `type`, `[tests].acceptance`의 파일,
        `[[replaces]]`의 (file, test, action)을 준다. 아니면 아무것도 주지 않는다. 형식 검사는 acceptance의
        A-0이 한다.
      - tests와 mutation은 Python 3.9에서도 돈다. `tomllib`이 없으면 수용 파일을 읽지 않고 메모만 남긴다.
        이때는 지금처럼 동작한다(fail은 fail로 남는다). 거짓 통과는 생기지 않는다.
      - 완화는 fail을 `needs_person`으로 옮기는 것뿐이다. 사유에 "jverify-acceptance의 I-7이 잠금과 맞는지
        본다"고 적는다. 잠금이 없거나 다르면 acceptance가 unknown이나 fail을 내므로 전체 판정은 통과하지
        않는다.
        - intake I-1: `[[replaces]]`에 오른 파일의 변경과 삭제
        - tests T-set: `action = "delete"`인 항목의 테스트가 head에서 사라진 것. `test`가 없는 항목은 base의
          그 파일에 있던 테스트 함수 전부다.
        - mutation M-0, M-4: "head 코드 + base 테스트" 트리에서 `[[replaces]]`의 파일은 head의 것을 쓴다
          (지운 것은 뺀다).
      - mutation M-2: `[tests].acceptance` 파일의 테스트는 base에서 돌린 결과만 `new_tests`에 적고 판정하지
        않는다. 유형에 따른 판정은 acceptance의 A-1이 한다. 그래서 refactor와 port의 수용 테스트가 M-2에서
        fail이 되지 않는다. 이 테스트들은 30개 상한에 넣지 않고 모두 돌린다.
      - grade: `.jverify/acceptance/*.toml`을 더하기만 한 파일은 민감 경로로 세지 않는다. 대신 등급을 최소
        yellow로 올리고 `recommended`에 jverify-acceptance를 더한다. 그래야 다른 스킬이 `[[replaces]]`를
        믿어도 acceptance가 꼭 돈다. base의 수용 파일을 고치거나 지운 변경과 `.jverify/` 아래 다른 파일은
        그대로 red다.
      - mutation.py(398줄)와 tests.py(400줄)는 한도에 닿아 있다. 더하는 코드는 `accread.py`에 두고,
        모자라면 M-2를 `mutants.py`로 옮긴다.
      - 구현에서 정한 것(2026-12-10):
        - `accread.py`는 변경이 더한 `.jverify/acceptance/<id>.toml`이 정확히 하나일 때만 읽는다. 둘 이상이거나,
          TOML이 아니거나, 읽는 부분(`[change].type`, `[tests].acceptance`, `[[replaces]]`)의 모양이 틀리면
          아무것도 완화하지 않고 `notes`에 이유를 적는다. base에 이미 있던 수용 파일은 쓰지 않는다.
        - `[[replaces]]` 항목의 `test`는 `file`과 같은 폴더의 것이어야 한다. 아니면 그 수용 파일은 쓰지 않는다.
          잠금은 파일 단위라서, 다른 폴더의 테스트를 가리키면 잠금이 덮지 못한다.
        - intake I-1은 파일 단위로 완화한다. `[[replaces]]`에 오른 파일의 I-1 결과는 모두 `needs_person`으로 간다.
          잠금이 그 파일 전체의 해시를 담기 때문이다.
        - tests T-set은 설계에 하나를 더했다. `action = "rewrite"`인 테스트의 하위 테스트가 사라진 것도
          `needs_person`으로 보낸다. 표 테스트를 다시 쓰면 하위 테스트 이름이 바뀌기 때문이다. `rewrite`인
          최상위 테스트가 사라지면 그대로 fail이다.
        - mutation M-2는 수용 테스트의 행에 `acceptance: true`를 적는다. base에서 통과한 수용 테스트를 혼자
          변이시키는 것은 유형이 feature일 때만 한다(A-1이 `bundle`을 보는 것은 feature뿐이다).
        - mutation M-0에서 `[[replaces]]`의 파일을 head의 것으로 둔 사실은 `needs_person`에 적는다.
        - grade는 `accread.py`를 쓰지 않고 경로와 상태(added)만 본다. 등급이 green일 때만 `acceptance` 단계가
          yellow로 올리고, `recommended`에는 등급과 상관없이 jverify-acceptance를 더한다.
        - `tests.py`와 `mutation.py`는 400줄에 맞췄다. M-2는 옮기지 않았고, `main`을 줄였다.
        - 실제 실행(sessiond, `TestRecordable`을 수용 테스트로 옮기고 `audit_test.go`를 `[[replaces]]`로 지운
          refactor): 잠금이 있으면 grade yellow, intake, tests, mutation, acceptance가 모두 pass이고 항목은
          verified, 완화된 세 곳은 `needs_person`에 오른다. 잠금이 없으면 acceptance가 I-7 unknown이다.
    - 순서: V7b2a → V7b2b. 서로 기대지 않는다.

### V8 jverify-run (조립)

- **하는 일:**
  - V2의 `recommended`를 따라 스킬을 차례로 돌린다.
  - 결과를 `record.json`으로 합쳐 판정 규칙(2.5)을 적용한다.
  - 한국어 `handoff.md`를 만든다.
  - `confirm`, `waive`, `status`를 제공한다.
- **옮길 출처:** `run.py`, `verdict.py`, `handoff.py`, `messages_ko.py`, `human.py`, `status.py`.
- **처음 판(V5 다음):** V0~V5만 묶는다. `jverify-grade`의 `recommended`를 따라 intake, tests,
  static, mutation을 차례로 돌리고, 각 `result.json`을 모아 판정 하나(통과, 실패, 사람 확인)와
  그 이유를 낸다. 설치되지 않았거나 아직 없는 스킬은 판정에 `not-run`으로 남긴다.
- **나중에 더할 것:** V6, V7의 결과, `handoff.md`, `confirm`/`waive`/`status`. V6, V7이 머지될 때
  함께 늘린다.
- **구현에서 정한 것(첫 판):**
  - 판정은 `pass`, `fail`, `person` 셋이고 종료 코드는 0, 1, 2(3은 오류)다. unknown, 오류,
    `not-run`은 `person`이다. 그래서 review와 acceptance가 없는 지금은 yellow와 red가 늘 `person`이다.
  - 결과는 `record.json` 대신 다른 스킬과 같은 `jverify-run/result.json`에 쓰고, 계약 필드에
    `verdict`, `reasons`, `skills`를 더한다.
  - head와 base는 처음에 커밋으로 고정해 모든 스킬에 같은 값을 넘긴다. 스킬 결과는 이번 실행이
    쓴 것이고, 스킬 이름, head, 종료 코드가 맞을 때만 읽는다. 아니면 `error`다.
  - 실패한 스킬이 있어도 나머지를 모두 돌린다. 스킬별 옵션은 넘기지 않는다.
  - 계약의 `status`는 `person`일 때 `unknown`이다(종료 코드 2와 맞춘다). 실행이 시작되면 이전
    `jverify-run/result.json`을 지워서, 오류로 끝난 실행 뒤에 예전 판정이 남지 않는다.
  - 스킬 하나는 `--skill-timeout`(기본 4시간)을 넘으면 멈추고 `error`다. Ctrl-C로 멈추면 실행 중인
    스킬도 함께 멈춘다.

### 이 계획 밖

- Python 어댑터
- 5층(생성형·fuzz), 6층(통합 스위트 커넥터)
- 컨테이너와 서버 판정
- C/C++
- CI 연결
- 통계와 임계값 재보정

기존 `plan.md`의 3B~5단계가 여기에 해당한다. V8 뒤에 다시 계획한다.

## 6. 모든 PR에 공통인 완료 조건

1. `python3.12 -m unittest discover -s skills/<스킬>/tests`가 그 스킬 폴더만 있어도 통과한다.
2. 스크립트는 `shellcheck -x -S style` 0건이고 `python3.12 -m compileall`을 통과한다.
3. `install.sh --check --skills-dir <임시>`로 그 스킬만 설치해도 동작한다.
4. 실제 변경 하나(sessiond 픽스처나 실제 저장소)에 돌린 명령과 결과를 PR 본문에 적는다.
5. README의 단계 상태 표를 갱신한다.
6. 새 세션의 리뷰(jreview)를 머지 전에 받는다. 머지는 사용자가 한다.

## 7. 첫 PR 전에 할 일

1. 기존 `jverify/`를 `jverify-legacy/`로 옮기고 git에서 제외한다.
2. 새 `jverify/` 골격(README, install.sh, testkit)과 V0을 브랜치 `jverify/v0-basics`에서 만든다.

## 8. 정한 것 (2026-12-06, 권고대로)

| # | 질문 | 권고 |
|---|---|---|
| 1 | 스킬 이름 | `jverify-<기능>`. jreview와 나란히 둔다 |
| 2 | 결과 위치 | `.git/jverify/<sha>/`. 저장소를 더럽히지 않는다 |
| 3 | 기존 코드 | 백업과 로컬 `jverify-legacy/`. 커밋하지 않는다 |
| 4 | 순서 | V0 → V1(intake) → V2(grade) → V3 → V4 → V5 → V6 → V7 → V8 (#7에서 바꿈) |
| 5 | 언어 | `result.json`과 스크립트 출력은 영어, 사람용 요약은 에이전트가 한국어로 쓴다. `messages_ko`는 V8에서만 쓴다 |
| 6 | "Mac 실행은 판정이 아니다" | 스킬은 결과만 낸다. 판정이라는 개념은 V8과 서버 단계에서 다시 들인다 |
| 7 | 남은 순서 (V4 머지 뒤) | V5 → V8 → V6 → V7. V8은 V0~V5만 묶어 돌리고 판정을 내는 작은 판으로 먼저 만들어, 묶어 쓰는 흐름을 일찍 써 본다 |
