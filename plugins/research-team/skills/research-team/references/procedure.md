# Procedure (STANDARD and DEEP)

`{SKILL}` is this skill's directory and `{RUN}` the run directory. Substitute absolute paths.
Everything in `{RUN}` is written in English except verbatim quotes and `report.{lang}.md`.

Your context is the run's scarcest resource: every turn re-reads it. Read script summaries,
digests and agent return lines; leave raw pages, `evidence.jsonl` and verdict files to the
scripts. Run each step's scripts in one Bash call. Keep each Bash command under 7,000
characters; write longer text to a file with Write first.

While agents run, do the work that does not depend on them. The translation depends on the
patches, so it starts after step 6. When nothing is left, end the turn with one line on what
is running; their notifications resume the run. When the user follows the
run in this session, say in one line what each step does before it starts and what came back
when a wait ends. Pause for the user only at the intake question and the DEEP plan agreement.

| | STANDARD | DEEP |
|---|---|---|
| Scout searches | up to 4 | up to 6 |
| Sub-questions | 2-4, plus the breadth one | 3-6, plus the breadth one |
| Collectors | one `web` collector per sub-question, plus an `academic` one where the sub-question turns on studies and a `data` one where it turns on filings, official statistics or the text of a law | the same |
| Tool budget per collector | 12 | 20 |
| Follow-up collectors | up to 2, budget 8 | up to 4, budget 12 |
| Claims verified (`--cap`) | 10 | 25 |
| Report prose | about 3,000 words | about 6,000 words |

## 1. Scope

1. Get the as-of date with Bash. Create `{RUN}` = `research/{YYYYMMDD}-{slug}/` unless the
   request names a directory. Write nothing outside it.
2. Scout before any sub-question is written. A plan drawn from the request's own words stays
   inside the request's frame, and collectors given lay terms return what every overview says.
   Run the scout searches in one message, with no fetches: the request in the terms a
   specialist would use; the current state of the subject ("review", "state of", the as-of
   year); the criticism or failure side; and what the first results name beside the request
   (an alternative, an upstream cause, a consequence). Take from the result snippets:
   - the field's own terms and the names that recur (people, organisations, products,
     datasets, rule numbers);
   - the positions people hold, and what changed in the 12 months before the as-of date;
   - what surrounds the request, lens by lens (the brief's Territory section).

   When WebSearch is unavailable, fill these from what you know and say so in the brief's Notes.
3. Pick the frames. A frame is `{SKILL}/references/frames/{name}.md`, this skill's note on one
   kind of subject: what a study of it covers, where its primary sources are, how its figures
   and documents are misread.

   | Frame | The request is about |
   |---|---|
   | `market` | a market or an industry: size, growth, structure, players, demand |
   | `company` | one organisation or a set of competitors |
   | `management` | how organisations handle a management issue: cases, surveys, reference values |
   | `policy` | a rule, a policy or a technology and where it is heading |

   Take every frame the request touches, usually 1 or 2, and Read its Coverage section. A
   request none of them fits (a scientific question, a product comparison, a current event)
   takes none, and the rest of the procedure runs as it stands. When the subject includes
   named organisations, resolve each with `python {SKILL}/scripts/data_search.py --run-dir
   {RUN} entity "{name}"` (add `--country us` for a US filer) and record the identifier in the
   brief's Entities; an organisation the lookup does not hold is recorded with its registered
   name and country.
4. Write `brief.md` from `{SKILL}/assets/brief_template.md`: the decision, the question type, the
   presuppositions to verify, the field terms, the frames and the entities, the territory, the
   sub-questions, the competing hypotheses, the local materials.
   - A request that names no decision ("look into this market", "tell me about this company")
     still feeds one: what the reader has to know to plan the work that follows. Write that as
     the Decision, and let the frames' Coverage lines say what such a reader needs.
   - Presuppositions include the request's framing: that the options it names are the live
     ones, and that its key term means what the field means by it.
   - Territory: write under every lens what is there, then mark the line `SQn` (the decision
     turns on it, so it becomes a sub-question), `breadth` (the reader needs to know it and
     the decision does not turn on it) or `out` with a reason. "The request did not ask" is
     no reason. Each Coverage line of a picked frame is one more lens, marked the same way.
   - Give a sub-question `Source: web + data` when its answer is in a filing, an official
     statistic or the text of a law (the frame's Sources table says which), and `web +
     academic` when it turns on studies.
   - Derive the sub-questions from the decision and the territory: each is a condition the
     decision turns on, and no two are answered by the same evidence.
   - The last sub-question is the breadth one, written `- SQn: [breadth] ...`, and lists the
     territory lines marked `breadth`.
   - Register the user's own view as one hypothesis and search for its support and its
     refutation alike.
5. In DEEP, when the session can ask, show the user the sub-questions and the territory lines
   and get agreement in one turn. A subagent records "plan agreement skipped" in the brief and
   continues.

## 2. Collect (wait 1)

Launch every collector in one message: `model: sonnet` for `web` and `data`, `model: opus` for
`academic`, where the reading of a study decides what the report may say. The breadth
sub-question gets one `web` collector with `Mode: breadth`. Each launch prompt, invariant text
first:

```text
Collect evidence for one sub-question, following your agent definition.

- Topic: {TOPIC}
- Decision: {the brief's Decision}
- As-of date: {AS_OF}
- Field terms: {the brief's Field terms}
- Frames: {the absolute path of each picked frame file, or none}
- Entities: {the brief's Entities lines, or none}
- Run directory: {RUN}
- Skill directory: {SKILL}
- Local materials: {MATERIALS or none}

<assignment>
- Sub-question {SQ}: {text}
- Mode: {focus | breadth}
- Source: {web | academic | data}
- Tool budget: {8 | 12 | 20}
- Evidence path: {RUN}/collect/{SQ}_{web|academic|data}.jsonl
- Searches path: {RUN}/collect/searches_{SQ}_{web|academic|data}.jsonl
- Leads path: {RUN}/collect/leads_{SQ}_{web|academic|data}.jsonl
</assignment>
```

Wait for every collector to return. A collector that returns no files is relaunched once; after
a second failure, record the sub-question as a gap. A `data` collector that reports a provider
as unavailable (its key is not set) has used the web route in its place; record the provider
in the brief's Notes.

## 3. Check, follow up and outline (wait 1b)

1. `python {SKILL}/scripts/check.py --run-dir {RUN}`. Read its summary only.
2. Read `{RUN}/digests/SQ*.md`. A figure item carries a `Figure:` line: its value, what it
   measures, its scope, its period, its status and the body that produced it.
3. Choose the follow-up collectors, up to the tier's number, from two sources:
   - a sub-question that `gaps.json` lists with no passing item: a narrower or reworded
     sub-question;
   - a lead from the collectors' return lines that could change the Answer, or that names
     something the decision depends on and no sub-question covers (an alternative, a cause, a
     consequence, a newer result that overtakes a collected one).

   Each follow-up becomes a new sub-question with the next `SQ` id, appended to the brief with
   the sub-question or the lead it came from. Its files then stand beside the first
   collectors' files, which stay as they are.

   A lead that only adds detail to a finding in hand stays in `sources.md`, which lists every
   lead. Launch the follow-ups in one message with the step 2 prompt and models, `Mode: focus`
   and the follow-up budget. When nothing qualifies, record "no follow-up" in the brief's Notes.
4. Write `{RUN}/outline.md` while the follow-ups run: the report's headings in order and, under
   each, the evidence ids it will use.
   - Organise by what the decision needs to know, and put opposing items under the heading
     they oppose.
   - Under each heading, mark the items a reader who follows the subject would not already
     expect: a mechanism, a condition under which the usual account fails, a named case, a
     figure with its denominator, a change inside the last 12 months, a disagreement between
     good sources. The section leads with these.
   - Note each pair of items from different sub-questions where one explains, limits or
     contradicts the other; the report states the connection as its own reading.
   - Note each pair of figures for one quantity and what differs in their `Figure:` lines
     (metric, scope, period, status, originator), and each number the report will derive
     (a growth rate, a share, a sum, a conversion) with the ids it comes from.
   - `## Beyond the question` takes the breadth and follow-up items that bear on the decision
     without answering a sub-question, each with one line on how it bears.
5. When the follow-ups return, run `check.py --run-dir {RUN} --only {SQ}` for each of their ids
   in one Bash call, read the new digests and add their ids to the outline. A follow-up that
   returns no files is not relaunched; its sub-question is a gap.

## 4. Write

Write the report once with the Write tool to `{RUN}/draft.md`, from the outline and the
digests, following `{SKILL}/assets/report_template.md`. Claude Code refuses a subagent's Write
to a file named `report*`, so the draft is renamed in the Bash call that first checks it, and
later changes to `report.md` go through Edit.

- The Answer comes first and answers the decision in the brief, with the evidence that carries it.
  When a finding under Beyond the question changes how the Answer should be read (an
  alternative the request did not name fits better, the premise is being overtaken), the
  Answer says so in one sentence with its ids.
- Give the space to what the outline marks as beyond the usual account; what every overview
  of the subject says gets one sentence of setup. Support decides what the Answer rests on
  (grade, independent clusters); novelty decides only how much space a supported finding gets.
- Every sentence that states a fact carries the ids it rests on, `[E3]` or `[E3, E7]`, at its
  end. It names its subject, so that it can be checked alone: the screeners and the verifiers
  see one sentence at a time, and "this figure" or "the same page" tells them nothing.
- That something does not exist or was not found ("no public share table") is a statement
  about the run: write it without ids, as what the run did not find.
- Write each cited sentence from the quote and its context in the digest; the item's claim
  line points to the passage and is never the source of the wording.
- Keep the source's scope words, hedges and conditions ("most", "often", "up to", "may",
  "in summarisation") and name the population, setting, model or period a result holds for.
- A sentence that generalises across items names each item's setting and cites every passing
  item that runs against the generalisation; figures from different studies, cells or
  conditions are never joined with "from ... to".
- The report's own reading, judgement or recommendation goes in a sentence of its own after
  the facts it rests on, worded as the report's reading, and carries no ids; the ids stay on
  the fact sentences. A connection between items of different sub-questions is such a reading.
- A sentence on a study is written from the item's `Study:` line and abstract as well as its
  quote. Name the design and the basis the first time the study appears ("a randomised trial
  of 1,612 employees at one firm", "one preprint that scores 3 models on one benchmark"), and
  word the result as the design allows:
  - `observational`: an association ("is associated with"), never a cause;
  - `benchmark`, `simulation`, `case`: the tasks, models, data or case named, never the
    general case;
  - `argument`, `theory`: what the authors argue or derive, never a finding;
  - `synthesis`: the pooled result with the number of studies behind it.
- The role of the quoted passage decides what the sentence may claim: `result` is what the
  study found; `background` is what its authors say about earlier work and supports that
  attribution alone; `interpretation` is the authors' reading, worded as theirs ("the authors
  suggest"); `limitation` sits beside the result it limits.
- A sentence on a figure is written from the item's `Figure:` line as well as its quote:
  - the first time a figure appears, say what it measures, what it covers and its period
    ("manufacturer shipments in Japan in the year to March 2025"), and name the body that
    produced it when the status is `estimate`, `forecast` or `target`;
  - a `forecast` is worded as one with the year it was made, a `target` as the company's or
    the government's target, an `estimate` as an estimate; none of them "is" or "was";
  - a share names the market it is a share of, and a rank or a share the company claims for
    itself is "by its own account";
  - two figures are compared, added or set in one series only when their metric, scope and
    period agree; where they differ, the sentence says what differs;
  - a figure whose `Figure:` line says the reading is not recorded is stated as the quote
    states it and no further.
- Every number the report states is a number a cited source prints, in the source's unit or
  converted in scale alone ("4,754億円" as "JPY 475.4 billion"), rounded at most. A number no
  source prints (a growth rate, a share, a difference, a sum, a ratio, a compound rate, a
  currency conversion) comes from the calc ledger: run `python {SKILL}/scripts/calc.py
  --run-dir {RUN} {op} {ids}` (`--help` lists the operations), state the result it prints and
  cite it as `[K1]` beside the ids it rests on, `[E3, E7, K1]`. A conversion takes its rate
  from an evidence item. An input whose unit stands outside its value takes `--scale`.
- One study is "one study": "studies show" needs two independent clusters. Keep the
  direction, the unit, relative or absolute change and the comparison as the source states
  them; "no significant effect" stays as written, never "no effect". When the `Study:` line
  says the reading is not recorded, take the design from the abstract; when the abstract does
  not state it, the sentence says what the quote says and attributes it.
- `## Terms`, between Findings and Beyond the question, when the subject has terms of its own
  the reader needs (a market definition, a legal category, an accounting measure): each term
  with the meaning the sources give it and its ids, and where two sources use it differently,
  both.
- Beyond the question: 2-5 findings the request did not ask for and the reader needs, each as
  a fact with its ids followed by a sentence of the report's reading on how it bears on the
  decision. An item that merely shares the topic stays out. With nothing to report, one
  sentence says the breadth collection found nothing that bears on the decision.
- Write every date as `YYYY-MM-DD` or `YYYY-MM` and every count in Arabic digits ("3-month",
  "2 weeks"), so the translation in step 7 carries the same numbers.
- Cite only items in the digests. Cite a `warn` item only where no `pass` item says the same.
- An item whose publisher gains from the figure, with no independent cluster behind it, stays out
  of the Answer; the Findings present it with its interest stated.
- Where passing items disagree, present both values and why they differ (definition, period,
  population).
- State each estimate with its basis and one label from this scale:
  `almost certain` / `very likely` / `likely` / `roughly even chance` / `unlikely` /
  `very unlikely` / `almost no chance`.
- Disagreements and limits: the opposing evidence, the gaps from `gaps.json`, what would change
  the Answer, and what the run could not reach: the paid reports and the pages that did not
  open, and the points of a picked frame's "Beyond desk research" list that the decision
  depends on.
- Write plain report prose for a reader who will act on it. Please remove all mannered prose.
- When a sentence repeats a source's wording, mark it as a quotation. Example: the digest quote
  is "token usage by itself explains 80% of the variance". Correct: Anthropic reports that
  "token usage by itself explains 80% of the variance" in its BrowseComp runs [E4]. This is
  correct because the source's words sit inside quotation marks and the id follows.
- Run `mv {RUN}/draft.md {RUN}/report.md && python {SKILL}/scripts/report_check.py --run-dir {RUN}`
  and fix it to 0 failures before step 5, so the markers are final when claims are selected.
  An `untraced number` line names a number that is in none of the passages its sentence
  cites: cite the item that prints it, derive it with `calc.py` and cite the `[K#]`, or take
  the number out. The same run writes `facts.md`, the table of the run's figure items.

## 5. Screen and verify (waits 2 and 3)

1. `python {SKILL}/scripts/screen_claims.py --run-dir {RUN} --write`, then launch one
   `research-screener` per batch, all in one message, `model: sonnet`. Pass the paths only:

```text
Label the sentences in the batch below, following your agent definition.

<assignment>
- Batch: {RUN}/screen/batch_{k}.json
- Write labels to: {RUN}/screen/labels_{k}.json
</assignment>
```

2. `python {SKILL}/scripts/screen_claims.py --run-dir {RUN} --apply`. For each fix line it
   prints, one Edit: an `uncited_fact` cites the digest item that states it, or becomes the
   report's reading with no ids, or goes; an `own_cited` sentence splits into the fact with its
   ids and the reading without them. A new citation needs a digest item that states the fact;
   the verifiers check these sentences first. Then run `report_check.py` again to 0 failures,
   so every new id exists before claims are selected. A screener that fails its one relaunch:
   delete its `batch_{k}.json` and any `labels_{k}.json` before `--apply`; its sentences stay
   unscreened.
3. `python {SKILL}/scripts/select_claims.py --run-dir {RUN} --cap {10|25}`. The cap is the
   tier's; keep it as the table sets it.
4. Launch one `research-verifier` per batch, all in one message, `model: opus`. Pass the paths
   only; never the report, the brief or any reasoning:

```text
Judge the claims in the batch below, following your agent definition.

- Run directory: {RUN}
- Skill directory: {SKILL}

<assignment>
- Batch: {RUN}/claims/batch_{k}.json
- Write verdicts to: {RUN}/claims/verdicts_{k}.json
</assignment>
```

5. `python {SKILL}/scripts/apply_verdicts.py --run-dir {RUN}`. Resolve any error it lists by
   relaunching that verifier once. When that verifier fails again, delete its `batch_{k}.json`
   and any `verdicts_{k}.json`, re-run the script, and list that batch's sentences under
   Disagreements and limits as unverified.

## 6. Patch and check

1. For each `contradicted` patch whose source is not yet in `evidence.jsonl`: run
   `fetch_page.py --run-dir {RUN} {source} --json`, then Write one evidence item for the found
   passage (the claim's sub-question, `stance: opposes`, the quote copied from the cached page,
   and for a figure its `value`, `metric`, `scope`, `period`, `status` and `originator`) to
   `{RUN}/claims/opposing.jsonl`. Run `python {SKILL}/scripts/check.py --run-dir {RUN} --append
   {RUN}/claims/opposing.jsonl` once for all of them, fix any item it fails, and cite the ids it
   prints when the sentence states both values.
2. Edit each sentence in the patch list, one Edit per sentence, as its action says and as the
   reason and the found passage that `apply_verdicts.py` prints say. Leave every other sentence
   as it is.
3. `python {SKILL}/scripts/report_check.py --run-dir {RUN}`. Fix each failure at its line and
   re-run until it passes.

## 7. Translate

When the request was written in a language other than English, translate `report.md` in one pass
with the Write tool into `{RUN}/draft.{lang}.md` (`lang` an ISO 639-1 code such as `ja`):

- keep every heading and every marker `[E..]` and `[K..]` in place;
- keep every number at the value the English states, in Arabic digits. A number may be
  regrouped into the language's own units ("JPY 462.0 billion" as "4,620億円", "6.82 million"
  as "682万"), with the same digits and no further rounding; the check compares values, so
  "462億円" for "JPY 462.0 billion" fails. Add no figure the English does not have; a month
  or a count of 12 or less that the language writes in digits ("3月", "2つ") is accepted;
  dates stay `YYYY-MM-DD`;
- keep names that contain digits (H1, Q3, FY2025, GPT-4) as written;
- keep verbatim quotes and proper names as they are;
- write the field's own terms, in the register of a business report in that language.

Then `mv {RUN}/draft.{lang}.md {RUN}/report.{lang}.md && python {SKILL}/scripts/report_check.py
--run-dir {RUN} --translation {RUN}/report.{lang}.md` and fix each mismatch.

## 8. Deliver

The final message, in the request's language: the Answer in 2-5 sentences with its ids; up to
five key findings with ids; up to three points from Beyond the question with ids; the opposing
evidence and the limits; one line naming the leads not pursued, which `sources.md` lists; the
verification counts
(claims verified, supported, patched) and the screen counts, taken from the `verified` and
`screened` lines the last `report_check.py` run printed; the paths of `report.md`, the translation if any,
`sources.md`, `facts.md` and `brief.md`. Put nothing in it that `report.md` does not say.

## Errors

| Situation | Action |
|---|---|
| The Agent tool is absent (a subagent depth limit) | a lead returns `{"error": "the Agent tool is unavailable"}`; the main session runs this procedure itself |
| WebSearch returns a budget-exceeded string | record it in the brief's Notes; raise `CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION` next time |
| A script exits 2 | read its message, fix the input, re-run once |
| `data_search.py` exits 3 | the provider's key is not set; use the web route and record the provider in the brief's Notes |
| `calc.py` exits 1 | an input has no `value`, holds a range or did not pass; state the inputs as the sources print them and leave the derived number out |
| `report_check.py` still fails after two fixes | deliver with the failure stated under limits |
| A lead stops early | relaunch it on the same `{RUN}`; it resumes at the first missing file of brief.md, the collect files, evidence.jsonl, outline.md, report.md, screen.json, verdicts.json, report.{lang}.md |

`sources.md` and `facts.md` are written by `report_check.py` on every run: the cited sources,
the calc ledger, the gaps, the leads, the data sources queried and skipped, the pages no fetch
could read, the picked frames' "Beyond desk research" lists and the search log in the first;
the figure items, one row each with its value, metric, scope, period, status and originator,
in the second. Edit neither by hand.
