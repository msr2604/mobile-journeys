# live

The views: a local dashboard, a terminal view, and the one-file report. All read-only.

| Item | What |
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

A report reads each journey's pictures from the folder of the run that last walked it,
often not its own. To pass a report on, pass on the whole `runs/` folder with it.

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
`pipeline.judged_on`, as it hands it the list of modules.

It starts nothing and changes nothing: it binds to 127.0.0.1, answers only to a local
host name, handles only GET, and serves only the page, the state and screenshots from
inside the workspace.

## When something goes wrong

A check of the server that fails (an error, no server, a saved file that cannot be read)
never empties the page: a line at the top says what failed, in the server's own words,
and the last picture that loaded stays, faded, with its age beside the dot.

`journey serve` can outlive the code it was started from. It notes a fingerprint of
journey's own files when it starts (`CodeWatch` in `server.py`: each file's path, size and
modification time, looked at again at most every 3 seconds) and each state answer says
whether the code on disk is newer (`code.newer`, and an `X-Journey-Code: newer` header on
any answer). The page then shows "journey was updated on disk since this dashboard
started: restart it", and the terminal says it once. The server does not restart itself:
the dashboard starts no program, itself included (a rule in `tests/test_architecture.py`),
and code caught half-way through an update might not start again, leaving no page at all.

Saved files written by a newer journey still load: the source map and journey list
loaders leave out fields they do not know.

## Inside

`state.py` the picture · `progress.py` what is running now · `server.py` the local server ·
`terminal.py` the terminal view ·
`feed.py` what changed, in words · `page.py` joins the page's files into one · `web/` the page: `model.js`, `render.js`, `pages.js`
are pure functions tested without a browser; only `app.js` touches the document
