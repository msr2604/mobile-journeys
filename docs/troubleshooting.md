# Troubleshooting

Start with `journey doctor`. It checks Claude, the emulator and git, and says what to fix.

## 🔧 Common messages

| You see | What to do |
|---|---|
| Claude Code is not signed in | run `claude auth login`, then `journey doctor` again |
| "signed in with an API key, not a Claude plan" | sign Claude Code in to your plan, or set `JOURNEY_BACKEND=api` |
| no emulator found, or `adb` not found | start the emulator; put `platform-tools` on `PATH` |
| "... is not installed" | install the app on the emulator, or give journey its build with `journey add FILE`: it installs only a build you gave it |
| "walks are made in English" | set the phone or the app back to English |
| "unknown app" | check `journey apps`; add the app to `apps.toml` ([Apps](APPS.md)) |
| "could not reach ..." | check that `git clone URL` works in your terminal |
| "no source for APP" | add `android_repo` to `apps.toml`, or pass `--source FOLDER` |
| "paused: Claude plan limit" | wait for the reset, then `journey explore APP`: walked journeys are kept |
| a run stopped part way | `journey report APP` rebuilds the report from what was recorded |

## 🛑 Exit codes

| Code | Meaning |
|---|---|
| 0 | it ran its course, or `journey stop` stopped it |
| 1 | the model or the phone kept failing, or the app cannot be used signed out, or `journey check` found no task it could finish |
| 2 | it could not start: a wrong name, no emulator or app, a bad setting |
| 3 | it paused at the plan's limit: run it again later |
| 130 | interrupted with Ctrl-C |

## 🐢 Slow or crashing emulator

- An emulator that has run for hours can crash on a snapshot load. Cold-boot it before each app.
- Save the snapshot with the app closed. A live map or video often cannot be loaded again.
- One read of the screen usually takes about 1 s. Several seconds means the computer is busy.
