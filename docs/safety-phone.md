# The phone

Back to [Safety](SAFETY.md). How a walk treats the emulator it drives.

## 📱 Emulators only

- A physical phone is refused, also one named with `--serial`.
- journey installs an app only from a build you gave it ([which build](APPS.md#which-build-is-walked)).
  It never removes one to change its version. The optional fast reader pushes one helper
  file for the run and removes it after.
- At least one second between inputs.
- One journey process per emulator, by a lock file under `~/.journey/devices`.
- One walk per app at a time.
- `journey stop APP` ends the running walk and the ones the same command would make next.

## 💾 Snapshots and resets

Every walk starts from the snapshot that is set: `--snapshot NAME`, the app's own in
`apps.toml`, or `JOURNEY_SNAPSHOT`. `journey snapshot save NAME` saves one. journey never
saves or deletes a snapshot on its own.

Before each journey the app is put back (`--reset`, `JOURNEY_RESET`):

| Reset | What it does |
|---|---|
| `clear` (default) | `pm clear` on the app under test only, as on a fresh install. The agent gets past the first-launch screens signed out, under the guard |
| `snapshot` | loads the snapshot again. Some emulators crash after a few loads |

- If the app cannot be put back, nothing more is walked on that phone.
- With `clear`, settings the snapshot had are lost unless first-launch screens set them again.
- Without a snapshot, `journey run`, `explore` and `build` warn first, and `run.json` says
  so (`no_snapshot`).

## 🌓 Settings are put back

- A walk sets light mode. For a picture it may switch dark mode, text size or the app's
  language for a moment. Never the phone's language. Nothing is pressed meanwhile.
- Each setting is read first and put back after, also on Ctrl-C or `kill`.
- If a setting cannot be put back after three tries, the walk ends and says what to set.
- A hard end (`kill -9`, a crash, power loss) puts nothing back. Set it by hand.

A walk that replays earlier moves hands each one to the guard, like a move the model chose.
