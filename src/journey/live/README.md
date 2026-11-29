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

- the journeys and how each ended, with a screenshot strip per journey
- coverage, moves, time and model cost, and a log: what changed, the agent's moves live, or every event
- a page per journey with what every module found
- a page to pick modules, which writes the `journey build` command for you to copy
- what is running now: the command's steps (done, now, to come), how far the step in hand
  is, and how the command ended. Read from the record the command keeps (`activity.json`)
- while `journey build` walks, that walk live: its list, screenshots and moves. The run
  picker also offers the whole list and every earlier walk for modules

It starts nothing and changes nothing: it binds to 127.0.0.1, answers only to a local
host name, handles only GET, and serves only the page, the state and screenshots from
inside the workspace.

## Inside

`state.py` the picture · `progress.py` what is running now · `server.py` the local server ·
`terminal.py` the terminal view ·
`feed.py` what changed, in words · `page.py` joins the page's files into one · `web/` the page: `model.js`, `render.js`, `pages.js`
are pure functions tested without a browser; only `app.js` touches the document
