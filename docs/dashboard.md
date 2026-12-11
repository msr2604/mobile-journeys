# The dashboard

`journey serve` starts a page at http://127.0.0.1:8787, on this computer only. It shows;
it starts nothing.

![The journey dashboard after a walk of the Wikipedia app: what ran last, how many journeys were walked and how each ended, screens covered, time, cost, and the list of journeys](images/dashboard.png)

## 👀 Three views

| View | What it shows |
|---|---|
| **Now** | what is running and how long it still needs; the phone's latest screen; the latest run's journeys, coverage, time and cost |
| **Runs** | every run so far, newest first; open one to see it as it was |
| **Issues** | what the modules found, one row per kind of problem; links to the scorecard and the modules page |

## 🧩 Picking modules

The modules page lists every module. Tick the ones you want, and it gives you the
`journey build` command to copy and run in a terminal.

![The modules page of the dashboard for Wikipedia: tick boxes for each module, grouped by quick, needs a second pass, and only when you ask, with the command to run below](images/modules-page.png)

## 📄 Without a server

Each run also writes `report.html`: the dashboard frozen at the end of the run. Open it
in a browser. It shows pictures from other runs too, so pass on the whole `runs/` folder.
