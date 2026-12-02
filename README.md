# Inventory Health Copilot

**A supply-chain inventory health check and an AI planning agent for a multi-echelon service-parts network.** It answers the questions a planning manager asks every week: how long will today's stock last, which parts and sites are at risk, does the supply already on order fix it, and what should the planner do first? Every number comes from SQL and code, never from the language model.

**[Try the live app](https://inventory-health-copilot-ka2k2sxu9sibzr89usdxpv.streamlit.app/)** on Streamlit Community Cloud. If nobody has visited for a while, it can take up to a minute to wake up.

![The four questions](docs/dashboard_demo/01_four_questions.png)

## What it does

The network has one Global Distribution Center (GDC), which serves its own customers and restocks three Parts Distribution Centers (PDC1 to PDC3), 100 parts, a 24-month demand forecast, a whole-pallet restock plan, and open supplier POs and transfers.

- **A tested data pipeline** (`run_pipeline.py`, about 3 seconds). It reads messy exports as text and standardizes spellings, numbers and dates. It cleans with a written rule for every decision, and every fix is flagged. It then builds one row per part and site and computes:
  - weeks of supply and an inventory status
  - a roll-up per site
  - a **day-by-day projection to Jan 31** that only counts the restock the GDC can actually send

  Each open PO line gets a verdict (on time, lands too late, adds to excess, no demand). The pipeline also lists the GDC parts to order now and the candidate stock moves between sites. The output is an Excel workbook and CSVs.
- **A dashboard** (Streamlit, six pages):
  - the four questions, answered
  - an overview
  - the planner's actions
  - a worked example
  - the data-quality findings
  - how it works
- **A planning agent** (LangChain and LangGraph). Planners ask in plain English and get answers, charts and breakdowns.
  - The model only picks one of four tools: read-only SQL on the output tables, the dashboard's charts, any other chart, and a what-if stock move. It writes the words.
  - **How I got this** under each answer shows every step and its SQL.
  - An evaluation set checks three things: the agent uses the right tool, names the right facts, and says no number that appears nowhere in what it saw.
- **A synthetic data generator** (`generate_data.py`). It builds a consistent network and then plants the problems real exports have:
  - inconsistent spellings, numbers and dates stored as text
  - exact duplicates and look-alike PO lines
  - negative on-hand, and negative or blank forecast months
  - missing pallet sizes
  - parts missing from the part master

  It records every planted problem, and **the tests check that the pipeline finds each one**, for the committed data and for other seeds.

How each number is defined, and why each rule was chosen, is in [ASSUMPTIONS.md](ASSUMPTIONS.md).

## Run it

Python 3.12. In PowerShell (on macOS or Linux, use `.venv/bin/python`):

```powershell
git clone https://github.com/Mobinzarreh/inventory-health-copilot.git
cd inventory-health-copilot
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe run_pipeline.py              # data/ -> output/, about 3 seconds
.\.venv\Scripts\python.exe -m streamlit run app.py      # the agent and the dashboard
.\.venv\Scripts\python.exe -m pytest                    # 28 checks
```

`data/` and `output/` are committed, so the app runs straight after cloning. To build another network of the same shape, run `generate_data.py --seed 11` and then the pipeline. Every page, the agent's examples and the tests follow the new data, because the example parts and planners are picked from it (`src/examples.py`), not typed in.

## The data: synthetic, with problems planted on purpose

| Planted problem | Rule | In the committed data |
|---|---|---|
| Part numbers, sites, demand types, planners and part types spelled several ways; numbers and dates stored as text in three formats | 3.1 to 3.6 | 979 values in 16 file and column groups |
| Rows exported twice | 4.4 | 11 |
| The same part, site and quantity on two PO lines | 4.5 | 8 pairs |
| Negative on-hand (orders taken with an empty shelf) | 4.6 | 4 |
| Negative and blank forecast months | 4.7, 4.8 | 6 and 42 |
| Missing or zero pallet size | 4.9 | 3, recovered from the whole-pallet restock plan |
| Parts missing from the part master, each a likely typo of a known part | 4.10 | 3 |
| Pairs with demand but no inventory row, and forecast rows of all zeros | 4.1 to 4.3 | 19 and 9 |

The full list, with what each fix did, is on the dashboard's Data quality page and in `output/flags.csv`. `data/planted_issues.json` records what was planted, and `tests/test_pipeline.py` checks the pipeline flags exactly that.

## Output

The workbook `output/inventory_health_check.xlsx` holds these tables as sheets, each also saved as a CSV:

| Table | One row is | Answers |
|---|---|---|
| `inventory_health` | a part at a site | Weeks of supply and status today, and what happens by Jan 31 |
| `dc_summary` | a site, plus all sites | Status mix, pallet equivalents, watch list |
| `supply_review_lines` | an open PO line or transfer | The verdict on each line and what to do |
| `gdc_shortfalls` | a GDC part that runs out by Jan 31 | When it runs out and whether a PO is coming |
| `stock_moves` | a candidate move between sites | Spare stock that could cover a shortage, to check before moving |
| `flags` | one data finding | What looked odd, what it might mean, and the rule in ASSUMPTIONS.md |
| `standardizing_log` | a file and column | Every spelling, number and date format fixed |

`output/` also has `daily_stock.csv` (the day-by-day projection), `status_mix_by_dc.png` and `clean/` (the four input files after cleaning).

## The planning agent

The app opens on the agent. The agent reaches its models through ASU CreateAI, an OpenAI-compatible gateway, so it needs an `ASU_CREATEAI_API_KEY` in a `.env` file in the repo root, which `.gitignore` keeps out of git.

**No CreateAI key?** Everything except the chat still works: the pipeline, the outputs and every dashboard page. To see the agent without running it, read [docs/agent_demo.md](docs/agent_demo.md). To run it on another OpenAI-compatible endpoint (OpenAI, Azure OpenAI, or a self-hosted model), change `CREATEAI_URL`, the key name and the model names in `MODELS` at the top of `planning_agent/agent.py`.

```
ASU_CREATEAI_API_KEY=...
# optional: trace each run in LangSmith
LANGSMITH_API_KEY=...
LANGSMITH_TRACING=true
LANGSMITH_PROJECT=inventory-health-copilot
# optional: lift the public demo's question cap and offer every model on your own machine
DEMO_LIMITS=off
```

**On Streamlit Community Cloud** the app runs from `app.py` on Python 3.12, and the same keys go in the app's secrets in TOML form (`ASU_CREATEAI_API_KEY = "..."`). A public link needs limits, so these are built in:

- 20 questions per visit and 100 a day across all visitors, on one model (Claude Sonnet 5.5). `DEMO_LIMITS=off` lifts these two.
- Each model call writes at most 4,000 tokens.
- A SQL query that runs over 3 seconds or returns over 50,000 rows is stopped, and the agent is told to group or filter instead.

It also runs in the terminal, `.\.venv\Scripts\python.exe -m planning_agent.cli "Which GDC parts need an order?"`, and `-m planning_agent.evaluate` runs its test questions: **18 of 18 passed** with Claude Sonnet 5.5 on the committed data, five of them traps (a made-up part, a part missing from the master, a shared part name, a money question, an off-topic request).

Seven questions with screenshots of the answers are in [docs/agent_demo.md](docs/agent_demo.md), for example a what-if move:

![The agent answering a what-if stock move](docs/agent_demo/06_what_if_move.png)

## Code layout

```
generate_data.py   writes the synthetic network and the manifest of planted problems to data/
run_pipeline.py    runs every step, from data/ to output/
src/               one module per step: config, load_raw, standardize, clean, master_table, weeks_of_supply,
                   status, dc_summary, supply_review, write_outputs, status_chart; synthetic_data (the
                   generator) and examples (example parts and planners picked from the data)
app.py             the app: the planning agent first, then the dashboard
planning_agent/    agent, prompt, tools, database (a read-only SQLite copy of output/), chat_page, cli,
                   evaluate (the test set), public_demo (secrets and limits for the hosted app)
dashboard/         data.py reads output/, charts.py and part_charts.py draw, pages/ holds one file per page
tests/             the pipeline finds every planted problem; the worked example's story holds; repo hygiene
docs/              screenshots: dashboard_demo.md (the six pages) and agent_demo.md (seven questions, the test set)
```

Each `src` module also runs on its own and prints a few hand checks, for example `.\.venv\Scripts\python.exe -m src.supply_review`.

## What comes next

Forecasting and optimization tools for the agent, then a simulation that turns run-out dates into ranges and tests a plan before it is made. Details in [ASSUMPTIONS.md, section 6](ASSUMPTIONS.md#6-what-comes-next).

## License

MIT, see [LICENSE](LICENSE). Built by Mobin Zarreh.
