# Files journey writes

Everything goes into one `workspace` folder. journey uses the nearest `workspace` folder
in the current folder or one above it, as git finds its repository. With none, it makes
one in the current folder. `JOURNEY_HOME` names another.

It grows to gigabytes after a few runs: screenshots and source checkouts.

## 📁 The layout

```
workspace/
  apps.toml              your own apps (optional)
  lessons.json           suggested changes to journey itself
  sources/               source checkouts, one folder per repository
  telemetry/             events.jsonl, install, salt (see TELEMETRY.md)
  apps/wikipedia/android/
    book.json            the journey list (what the dashboard shows)
    events.jsonl         every change to the list, in order
    research/            the raw research answers
    source.json          screens and paths counted from the code
    answer_key.json      your answer key (journey score)
    results.json         what the modules said, and the scorecard
    activity.json        what the running command is doing now
    walks/<walk>/        walks made for modules: second pass, by ear
    runs/<run>/
      report.html        the dashboard frozen at the end: open it, no server needed
      shots/  thumbs/    every screenshot, full size and small
      steps.jsonl        every move: what the agent saw, thought and did, cost
      coverage.json      what this run reached
      run.json           the run's settings and how it ended
```

## 📸 Inside a run

- `shots/0001.png` is the screen. `shots/0001.json` is the same screen as a screen reader
  gets it. `shots/0001.dark.png` is the same screen in dark mode, and so on.
- `report.html` shows pictures from other runs too. To pass it on, pass on the whole
  `runs/` folder.

## 🔒 What is private

All of it stays on your computer. The `telemetry` folder always has a `.gitignore`. When
journey makes the workspace itself, it puts one there too. What leaves the machine:
[What leaves your machine](what-leaves-your-machine.md).
