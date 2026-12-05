# Getting started

From nothing to a first walk of an app, on macOS or Linux (Windows cannot run journey).
Setup takes an hour or more if Android Studio and an emulator image are new to the machine.
A full run of a large app takes hours: the walk of the Wikipedia example (64 journeys,
1,281 moves) took 3 h 03 min, about three minutes a journey, and cost $53.60 at API
prices for the walk alone, before research, the second look and the modules.

## 1. What you need

- **Python 3.12 or newer**, and **git**
- **Android Studio**, for the SDK tools (`adb`) and the emulator. Put `adb` on your
  `PATH`: on a Mac it is in `~/Library/Android/sdk/platform-tools`
  (`export PATH="$HOME/Library/Android/sdk/platform-tools:$PATH"`)
- **One way to reach Claude** (pick one):

| Backend | Claude plan (default) | Anthropic API (opt-in) |
|---|---|---|
| For | anyone with a Claude Pro or Max plan | anyone with an API key, e.g. in CI or a lab |
| Set up | install [Claude Code](https://claude.com/claude-code) 2.1.295 or later, then run `claude auth login` | install with the `api` extra (below), set `ANTHROPIC_API_KEY` |
| Turn on | nothing to do | `export JOURNEY_BACKEND=api` |
| Billing | your plan's usage | per call, to the key's account |

Both send the same prompts and show the same "Model cost" on the dashboard. journey never
switches to the API by itself: on the default backend an API key in the environment is
removed before Claude Code starts, so nothing is billed by surprise. On the plan, "Model
cost" is what the calls would cost at API prices, not a charge; the walk uses up your
plan's limits instead, and a long run may pause at them. The default model,
`claude-opus-5-5`, is the dearest: `JOURNEY_MODEL` picks another.

On the Claude plan, journey runs the official `claude` program headless (`claude -p`) with
your own login, so its calls count against your plan's limits. Read Anthropic's
[consumer terms](https://www.anthropic.com/legal/consumer-terms) and
[Claude Code's legal and compliance page](https://code.claude.com/docs/en/legal-and-compliance)
to decide whether that fits how you use it; an API key is the option Anthropic makes for
products and automated use.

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

journey never installs apps and never signs in. You set the phone up once, in this order:

1. In Android Studio (Device Manager), create a Pixel emulator with a **Google Play**
   image, API 36 or 37 (Android 13 or later is needed), `arm64` on an Apple-silicon Mac,
   `x86_64` on an Intel Mac or Linux. Start it, and check that `adb devices` lists it.
   Leave the phone in English.
2. Install the app from the Play Store on the emulator (sign the emulator in to Google
   for that). For the example, install Wikipedia. For an app that is not built in, add
   it to `apps.toml` first ([Add your own app](APPS.md#add-your-own-app)).
3. Open the app once, get past its first-launch screens signed out, and grant by hand any
   permission it needs (the guard only ever presses "deny"). For an app that needs a
   place (a transit app), set the emulator's location first (the emulator's `...` menu >
   Location).
4. Close the app and go to the home screen. Then save a starting point and tell journey
   to start every walk from it:

```bash
journey snapshot save clean_wikipedia     # the emulator as it is now
export JOURNEY_SNAPSHOT=clean_wikipedia    # or: snapshot = "clean_wikipedia" under the app in apps.toml
```

   Every walk then starts from the same state, so runs can be compared, a long day of
   walks does not slow the emulator down, and journey may try local actions like "clear
   history" because the next walk gets the data back. Without a snapshot journey still
   works; `journey doctor` tells you that none is set.

   The app is closed for the snapshot because an app on screen with a live map or video
   is saved with graphics state the emulator often cannot load again. Saving under a name
   that exists replaces that snapshot.

   If the emulator is signed in to Google (to install apps from the store), each walk
   warns once: an app that signs itself in with that account is walked signed in, so
   remove the account before saving the snapshot if you can.

   A walk loads the snapshot once; between journeys journey clears the app's data and
   goes through its first-launch screens again, so a setting one journey changes never
   reaches the next. Loading a snapshot many times on an emulator that has run for hours
   can crash it: for a long day of walks, start the emulator fresh (a cold boot) before
   each app.

## 4. Check and run

Everything journey writes goes to `./workspace` in the folder you run it from, so run
every command from the same folder (the repository folder, say).

```bash
journey doctor                   # checks Claude, the emulator and git; says what to fix
journey run wikipedia            # research, source, explore, report
```

In a second terminal, in the same folder, with the venv active (and `JOURNEY_SNAPSHOT`
exported there too, if you use it; the `apps.toml` setting avoids that):

```bash
journey serve                    # the live dashboard at http://127.0.0.1:8787; keeps running
```

A first full run of a large app takes hours, most of it the walk (see the top of this
page). You can watch it on the dashboard, and stop it cleanly at any time with
`journey stop wikipedia`.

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
