---
name: outlining-talks
description: Turns a rough flow, sources, or a reference deck into an agreed outline and deck.yaml entries, one message per slide; asks only for missing audience, purpose, length, language, venue and proposes 2-3 storylines. Use at the start of a deck, restructuring one, or picking slides of a reference deck.
---

# Outlining talks

Freedom: high. The aim is one clear message per slide, backed by evidence the user can check.

## Inputs to gather (ask only what is missing, at most 5 questions)
audience · purpose (what the audience should do afterwards) · length (minutes or slides) ·
language (kr/en) · venue (internal/external; external means public sources only on slides).

## Steps
1. Read the sources. For a reference deck, read every slide's text and notes
   (`python <official pptx>/scripts/slide_text.py deck.pptx`) and write 3 lines: what the deck
   sells, who it is for, what comes before and after the target slides.
2. If the user gave a flow, keep it and fill gaps. If not, propose 2–3 storylines as a table
   (order of slides, why it suits this audience) and let the user pick.
3. Write the outline table in `outline.md`:
   `| slide | title | one message | evidence (source, number, condition) | figure idea |`.
4. Evidence rules: numbers only from the sources; write the condition next to each number
   (model, hardware, workload, baseline); mark estimates "추정"; say when a result is not ours
   (e.g. "자사 측정치 아님"). Prefer results whose setup matches the slide's scenario.
5. Turn each row into a `deck.yaml` slide entry (fields per mode: see `making-slides`).
6. H1: show the table and wait, unless told to report the choices instead.

## Reference-mode selection
When asked to fill slides with items from a source list (e.g. use cases), score each candidate on
fit with the slide title the user wrote, strength of evidence, and audience (external decks need
public numbers). Titles the user marked as guesses may be reworded to fit the content.
Report the chosen items and the reason in one line each.
