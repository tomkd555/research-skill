# Frame: company and competitors

For a request about one company or a set of competitors: what it is, what it sells, how it
performs, what it plans, where it stands. The lead takes Coverage into the brief's Territory
and fills the brief's Entities first; a collector reads Sources and Reading before its first
search.

## Coverage

- Identity: the legal entity and its identifiers, the group it belongs to, where it is listed,
  its fiscal year.
- Business: segments, products, the revenue mix by segment and region, the main customers.
- Financials: revenue, profit and margin, cash flow, investment, headcount, over 3 to 5 years.
- Strategy: the stated plan and its targets, capital allocation, acquisitions, alliances.
- Position: the competitors, shares, and how others describe its strengths and weaknesses.
- Governance and people: the major shareholders, the management, changes in organisation.
- Risks and events: the stated risk factors, litigation, regulatory action, incidents, and what
  happened in the 12 months before the as-of date.

## Sources

| What | Where | Route |
|---|---|---|
| Who the company is | `data_search.py entity`: EDINET code, securities code and corporate number for Japan, CIK for the United States | `data` |
| Audited figures and the description of the business | the annual securities report (有価証券報告書) through EDINET; the 10-K or 20-F through EDGAR | `data` (`edinet`, `edgar`) |
| The latest quarter, the plan, the company's own account | the earnings release (決算短信), the medium-term plan, the integrated report and the presentations on the investor-relations page; timely disclosure | `web` |
| What others say | reporting, industry rankings, regulator and court records, the competitors' filings | `web` |
| An unlisted company | its statutory notice of accounts (決算公告), its own releases, the registry; credit-bureau reports are paid | `web` |

- Resolve the identifier before any search and search with it. Two companies share a name more
  often than a search engine shows, and a brand is often not the legal entity.
- With no key for EDINET, take the same figures from the filing's PDF on the company's
  investor-relations page.
- For each competitor collect the same line items for the same period, so the report can set
  them side by side.

## Reading

- A fiscal year label is not a period. Record the dates in `period`: "FY2024" ends in March
  2025 at one company and in December 2024 at another.
- Record in `scope` whether a figure is consolidated or for the parent alone, and whether it is
  the company's total or one segment. Revenue and operating profit under IFRS, US GAAP and
  Japanese GAAP are not the same measure; name the standard when two companies are compared.
- A later filing restates an earlier period. The `data` route returns the value filed last;
  say so when the report sets it beside a figure from an older document.
- The company's own words come in four kinds: a reported result is `actual`; guidance for the
  current year is `forecast`; a plan figure is `target`; a claim about its rank, its share or
  its market is self-reported and says so in the claim.
- Headcount: consolidated or parent, and whether temporary staff are counted.
- A report about the company carries its date, and the claim says whether the company
  confirmed it.

## Beyond desk research

- Profit by product, customer or contract.
- The customer list and the terms of the main contracts.
- How decisions are made inside the company and why a strategy changed.
- The accounts of an unlisted company beyond its statutory notice.
- Plans and negotiations not yet disclosed.
