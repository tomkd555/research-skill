# Frame: market and industry

For a request about a market or an industry: its size and growth, its structure, its players,
its demand, its rules. The lead takes Coverage into the brief's Territory; a collector reads
Sources and Reading before its first search.

## Coverage

- Definition: what the market includes and leaves out, the level it is measured at
  (manufacturer shipments, retail sales, vendor revenue, transaction value, volume) and the
  geography.
- Size and growth: the latest actual, the history behind it and the forecasts, each with the
  body that produced it.
- Structure: the segments, the value chain and who holds the margin, the channels.
- Players and shares: the leaders, the basis of each share, concentration, entries and exits.
- Demand: the buyers, what they buy it for, price levels, substitutes.
- Supply: inputs and their cost, capacity, technology, dependence on imports.
- Rules: regulation, standards, licences, subsidies, and the changes pending.
- Change: what happened in the 12 months before the as-of date and what is scheduled.

## Sources

| What | Where | Route |
|---|---|---|
| Official statistics: production, shipments, sales, household spending, trade | e-Stat tables; the ministry's own statistics pages; customs trade statistics; for other countries the national statistics office, Eurostat, the World Bank | `data` (`estat`, `worldbank`), else `web` |
| Member statistics of the industry association | the association's statistics page, often a PDF or a spreadsheet | `web` |
| A research firm's estimate and forecast | the firm's own press release for the paid report: it prints the headline figure, the definition and the method note | `web` |
| What the leaders sell | segment revenue and the description of the business in each leader's annual filing | `data` (`edinet`, `edgar`), else the investor-relations page |
| Events, entries, exits, prices | trade press, company releases, regulator announcements | `web` |

- Search in the language of the market, with the field's term and the year: `{market} 市場規模
  {year}`, `{market} 出荷統計`, `{association} 統計`, `{market} market size {year}`, then
  `filetype:pdf` and the association's or the ministry's domain.
- A figure in an article, a slide or an investor presentation belongs to the body it names.
  Follow it to that body's release and quote the release.
- The paid body of a research report is out of reach. Record it as a lead with `kind: deeper`
  and the report's title, so the reader knows what a purchase would add.
- A page that sells a report and prints a round growth rate with no method and no base figure
  is grade C from a party that gains: collect it only to show that the figure circulates.

## Reading

- A market size is a definition before it is a number. Record in `metric` the level it is
  measured at, in `scope` the geography and the segments included, in `period` the year and
  whether it is fiscal or calendar. Two sizes of "the same market" that differ nearly always
  differ in one of these, and the report says which.
- A forecast is `status: forecast` with its originator and the year it was made. A growth rate
  computed to a forecast year is a forecast too.
- A share needs its denominator: which definition of the market, value or volume, which year.
  A share or a rank the company claims for itself is self-reported.
- `originator` is the body that produced the figure, wherever it was read. Reprints of one
  estimate are one source.
- A total-addressable-market figure in a company's own material is an estimate by the party
  that gains.
- Unit traps: 百万円 and 億円 column heads, thousands and millions, nominal and real, fiscal and
  calendar years, the date of a currency conversion. Copy `value` as printed and leave the
  conversion to `calc.py`.

## Beyond desk research

- Transaction prices, discounts and margins by channel.
- Shares by segment, region or customer group that no body publishes.
- What buyers weigh when they choose and why they switch.
- Entries, exits and capacity plans not yet announced.
- The segment tables and the estimation method inside paid research reports.
