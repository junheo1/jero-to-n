# Source check (원출처 대조)

Use for every deck that quotes outside numbers (vendor benchmarks, papers, product pages).
One row per claim. A claim on the slide and the same claim in the speaker notes are one row.

## Table

| 쪽 | 슬라이드 문장·그림·노트 | 원문 인용 또는 대조 | URL | 판정 | 고칠 문장 안 |
|---|---|---|---|---|---|
| 8-1 | "5.9× 완료 요청 처리량" | Fig. 2 caption "0.77 req/s (5.8x)" | <url> | 고칠 것 | "5.8×(원문 표기) · 0.13→0.77 req/s" |

판정: 맞음 / 고칠 것 / 확인 못 함. Row ids are `<slide>-<n>`.

## What to look at
- number and unit as printed in the original (do not recompute a ratio the source states)
- test condition: model, hardware, replicas, concurrency, dataset, SLO, duration
- what the number is compared with (baseline), and whether the slide says so
- publisher and date (blog, paper, product page; revision date); no older data presented as new
- overstatement in the title or message beyond what the source shows
- each slide says it is not our measurement ("자사 측정치 아님") when it is not
- figures: does the drawn flow match how the system works (conditions such as "on a cache hit")

## Applying the result
- apply only 고칠 것 rows, on screen within the text budget; what does not fit goes to the notes
- 확인 못 함 rows: do not change; list them in the report for the user
- a row that conflicts with an earlier user instruction: keep the user's version, list it under 정할 것
- report section: verification row → where it was fixed → what went to the notes

## Brief for another session (copy and fill)
```
Verify slides <list> of <pptx/pdf path> against original sources.
Inputs: deck.yaml <path> (slide text and notes), rendered PDF <path>, background notes <path>.
For every number and claim (slide text, figure labels, speaker notes) make one row of the table in
<this file path>: slide · sentence · short quote from the original · URL · verdict (맞음 / 고칠 것 /
확인 못 함) · proposed sentence. Check number, unit, condition, baseline, publisher, date,
overstatement and the "not our measurement" label. Quote at most one sentence per source.
Do not edit the deck. Write <report path>; put the counts and the three most important fixes first.
Budget: <turns>. Do not search with internal names or internal URLs.
```
