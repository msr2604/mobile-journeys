# The dashboard

`journey serve` starts a page at http://127.0.0.1:8787, on this computer only. It shows;
it starts nothing.

![The journey dashboard for the Wikipedia app: one sentence on how many journeys worked, the four steps, a card for each group of people with a coloured bar of how their journeys went, and the five biggest problems](images/dashboard.png)

## 👀 Three views

| View | What it shows |
|---|---|
| **Now** | who has trouble with the app, the biggest problems, and every journey; what is running; time, cost and coverage under **Run details** |
| **Runs** | every run so far, newest first; open one to see it as it was |
| **Issues** | what the modules found, grouped by who it affects, worst first; links to the scorecard and the modules page |

## 🧩 Picking modules

The modules page lists every module. Tick the ones you want, and it gives you the
`journey build` command to copy and run in a terminal.

![The modules page of the dashboard for Wikipedia: tick boxes for each module, grouped by quick, needs a second pass, and only when you ask, with the command to run below](images/modules-page.png)

## 📄 Without a server

Each run also writes `report.html`: the dashboard frozen at the end of the run. Open it
in a browser. It shows pictures from other runs too, so pass on the whole `runs/` folder.
