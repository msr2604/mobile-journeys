# Getting started

From nothing to a first walk of an app. It takes about fifteen minutes of setup. How long
a first full run then takes depends on how many journeys the app has: allow from half an
hour to a couple of hours, most of it the walk (about two minutes a journey).

## 1. What you need

- **Python 3.12 or newer**, and **git**
- **Android Studio**, for the SDK tools (`adb`) and the emulator
- **One way to reach Claude** (pick one):

| | Claude plan (default) | Anthropic API (opt-in) |
|---|---|---|
| For | anyone with a Claude Pro or Max plan | anyone with an API key, e.g. in CI or a lab |
| Set up | install [Claude Code](https://claude.com/claude-code), then run `claude auth login` | install with the `api` extra (below), set `ANTHROPIC_API_KEY` |
| Turn on | nothing to do | `export JOURNEY_BACKEND=api` |
| Billing | your plan's usage | per call, to the key's account |

Both send the same prompts and show the same "Model cost" on the dashboard. journey never
switches to the API by itself: on the default backend an API key in the environment is
removed before Claude Code starts, so nothing is billed by surprise.

## 2. Install journey

```bash
git clone https://github.com/msr2604/mobile-journeys && cd mobile-journeys
make setup                       # a .venv with journey and its dev tools
source .venv/bin/activate
pip install -e ".[fast]"         # recommended: reads the screen faster, sends smaller screenshots
pip install -e ".[api]"          # only if you use the Anthropic API
```

(Without cloning: `pipx install "git+https://github.com/msr2604/mobile-journeys"`.)

## 3. Get the emulator and the app ready

journey never installs apps and never signs in. You set the phone up once:

1. In Android Studio, create an emulator (any recent Pixel image) and start it.
2. Install the app on it, for example from the app's official release page or store, then
   check that `adb devices` lists the emulator. For an app that is not built in, add it to
   `apps.toml` first ([Add your own app](APPS.md#add-your-own-app)).
3. Save a starting point. With the app installed, signed out and past its first-launch
   screens, save the emulator as it is, and tell journey to start every walk from it:

```bash
journey snapshot save clean_wikipedia     # the emulator as it is now
export JOURNEY_SNAPSHOT=clean_wikipedia    # or: snapshot = "clean_wikipedia" under the app in apps.toml
```

   Every walk then starts from the same state, so runs can be compared, a long day of
   walks does not slow the emulator down, and journey may try local actions like "clear
   history" because the next walk gets the data back. Without a snapshot journey still
   works; `journey doctor` tells you that none is set.

   Save the snapshot with the app closed and the home screen showing: an app on screen
   with a live map or video is saved with graphics state the emulator often cannot load
   again. For an app that needs a place (a transit app), set the emulator's location first.
   A walk loads the snapshot once; between journeys journey clears the app's data and
   goes through its first-launch screens again, so a setting one journey changes never
   reaches the next. Loading a snapshot many times on an emulator that has run for hours
   can crash it: for a long day of walks, start the emulator fresh (a cold boot) before
   each app.

## 4. Check and run

```bash
journey doctor                   # checks Claude, the emulator and git; says what to fix
journey serve                    # the live dashboard at http://127.0.0.1:8787 (leave it open)
journey run wikipedia            # research, source, explore, report
```

A first run takes from half an hour to a couple of hours, most of it the walk. You can
watch it on the dashboard, and stop it cleanly at any time with `journey stop wikipedia`.

## Troubleshooting

| You see | What to do |
|---|---|
| `journey doctor` says Claude Code is not signed in | run `claude auth login` yourself, then `journey doctor` again |
| "signed in with an API key, not a Claude plan" | sign Claude Code in to your plan, or use `JOURNEY_BACKEND=api` on purpose |
| no emulator found, or `adb` not found | start the emulator; add Android's `platform-tools` folder to `PATH` |
| "... is not installed" | install the app on the emulator first (journey never installs apps) |
| "... is set to ..., and walks are made in English" | set the phone (Settings > System > Languages) or the app (Settings > Apps > the app > Language) back to English, or to follow the phone |
| "unknown app" | check `journey apps`; add the app to `apps.toml` |
| "could not reach ..." when counting source | check that `git clone URL` works in your terminal (your SSH key or credential helper); journey uses the same sign-in |
| "no source for APP" | add `android_repo` / `ios_repo` to `apps.toml`, pass `--source FOLDER`, or skip coverage |
| the run ends with "paused: Claude plan limit" | wait for the plan to reset, then run `journey explore APP` again: walked journeys are kept |
| a run was stopped part way | `journey report APP` rebuilds coverage and the report from what was recorded |

Next: [what the commands do](COMMANDS.md), [running modules](MODULES.md),
[adding your own app](APPS.md).
