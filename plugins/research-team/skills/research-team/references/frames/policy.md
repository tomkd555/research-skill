# Frame: policy, regulation and technology trends

For a request about a rule or a technology and where it is heading: the text of the law, its
status, who it covers, how it is enforced, what is being discussed, the standards and the
roadmaps. The lead takes Coverage into the brief's Territory; a collector reads Sources and
Reading before its first search.

## Coverage

- The rule: the instrument (act, cabinet order, ministerial ordinance, guideline, notice), the
  article, the competent authority.
- Status and dates: proposed, passed, promulgated, in force; transition periods; scheduled
  reviews.
- Who is covered: the scope, the thresholds, the exemptions.
- Obligations and sanctions, and the record of enforcement.
- Process: where the next change is being discussed and on what timetable.
- Other jurisdictions: the equivalent rules elsewhere and their reach across borders.
- Standards and technology: the standards bodies and versions, the roadmaps, the maturity, who
  has implemented it.
- Reactions: the positions of the industry, criticism, litigation.
- Change: what moved in the 12 months before the as-of date and what is scheduled.

## Sources

| What | Where | Route |
|---|---|---|
| The text of a Japanese law and its amendment status | the e-Gov law API (articles and supplementary provisions; the forms attached to an ordinance and their notes are on the ministry's page) | `data` (`egov`), `web` for forms |
| The text of a rule elsewhere | EUR-Lex, the Federal Register and the eCFR, legislation.gov.uk, the national gazette | `web` |
| What is being discussed | council and study-group materials and minutes on the ministry's site, public-comment notices and results, bills before the legislature | `web` |
| How the rule is applied | the authority's guidelines and Q&A, enforcement announcements, court decisions | `web` |
| Standards and roadmaps | the standards body's own page for the document and its stage; the roadmap as the government or the consortium published it | `web` |
| Macro indicators across countries | World Development Indicators | `data` (`worldbank`) |

- Use a law firm's note or a trade article to find the primary document, then quote the
  primary document.
- Search with the instrument's number and the article: `{law} 第{n}条`, `{law} 改正 施行日`,
  `{council} 資料 {year}`, `Regulation (EU) {year}/{number} Article {n}`.

## Reading

- Status first. A proposal, a passed bill, a promulgated act and an article in force are four
  different facts, each with its own date. The claim names the status and the date, and an
  article that takes effect later than its act says so.
- The e-Gov text is the consolidated text in force on a date: its first line gives the last
  amendment in force. An amendment promulgated and not yet in force is not in it.
- The level of the instrument decides what binds: an act and its orders bind, a guideline or a
  Q&A states the authority's view.
- Council material is discussion and a council report is a recommendation; neither is a
  decision of the government.
- A roadmap year or a policy goal is `status: target`. A standard has a stage (draft, committee
  draft, published) and a version.
- A law firm's summary is an interpretation. Quote the article for the rule and attribute the
  interpretation to its author.
- A rule holds for its jurisdiction and for the parties it covers.
- A vendor's statement about how mature its technology is, is self-reported; a benchmark result
  holds for the tasks named.
- Quote the article in its own language and put the translation in the claim.

## Beyond desk research

- How the authority will read and enforce the rule in a case it has not addressed.
- Guidance given informally and not published.
- When a bill or an amendment will be submitted and in what form.
- The positions industry bodies hold and have not published.
- Legal advice on a specific set of facts.
