# Getting started

From nothing to a first walk of an app, on macOS or Linux. Windows cannot run journey.

```mermaid
flowchart LR
    A["1 · Tools<br/>Python, Android Studio,<br/>a Claude login"] --> B["2 · Install<br/>journey"] --> C["3 · Emulator<br/>app installed,<br/>snapshot saved"] --> D["4 · Run<br/>journey run"]
```

Set-up can take an hour. Walking 64 Wikipedia journeys took 3 h and $53.60 at API prices.

## 🧰 1. What you need

- **Python 3.12 or newer**, and **git**.
- **Android Studio**, for `adb` and the emulator. Put `adb` on your `PATH`.
  On a Mac: `export PATH="$HOME/Library/Android/sdk/platform-tools:$PATH"`.
- **One way to reach Claude:**

| | Claude plan (default) | Anthropic API (opt-in) |
|---|---|---|
| Set up | install [Claude Code](https://claude.com/claude-code) 2.1.295 or later, run `claude auth login` | install the `api` extra, set `ANTHROPIC_API_KEY` |
| Turn on | nothing to do | `export JOURNEY_BACKEND=api` |
| Billing | uses your plan's limits | per call, to the key's account |

On the plan, journey runs `claude -p` with your own login, and removes any API key first.
Check that this fits Anthropic's [consumer terms](https://www.anthropic.com/legal/consumer-terms)
and [Claude Code's legal page](https://code.claude.com/docs/en/legal-and-compliance).

## 📦 2. Install journey

```bash
mkdir my-journeys && cd my-journeys        # results go in a `workspace` folder here
python3 -m venv .venv && source .venv/bin/activate
pip install "mobile-journeys[fast]"        # fast: reads the phone's screen faster
pip install "mobile-journeys[api]"         # only if you use the Anthropic API
journey apps                               # it works: the apps journey knows
```

To change journey itself, work from a clone: [Contributing](../CONTRIBUTING.md).

## 📱 3. Get the emulator ready

journey never signs in. It installs only a build you gave it (`journey add FILE`,
`journey check FILE`). You set the phone up once:

1. In Android Studio, make a Pixel emulator with a **Google Play** image, Android 13 or
   later, in English. `adb devices` should list it.
2. Install the app from the Play Store. For your own app, add it to `apps.toml` first
   ([Apps](APPS.md)).
3. Open the app once. Get past its first screens, signed out. Grant any permission it
   needs by hand: the guard only ever presses "deny".
4. Close the app, go to the home screen, and save a snapshot:

```bash
journey snapshot save clean_wikipedia
export JOURNEY_SNAPSHOT=clean_wikipedia    # or snapshot = "..." under the app in apps.toml
```

Every walk starts from it. Remove the Google account before saving, if you can.

## ▶️ 4. Check and run

```bash
journey doctor                   # checks Claude, the emulator and git
journey run wikipedia            # research, source, walk, report
journey build wikipedia          # the accessibility modules on the walks
```

Or all of it in one command, up to the WCAG 2.1 AA report. It shows the likely time and
cost, and asks before it starts:

```bash
journey check wikipedia --platform android
```

In a second terminal, in the same folder:

```bash
journey serve                    # the dashboard at http://127.0.0.1:8787
```

Everything goes to a `workspace` folder ([Files](files.md)). `journey stop wikipedia` stops
cleanly; run it again later and it carries on.

Something wrong? See [Troubleshooting](troubleshooting.md).
Next: [the dashboard](dashboard.md), [commands](COMMANDS.md), [modules](MODULES.md).
