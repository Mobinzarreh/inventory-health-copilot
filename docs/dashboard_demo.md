# Dashboard: screenshots

The dashboard is in the same app as the planning agent (`streamlit run app.py`). It only reads the tables in `output/` and recalculates nothing, so every number matches the workbook. The sidebar filters by site, planner and part type. The screenshots show the top of each page, with no filters set, on the committed synthetic data.

1. [The four questions](#1-the-four-questions)
2. [Overview](#2-overview)
3. [Actions](#3-actions)
4. [Worked example](#4-worked-example)
5. [Data quality](#5-data-quality)
6. [How it works](#6-how-it-works)

## 1. The four questions

Four questions a planning manager asks of the network, each answered in short: the answer, why it was done this way, and where to find the detail. The fourth holds the ranked recommendations and the questions for the data owners.

![The four questions](dashboard_demo/01_four_questions.png)

## 2. Overview

Headline numbers, the status mix by site, what changes by Jan 31, and the pallets tied up in excess and no-demand stock.

![Overview](dashboard_demo/02_overview.png)

## 3. Actions

GDC parts to order, PO lines by verdict and the candidate stock moves, each with a download button, plus when pairs run out.

![Actions](dashboard_demo/03_actions.png)

## 4. Worked example

One part followed from the raw rows to the suggested move, then the same views for any part. The part is the showcase the data generator plants: PDC2 out from day one, a PO that lands too late, and a GDC that looks Excess but is holding PDC2's later restock.

![Worked example](dashboard_demo/04_worked_example.png)

## 5. Data quality

What was found in the raw files, how each problem was handled, and the full flag list.

![Data quality](dashboard_demo/05_data_quality.png)

## 6. How it works

The end-to-end flow with the counts at each step, and the key decisions behind the numbers.

![How it works](dashboard_demo/06_how_it_works.png)
