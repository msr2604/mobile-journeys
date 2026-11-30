# live

The views: a local dashboard, a terminal view, and the one-file report. All read-only.

| | |
|---|---|
| **Takes in** | the files the other parts wrote: the journey list, the event log, the run's steps, results |
| **Gives back** | one picture of an app (`app_state`), shown as a web page, in the terminal, or frozen in `report.html` |
| **Uses a model** | no, and never a phone |
| **Depends on** | the other parts' records only |

## Use it alone

```bash
journey serve                   # http://127.0.0.1:8787
journey watch wikipedia         # the same list, live, in the terminal
journey report wikipedia        # report.html: the dashboard frozen, no server needed
```

![A journey's page: the walk with its screenshots, then what each module found](../../../docs/images/journey-page.png)

## What it shows

Three views, each with the short answer first:

- **Now**: what is running (the command's steps: done, now, to come; how far the step in
  hand is; how the command ended), read from the record the command keeps
  (`activity.json`). While a journey is walked: the phone's latest screen and the agent's
  last moves. Then the run being made, or the latest: journeys and how each ended,
  coverage, time and cost, a screenshot strip per journey, and a log one click away
- **Runs**: every run so far (`history` in the state): the whole list's runs and each walk
  made for modules. Any of them can be opened
- **Issues**: what the modules found, one row per kind of problem; from there the
  scorecard, and a page to pick modules, which writes the `journey build` command to copy.
  Below that, the walks that stopped short, one row per reason, with what stopped each
- a page per journey with what every module found, and for each result the walk it was
  judged on and when ("Judged on the second pass of Nov 29, 10:26 AM")

A result judged on an older walk than a build would judge now (one older than the
journey's light walk, or with a newer walk of its kind saved) is marked "out of date: build
again" on the journey page and in Issues. The server works this out (`out_of_date` and
`out_of_date_why` on each result, `judged_on` naming its kind of walk, and a count in
`results.out_of_date`); the page only shows it. Only the builder knows which walk a build
would judge, and the dashboard knows no builder: `journey serve` hands it
`builder.mark_judged_on`, as it hands it the list of modules.

It starts nothing and changes nothing: it binds to 127.0.0.1, answers only to a local
host name, handles only GET, and serves only the page, the state and screenshots from
inside the workspace.

## Inside

`state.py` the picture · `progress.py` what is running now · `server.py` the local server ·
`terminal.py` the terminal view ·
`feed.py` what changed, in words · `page.py` joins the page's files into one · `web/` the page: `model.js`, `render.js`, `pages.js`
are pure functions tested without a browser; only `app.js` touches the document
