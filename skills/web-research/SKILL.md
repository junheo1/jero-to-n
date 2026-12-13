---
name: web-research
description: Investigate a question against high-trust primary sources and capture the findings as a Markdown notes file with a source on every claim. Use when the user wants a topic researched, a claim or number checked, docs or API facts gathered, or reading legwork delegated to a background agent; hand the notes to writing-doc for a page.
---

Spin up a **background agent** to do the research, so you keep working while it reads. Start it with a fresh context window.

Its job:

1. Investigate the question against **primary sources** (official docs, source code, specs, papers, the measuring party's own page, the survey's own results), not a secondary write-up of them. Follow every claim back to the source that owns it. A blog or news piece is only a lead to that source.
2. Search for counter-evidence on purpose (drawbacks, criticism, disputed numbers).
3. Write the findings to a single Markdown file, citing each claim's source. For each source give its URL, type (official, paper, vendor, gov, survey, secondary) and date. Give every number its conditions: who measured, on what, against what. Mark inference as "inferred:". Never cite a URL you did not open, or one that did not load.
4. End the file with **Gaps**: what you searched for and did not find, and claims you could only find second-hand.
5. Before you finish, pick the five claims the conclusions depend on most. Reopen each one's source and compare word by word: remove or mark any detail (number, date, scope, condition) the source does not state.
6. Save it where the repo already keeps such notes; match the existing convention, and if there is none, put it somewhere sensible and say where.

Source: derived from github.com/mattpocock/skills at 9d775f4 (research), MIT; notice in jun-skills/THIRD_PARTY/mattpocock-LICENSE.
