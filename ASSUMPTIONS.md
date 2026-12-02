# Assumptions and definitions

The definitions, rules and data decisions behind the numbers, and what comes next. Each entry gives the rule, why, and where it sits in the code. Section numbers double as the `rule` IDs in `output/flags.csv`, which lists every data fix and flag (also on the dashboard's Data quality page).

The data is synthetic (`generate_data.py`, see the README). The generator plants every problem described in sections 3 and 4 and records how many in `data/planted_issues.json`, and `tests/test_pipeline.py` checks that the pipeline finds each one. The counts for the committed data are on the Data quality page and in `output/flags.csv`.

## 1. Definitions

| Term | Meaning |
|---|---|
| Pair | One part at one location. |
| Pieces | Every quantity and calculation is in pieces (eaches). |
| Pallet equivalents | Pieces ÷ `qpc` (pieces per standard pallet), per part, then summed. A measure of space, not counted pallet positions. 500 pieces with a `qpc` of 250 is 2. |
| Direct demand | Customer demand served from a site. |
| Planned restock | The Replenishment rows: the GDC's monthly plan to ship to a PDC (`ship_to`). A month and a quantity, no date. |
| Open supply | The incoming supply lines, each with an ETA: supplier POs, and GDC transfers already on the road to a PDC. |
| WOS | Weeks of supply: today's on-hand ÷ average weekly demand over the first three forecast months (5.2). |
| Status | Stockout (demand, nothing on hand), Short (under 4 weeks), Healthy (4 to 26), Excess (over 26), No demand (none at that site in 24 months) (5.3). |
| Dead stock | No demand, and the part has no demand anywhere in the network. |
| Wanted elsewhere | No demand here, but customer demand for the part at another site. |
| Backorder | Stock below zero: orders taken with nothing on the shelf (4.6). |
| Run-out date | The first day the projection ends with at least one whole piece of demand unmet (5.5). |

Dates: on-hand is as of 2026-10-22, the forecast runs Nov 2026 to Oct 2028 (24 months), and the supply review runs to 2027-01-31.

Files join on `part_number` plus location, never on `part_description`: names repeat across parts. A supply line is one PO line (`po_number` + `po_line`).

**Planned restock comes in whole pallets.** The restock plan ships whole pallets, while on-hand, POs and customer demand are loose pieces. That pattern is what lets a missing pallet size be recovered (4.9) and why restock is timed as one monthly shipment (5.5).

## 2. Reading the raw files

**2.1 The files in `data/` are never edited.** Every fix happens in code, so it can be traced and rerun.

**2.2 Every column is read as text, then converted in one place.** A default read guesses types without warning: a quantity column with thousands commas (`1,041`) loads as text, and blank cells and `N/A` become the same missing value. Reading as text keeps every raw value countable, and the conversion stops with an error on any value it does not recognize. *Code: `src/load_raw.py`, `src/standardize.py`.*

## 3. Standardizing formats

These steps change how a value is written, never what it means, and no row is added or removed. Every change is counted in `output/standardizing_log.csv` and shown on the Data quality page.

| | Field | Raw examples | Rule | Why |
|---|---|---|---|---|
| 3.1 | Part numbers | `sku16`, `SKU-53`, ` SKU24`, `SKU0022` | Drop case, dashes, spaces and leading zeros | Every spelling then matches the part master, except the parts that are really missing from it (4.10). No two parts collapse into one. |
| 3.2 | Locations (`location`, `destination`, `ship_to`) | `gdc`, `Global DC`, `PDC-3`, `pdc3` | One name per site | Every raw spelling collapses to exactly the four sites, with nothing left over. |
| 3.3 | Demand type | `DIRECT`, `Direct `, `Replen` | Direct or Replenishment | Every Replenishment row is at the GDC with a PDC in `ship_to`, and no Direct row has one. |
| 3.4 | Planner and part type | `MAYA PATEL`, `filter ` | Labels that differ only in case or spaces are one label, in its most common spelling | Nothing genuinely different is merged. |
| 3.5 | Quantities | `38.0`, `"1,041"` | Whole numbers, commas removed | No quantity has a real fraction. Blank and `N/A` stay missing until cleaning (4.8). |
| 3.6 | Dates | `2026-11-13`, `11/15/2026`, `04-Dec-2026` | Slash dates are month/day | Read as month/day, every ETA lands after the snapshot and inside the review window. |

*Code: `src/standardize.py` (`standardize_part_number`, `standardize_location`, `standardize_demand_type`, `standardize_label`, `parse_quantity`, `parse_date`).*

## 4. Cleaning decisions

Nothing is dropped or changed silently: every row set aside, changed or odd gets a flag saying what was found and what it might mean, such as "possible double entry, check with the buyer". The flags, with their full text, are in `output/flags.csv`, the workbook's `flags` sheet and the Data quality page. The cleaned files are in `output/clean/`. *Code: `clean_all` in `src/clean.py`.*

**4.1 A part at a location with no inventory row has 0 on hand.** The inventory file has no blank cells, so a missing row is the only way stock goes unrecorded, and 0 shows the pair instead of hiding it. *Code: `fill_missing_sources` in `src/master_table.py` (column `has_inventory_row`).*

**4.2 A demand row of zeros in all 24 months counts as no demand.** The plan treats it like a missing row: the GDC plans no restock for it. *Code: `label_pairs` in `src/master_table.py`.*

**4.3 The output covers every pair with an inventory row, real demand or incoming supply.** A pair whose only record is an all-zero demand row is set aside and flagged (possibly a forecast row left over for a part the site no longer carries). *Code: `label_pairs` and `set_aside_empty_pairs` in `src/master_table.py`.*

**4.4 Exact duplicate rows: one copy is kept.** Once copies are dropped no key repeats anywhere, so each copy is the same record exported twice. Keeping both would double a PO line's quantity. *Code: `drop_exact_copies` in `src/clean.py`.*

**4.5 Supply lines that look alike are all kept, and flagged.** Lines that send the same part and quantity to the same site on different PO lines and dates may be a double entry, but each has its own PO number and line, and ordering the same lot size again is common, so nothing proves it. If one is a double entry, that part's supply is overstated. *Code: `flag_look_alike_supply` in `src/clean.py`.*

**4.6 Negative on-hand is kept as a backorder.** Most likely orders taken while the shelf was empty. Resetting to 0 would hide pieces already owed: incoming supply fills the backorder first. WOS is 0 and status is Stockout. *Code: `flag_negative_on_hand` in `src/clean.py`.*

**4.7 A negative forecast month is treated as a blank and filled as in 4.8.** Neither demand nor a planned shipment can be negative. Zero would understate the month, and flipping the sign fits some cells but not others; the average of the neighboring months fits all of them. *Code: `fill_forecast_gaps` in `src/clean.py`.*

**4.8 A blank forecast month gets the average of the month before and the month after** (the last month takes the month before). A blank means unknown, not zero. None falls in the first three months, the WOS window, so WOS uses only real forecast numbers. Filled restock months are not rounded to pallets. *Code: `fill_forecast_gaps` in `src/clean.py`.*

**4.9 A missing or zero `qpc` is estimated from the restock pallet pattern.** Since restock comes in whole pallets (section 1), the largest number that divides every restock month of a part is its `qpc`, and it is marked "estimated" in the output. `qpc` only turns pieces into pallets, so WOS and status never depend on it. *Code: `estimate_missing_qpc` in `src/clean.py`, run before 4.7 and 4.8 so filled months never feed it.*

**4.10 Parts not in the part master are kept and flagged, not mapped to a known part, and not called dead stock.** The pieces are real, so they stay in piece totals; with no `qpc` they are left out of pallet totals, and every pallet figure says so. A missing forecast doesn't prove a part obsolete, so they are not dead stock. Each gets a best guess when it looks like a single-digit typo of a known part (`SKU907` for `SKU007`), and where the guessed part has stock at the same site, that row is flagged too, with what the stock would become. No stock is moved to a guess. *Code: `flag_unknown_parts` and `flag_rows_a_guess_would_change` in `src/clean.py`.*

## 5. Method

**5.1 Which demand counts at each site.** A PDC's demand is its own Direct row. The GDC's demand is its own Direct row plus all its Replenishment rows, because both leave its shelf, to customers or to a PDC. PDC Direct demand is never added to the GDC as well, and a GDC transfer is incoming supply at the PDC it is heading to, never at the GDC (it has already left).
- Why: the restock plan already turns PDC demand into GDC shipments. Adding PDC demand to the GDC would count the same pieces twice.
- In round numbers: PDC1 sells 100 a month, and the GDC sells 50 to its own customers and plans to ship PDC1 80. The GDC needs 50 + 80 = 130 a month, not 50 + 100 + 80 = 230.
- Side effect: restock months are whole pallets and often zero, so GDC demand is lumpy from month to month (handled in 5.2).

*Code: `demand_by_pair`, `restock_in_by_pair` and `supply_by_pair` in `src/master_table.py`.*

**5.2 Weeks of supply (WOS) for today's stock.** WOS = on-hand ÷ average weekly demand over Nov 2026 to Jan 2027, where weekly demand = (Nov + Dec + Jan) ÷ 13.14 (the window's 92 days ÷ 7). Demand follows 5.1, and months with no planned restock count as zeros. On-hand of 0 or less gives WOS 0 (4.6), and a pair with no demand gets no WOS.
- Why the next 3 months: it is the demand today's stock will actually meet, it keeps the forecast's seasonality instead of averaging it away over two years, it uses only real forecast numbers (4.8), and all open supply lands inside it.
- WOS counts from the snapshot, Oct 22: the 10 days before November have no forecast, so they count at November's rate, not as free cover.
- Known limit: one average rate can hide timing (a heavy first month). The dated projection (5.5) shows it, and the timing flag in 5.3 catches it.

*Code: `add_wos` in `src/weeks_of_supply.py`.*

**5.3 Inventory status.** Every pair gets one of five statuses from its WOS (5.2). The lines are a choice, and the same at all four sites.

| Status | Rule |
|---|---|
| Stockout | Demand, but WOS 0: nothing on hand, a backorder, or no inventory row |
| Short | WOS above 0 and under 4 weeks |
| Healthy | WOS from 4 to 26 weeks |
| Excess | WOS over 26 weeks |
| No demand | No demand at this site in any of the 24 months. `no_demand_reason` says why: dead stock, wanted at another site, or not in the part master (4.10, never dead stock) |

- Why 4 weeks: it is about one restock cycle. The GDC plans restock month by month, so a site with less than a month of stock is likely to run out before the next delivery.
- Why 26 weeks: normal deliveries should not look like Excess (whole pallets make some deliveries several months of demand at once); restocking takes time (open supply lands up to about 12 weeks after the snapshot, so a site waiting on a slow order needs that much stock to bridge the wait); and a higher line would hide most of the excess.
- Why the same lines everywhere: open supply lands over the same span at the GDC and the PDCs, so nothing in the data shows one site waiting longer than another.
- Watch list: Healthy pairs above 13 weeks stay Healthy, but are counted as a group in the DC summary (5.4).
- Timing flag: a pair with 4 weeks or more that still runs out within 4 weeks, when the forecast is walked month by month, keeps its status and gets the flag "runs out sooner than WOS suggests".

*Code: `label_status`, `label_no_demand_reason` and `flag_early_run_out` in `src/status.py`.*

**5.4 DC-level summary.** One row per DC, plus an all-sites row, in three parts:
1. **Status mix:** pairs in each status (5.3), as counts and as shares of the DC's pairs. This leads the view.
2. **Space, in pallet equivalents:** on hand, above the 26-week line (Excess pairs only), dead stock, and wanted at another site, with nothing counted twice. Parts not in the part master are shown in pieces (4.10).
3. **Action counts** that overlap the statuses and are never added to them: the watch list and the timing flags (5.3).

- Why a status mix and not one WOS number: one number hides the spread (a site's average WOS can be several times its median), and an average lets excess on some parts hide shortages on others. The status mix is WOS sorted into the 5.3 bands, so it keeps the spread, and WOS per pair stays in the output.
- Why count pairs: a missing cheap part can stop a repair just like an expensive one, and the data has no cost or criticality to weight by.
- Why pallet equivalents for space: pieces mix fasteners (hundreds per pallet) and pumps (a handful), and pallet equivalents put them on one scale of warehouse space.

*Code: `build_dc_summary` in `src/dc_summary.py` (it checks that the all-sites row adds back to the master table) and `plot_status_mix` in `src/status_chart.py`.*

**5.5 Incoming supply review: a dated projection to Jan 31.** Every pair is projected day by day from the snapshot to 2027-01-31, in whole pieces: stock = on-hand + supply landed + planned restock received − demand, so far. Each PO line lands in full on its ETA, stock below zero is a backorder (4.6), and a day that ends with at least one whole piece of demand unmet is a day without stock. Each pair gets a run-out date, its days without stock, and its stock, WOS and status on Jan 31 (the 5.2 rate and the 5.3 lines). Each PO line gets a verdict and an action.
- Why a dated projection and not WOS after supply: a delivery that lands after the shelf is empty does not prevent the stockout.
- Why Jan 31: all open supply lands by mid-January, so every line lands with time left to see its effect, and it is the same window as WOS. The data has no order dates, so lead times are unknown, and no new order is assumed to land before Jan 31.

**Timing: customers buy every day, planned restock ships once a month.** Planned restock has a month and a quantity but no date, and comes in whole pallets, which reads as one monthly shipment: it ships on the 1st of the month it covers. Customer demand is loose pieces, so each month's demand is spread evenly over its days in whole pieces.

**Planned restock at the PDCs: only what the GDC can send.** The GDC fills all its orders in date order, its own customers and the PDCs alike. When it is empty, orders wait, and a landing PO serves them first. Restock counts at the PDC on the day it leaves the GDC. Counting the full plan would be too hopeful; leaving restock out would be too gloomy. GDC transfers already on the road count apart from the plan.

**No restock before November.** The plan has no October rows, so no restock moves from Oct 22 to 31, while customers keep buying at November's rate. Flag, on PDC pairs that run out before November while the GDC holds the part: "runs out before the restock plan starts".

**Verdict for each PO line** (a later rule wins):
- on time: keep.
- adds to excess: part of the line sits above 26 weeks on Jan 31. Push out or cut those pieces (for a transfer already on the road, cut the next planned restock).
- lands too late: the site is already short when it lands. Expedite the PO, or bridge a transfer from another site.
- no demand here or anywhere: redirect to a site with demand, or cancel or return.
- not in the part master: check the part number before it lands (4.10).

**GDC shortfalls.** A GDC part that runs out by Jan 31 is "order now" when no PO lands after it runs out, and "expedite the open PO and check it covers the gap" otherwise.

**Moves.** Spare stock (above 26 weeks at an Excess pair, or at a no-demand pair another site wants) goes to the biggest backorder first. At the GDC only its own customers count as need, because restock it can't send already shows up at the PDCs. A move against the usual GDC to PDC route says "check if a transfer is possible". The list is candidates to check, not a plan. Caveat, shown in the dashboard's worked example: GDC stock can look Excess on the Nov to Jan rate when it is really a PDC's later restock, held early; sending it to that PDC now is still right, but the GDC then needs an order.

**Known limits:**
- The real restock cadence and GDC to PDC transit time are unknown, taken as once a month on the 1st and zero.
- Demand is the expected pace, not random, so run-out dates are expected dates and safety stock is not modeled.
- Each PO lands in full on its ETA.
- Moves are matched greedily, biggest need first, not optimized, and have no minimum size.

*Code: `src/supply_review.py`: `project_stock` for the projection (saved as `output/daily_stock.csv`), `review_supply_lines`, `gdc_shortfalls` and `suggest_moves` for the lists, `flag_before_restock_plan` for the October flags.*

**5.6 The planning agent.** A language model answers planning questions in plain English but never computes a number. It picks one of four tools (`run_sql`, `show_chart`, `make_chart`, `what_if_move`) and their inputs, such as a read-only SQL query, and writes the words. Every number, table and chart comes from `output/` through our code, because the output tables already hold every derived number and recommendation.
- Each tool sends its full table or chart straight to the page. The model sees only a preview (the first 20 rows and the row count), enough to write its answer, and its advice comes from the pipeline's verdict and action columns. "How I got this" under each answer shows every step and its SQL.
- The what-if shows today's WOS and status at both sites (5.2, 5.3). It does not rerun the projection to Jan 31, and the answer says so.
- The model runs through an OpenAI-compatible gateway (ASU CreateAI by default); the app offers Claude and GPT models.
- The app is meant to be shared by link, so it has limits. Each model call writes at most 4,000 tokens. A query that runs over 3 seconds or returns over 50,000 rows is stopped and the model is asked to group or filter (the biggest table has about 33,000 rows). The public demo answers 20 questions per visit and 100 a day on one model; `DEMO_LIMITS=off` lifts those two for local use (`planning_agent/public_demo.py`).
- `planning_agent/evaluate.py` checks the agent on a question set built from the data (`src/examples.py`): the right tool, the right facts, and no number that appears nowhere in what the model saw.

*Code: `planning_agent/` (`tools.py` for the tools, `prompt.py` for the rules).*

## 6. What comes next

The copilot checks one snapshot against the plan that already exists. Next, it grows into a small digital twin of the network: the same data and rules, run forward many times, so a planner can test a choice before making it. The dashboard and the agent are its front end.

**Forecasting.** Today the forecast is an input. A forecasting tool would fit demand per part and site from history (seasonal baselines first, then intermittent-demand methods for slow movers), report forecast error, and feed both the projection and the safety-stock rule below.

**Optimization.** Let a model choose the plan instead of only checking it: multi-period inventory planning on a two-level network (suppliers feed the GDC, the GDC feeds three PDCs).
- Decisions, per part and month: supplier orders into the GDC, shipments from the GDC to each PDC, and the stock each site carries.
- Rules: stock balance at every site and month (backorders carry forward, as in 4.6), shipments in whole pallets (`qpc`), a minimum stock level, and a space limit per site in pallet equivalents.
- Goal: the lowest holding cost plus a penalty for each piece short, and possibly a fixed cost per shipment.
- A smaller first step: optimize the rebalancing moves (5.5) as a transportation problem instead of matching them greedily.

**Simulation: stock, space and workload, day by day.** Run the projection many times with demand drawn around the forecast:
- Service risk: each run-out date becomes a range, and the Short and Excess lines can be set per part from lead time and demand variability (a safety-stock rule) instead of 4 and 26 weeks for every part.
- Warehouse occupancy: pallet equivalents on hand per site and week, against each site's capacity.
- Receiving and shipping load: pallets arriving and leaving per site and day, to show the peak days a dock has to absorb.
- Before and after: the same runs for today's plan and for a changed one, side by side.

**What-if analysis for disruptions.** Rerun the full projection under a scenario (a PO that slips 2 or 4 weeks or arrives short, a site stopped for a week, a demand spike for one part type) and show which pairs newly run out, and when.

**Cost and criticality.** With unit costs and a criticality class per part, rank shortages by service impact and show the money tied up in excess and dead stock.

**The agent.** The optimizer, the forecast and the simulation as tools; an orchestrated run on each new snapshot that drafts the planner's action list for approval; and its tools offered as an MCP server so other agents and BI tools can call them.
