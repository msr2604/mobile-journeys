# live

The views: a local dashboard, a terminal view, and the one-file report. All read-only.

| Item | What |
|---|---|
| **Takes in** | the files the other parts wrote: the journey list, the event log, the run's steps, results, `activity.json` |
| **Gives back** | one picture of an app (`app_state`), shown as a web page, in the terminal, or frozen in `report.html` |
| **Uses a model** | no, and never a phone |
| **Depends on** | the other parts' records only |

## Use it alone

```bash
journey serve                   # http://127.0.0.1:8787
journey watch wikipedia         # the same list, live, in the terminal
journey report wikipedia        # report.html: the dashboard frozen, no server needed
```

To pass a report on, pass on the whole `runs/` folder with it.

![A journey's page: what happened, with a screenshot of each step, then who could do it: one line per group of people, marked has problems, worth a look or fine](../../../docs/images/journey-page.png)

## What it shows

| View | What |
|---|---|
| Now | what is running, the latest screen, journeys, coverage, time and cost |
| Runs | every run, and each walk made for modules |
| Issues | what the modules found; the scorecard; walks that stopped short |
| A journey | each module's result, and the walk it was judged on |

## Safety

- Binds to 127.0.0.1, answers only to a local host name, and only to GET.
- Serves the page, the state, your notes and workspace screenshots. Starts nothing.
- When journey's code on disk is newer (`CodeWatch`), the page asks for a restart.

## Inside

| File | Job |
|---|---|
| `state.py` | the picture |
| `progress.py` | what is running now |
| `server.py` | the local server |
| `terminal.py` | the terminal view |
| `feed.py` | what changed, in words |
| `page.py` | joins the page's files into one |
| `web/` | the page. `model.js`, `render.js` and `pages.js` are pure functions; only `app.js` touches the document |
