---
name: research-team
description: >-
  Research on any subject (a market or an industry, a company and its competitors, a
  management issue, a policy, a regulation, a technology, an academic question, a product,
  current affairs, the user's own documents) that returns a short report in which every
  factual sentence cites evidence whose verbatim quote a script has matched against the cached
  source page, every number traces to a cited passage or to a calculation a script ran, and
  the key sentences have been checked against their sources by a fresh-context verifier.
  Parallel collectors with fixed tool budgets search past what an overview says and cover
  what surrounds the request, reading filings, official statistics and laws from their APIs
  where one exists; one writer, one verification wave; written and checked in English, then
  translated into the request's language. Use it for "research this", "look into it", "why
  is this happening", "compare these and help me choose", "summarise it with evidence",
  "market research", "look into this company", "what do other firms do about this", "what
  does the regulation say", or for the desk research that starts a project, in any language. A codebase question, a plan or code review, or a pure literature
  review (the literature-review skill beside this one) goes elsewhere.
allowed-tools:
- Bash
- Read
- Write
- Edit
- Glob
- Grep
- WebSearch
- WebFetch
- AskUserQuestion
- Agent
---

# research-team

Spend tokens on searching and on verifying the claims the answer rests on; spend none on
re-reading. Four things make a report worth reading, and the procedure enforces each: it goes
past what any overview of the subject says, it covers what surrounds the request as well as
the request, it says of a study only what the study's design carries, and it states a number
only as the source defines it. The procedure is
[references/procedure.md](references/procedure.md).

What keeps a report from saying what no source says is done by scripts, not by instruction:
a quote must sit verbatim in the cached page; a figure's value must sit in its quote; every
number in the report must trace to a passage its sentence cites or to a line of the calc
ledger; a figure reprinted by several publishers counts as one source; and the fact table and
the list of what the run could not reach are written from the run's files.

## Tier

| Tier | When | What runs |
|---|---|---|
| QUICK | one fact, definition or current value; being wrong costs little | the main session searches (at most 8 tool calls), checking each specific with a search even when it feels sure, and answers from the sources in the request's language with each source's full URL and date, adding one line when the searches showed something beside the answer that changes how to read it (a newer value, a competing definition, an alternative that fits better); no files |
| STANDARD | a comparison, choice or assessment that feeds one decision | procedure.md with 2-4 sub-questions, a breadth collector and up to 2 follow-ups |
| DEEP | money, external publication or a management decision rides on it; a contested subject; or the user asks for depth | procedure.md with 3-6 sub-questions, a breadth collector and up to 4 follow-ups |

Both tiers add an academic collector where a sub-question turns on studies, and a data
collector where it turns on filings, official statistics or the text of a law.

## Frames

A frame is this skill's note on one kind of subject: what a study of it covers, where its
primary sources are, how its figures and documents are misread. The procedure picks the ones
a request touches; a request none fits runs without one.

| Frame | The request is about |
|---|---|
| [market](references/frames/market.md) | a market or an industry: size, growth, structure, players, demand |
| [company](references/frames/company.md) | one organisation or a set of competitors |
| [management](references/frames/management.md) | how organisations handle a management issue: cases, surveys, reference values |
| [policy](references/frames/policy.md) | a rule, a policy or a technology and where it is heading |

Default to STANDARD when unsure. If the purpose, scope or tier is unclear, ask once, in one
AskUserQuestion of at most four questions: the tier (recommended option first), what the answer
will decide, the scope (region, period, subject), the aspects that matter most.

## How to start

QUICK runs in the main session on every model. For STANDARD and DEEP:

| Session | Action |
|---|---|
| Running on Claude Fable | run procedure.md in this session |
| Any other model | launch `research-team-lead` with the Agent tool, `model: opus`, passing the request, the tier, the answers to the intake question, the local materials and the skill directory (the absolute path of the directory that holds this SKILL.md); tell the user the topic and tier in one line; relay its final message as it stands |

If the lead returns `{"error": "the Agent tool is unavailable"}`, run procedure.md in this session.

## Agents

| Agent | Model | Role |
|---|---|---|
| research-team-lead | opus | runs procedure.md when the session is on another model than Fable |
| research-collector | sonnet for `web` and `data`, opus for `academic`; effort medium | one sub-question, one source type, a fixed tool budget; mode focus digs past the usual account, mode breadth covers what surrounds the request; reads a study for its design and a figure for what it measures; writes evidence, searches and leads as JSONL |
| research-screener | sonnet, effort medium | every report sentence against its cited quotes, one batch of 40; labels drift (a study read for more than its design carries, a figure stated as something else than it measures), uncited facts and readings under a source marker |
| research-verifier | opus | up to five report sentences against their cited sources, without the report; reads the study or the figure behind a sentence that cites one |

Pass `model` on every launch; never `fable`.

## Deliverables in `research/{YYYYMMDD}-{slug}/`

| File | Content |
|---|---|
| `brief.md` | decision, question type, field terms, frames, entities, territory, sub-questions, hypotheses |
| `report.md` | the English report: Answer, Findings, Terms where the subject has its own, Beyond the question, Disagreements and limits; every factual sentence cites `[E#]`, a derived number `[K#]` |
| `report.{lang}.md` | the translation, when the request was not in English |
| `facts.md` | the figures the run collected, one row each: value, what it measures, scope, period, status (actual, estimate, forecast, target), originator, source; then the calc ledger. Written by script from the evidence |
| `sources.md` | each cited source with its check result, the calc ledger, the gaps, the leads the collectors surfaced, the data sources queried and skipped, the pages no fetch could read, what desk research does not reach for this kind of subject, the search log |
| `evidence.jsonl`, `calcs.jsonl`, `screen.json`, `verdicts.json`, `pages/` | the evidence, the calculations, the screen, the verification and the cached pages behind them |

## Data sources

The collector's data route (`scripts/data_search.py`) reads these APIs with the standard
library:

| Provider | Content | Needs |
|---|---|---|
| `entity` | an organisation's identifier: EDINET code, securities code, corporate number; or CIK | nothing |
| `edgar` | SEC EDGAR XBRL facts of a US filer | nothing (`SEC_USER_AGENT` to declare a client) |
| `worldbank` | World Development Indicators | nothing |
| `egov` | the text and amendment status of a Japanese law | nothing |
| `edinet` | the XBRL facts of a Japanese annual securities report | `EDINET_API_KEY` in the environment |
| `estat` | Japanese official statistics | `ESTAT_APP_ID` in the environment |

Both keys are free on registration. Without one, the collector takes the same figures from
the web and `sources.md` lists the provider as skipped.

The literature-review skill ships beside this one; the collector's academic route calls its
`paper_search.py`, which searches, lists the recent papers and follows the citation graph.
