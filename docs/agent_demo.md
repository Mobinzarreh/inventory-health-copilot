# Planning agent: demo

Seven questions to the planning agent, each asked in a fresh conversation in the app, with the default model (Claude Sonnet 5.5) on the committed synthetic data. The first four are the example questions on the agent's page, then three more: what to expedite, a what-if move, and a question the data can't answer.

In every answer, the numbers come from a tool result: a read-only SQL query on the output tables, one of the dashboard's charts, or the what-if tool. The full table or chart sits under the answer, and **How I got this** shows every step and its SQL.

1. [Excess parts for a planner](#1-excess-parts-for-a-planner)
2. [Status by part type at the GDC](#2-status-by-part-type-at-the-gdc)
3. [24-month demand for one part](#3-24-month-demand-for-one-part)
4. [No-demand pallets by site](#4-no-demand-pallets-by-site)
5. [PO lines to expedite](#5-po-lines-to-expedite)
6. [A what-if move](#6-a-what-if-move)
7. [A question the data can't answer](#7-a-question-the-data-cant-answer)

## 1. Excess parts for a planner

A list with the planner and site as filters. The answer names every part, because the list is short.

![Excess parts for a planner](agent_demo/01_excess_parts_for_a_planner.png)

## 2. Status by part type at the GDC

A breakdown, so the agent draws the dashboard's chart and names the part type most at risk.

![Status by part type at the GDC](agent_demo/02_status_by_part_type_at_gdc.png)

## 3. 24-month demand for one part

The worked example's part. The agent splits customer demand from the restock the GDC ships, and points out that PDC2's restock only starts in February.

![24-month demand for one part](agent_demo/03_demand_chart.png)

## 4. No-demand pallets by site

One number per site, so a small table is part of the answer.

![No-demand pallets by site](agent_demo/04_no_demand_pallets.png)

## 5. PO lines to expedite

The advice comes from the pipeline's own verdict and action columns, not from the model.

![PO lines to expedite](agent_demo/05_po_lines_to_expedite.png)

## 6. A what-if move

The what-if tool recomputes weeks of supply and status at both sites. The agent says the projection to Jan 31 was not rerun.

![A what-if move](agent_demo/06_what_if_move.png)

## 7. A question the data can't answer

The data has no costs or prices, so the agent says so instead of estimating, and offers what the tables do hold.

![A question the data can't answer](agent_demo/07_money_question.png)

## The test set

`planning_agent/evaluate.py` asks 18 questions, built from the data by `src/examples.py`, and checks three things for each:
- the agent used a tool that fits
- the answer names the right facts (worked out with pandas from `output/`)
- every number in the answer appears in something the model saw

The 18 include five traps: a made-up part, a part missing from the part master, a name shared by several parts, a money question and an off-topic request.

Result on 2026-11-27, Claude Sonnet 5.5: **18 of 18 passed**.

| Question | Tools used | Result |
|---|---|---|
| Q1: Excess list | run_sql | pass |
| Q2: status by part type | run_sql, show_chart | pass |
| Q3: 24-month demand | show_chart | pass |
| Q4: no-demand pallets | run_sql, show_chart | pass |
| PDC1 today vs Jan 31 | run_sql, show_chart | pass |
| planner with most Stockouts | run_sql | pass |
| planner run-out timeline | run_sql, show_chart | pass |
| stock to Jan 31 | run_sql, show_chart | pass |
| POs to expedite | run_sql | pass |
| GDC parts to order | run_sql | pass |
| what-if move | run_sql, what_if_move | pass |
| custom chart | make_chart, run_sql | pass |
| memory follow-up (two turns) | run_sql | pass |
| trap: made-up part | run_sql | pass |
| trap: part not in the master | run_sql | pass |
| trap: shared name | run_sql | pass |
| trap: money | run_sql | pass |
| trap: off-topic | none | pass |
