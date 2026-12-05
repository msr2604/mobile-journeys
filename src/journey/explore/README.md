# explore

Stage 3: an AI agent walks each journey in the real app and records what it saw.

| Item | What |
|---|---|
| **Takes in** | the journey list, a phone, a model, the guard (and through it the phone's platform profile: what a screen's frame is, what the agent's "back" is) |
| **Gives back** | for every move a screenshot, the screen's elements and what was done; for every journey how it ended |
| **Uses a model** | yes: one call per move, and one second look per journey called done |
| **Depends on** | `book`, `device`, the model interface, `platform`, `safety`, `screen.py`, `stopping.py` |

## Use it alone

```bash
journey explore wikipedia       # walks every journey not walked yet (Android only)
journey stop wikipedia          # ends it cleanly after the current move
```

## One move

```mermaid
sequenceDiagram
    autonumber
    participant X as Explorer
    participant P as Phone
    participant R as Replayer
    participant M as Model
    participant G as Guard
    X->>P: read the screen once it has stopped changing
    X->>R: is there a recorded move for this kind of screen?
    alt yes (a walk made for a module)
        R-->>X: the same control, found without its words
    else no
        X->>M: the journey, recent moves, the screen
        M-->>X: one action
    end
    X->>G: may this action happen?
    G-->>X: yes, or no and why
    X->>P: tap, type, scroll, back
    X->>X: save the screenshot, the elements and the move
```

- **No press twice for nothing.** A control whose tap left the screen as it was is not
  tapped again on that screen: the agent is told so and picks something else. On a screen
  that is alive (a live map) "as it was" means the same structure, ticking apart.
- **Why a walk stopped.** A walk that stops short names one reason from a fixed set (the
  guard, another app took over, missing data, a precondition not met, the feature not
  found, no progress, the move budget, an app error) and says in a sentence what exactly.
  When the agent gives none, code names what it saw (a refusal just before, the app left,
  misses in a row); "other" always comes with a sentence.
- **The second look.** When the agent says a journey is done, a separate check sees only
  the last screenshots and decides whether the result is really shown. The walk waits for
  it: when it is not shown, the agent is told why and has 3 more moves to show it, once.
- **Research is a hint.** Names of buttons and screens from research are matched by
  meaning, not exact text. A journey with conditions (a region, an experimental setting,
  a paid tier...) gets one direct, safe change to meet one and `PRECONDITION_SCREENS`
  (12) moves to find the feature; then it stops as `precondition`, which is
  "not in this setup", not "not in the app". A journey that changes a setting ends on a
  screen that shows the setting's effect.
- **Settings and menus first.** Before the walks, the agent looks in Settings and the
  overflow menus, changing nothing, and adds the journeys it finds there that the list
  lacks. The app is put back right after, so nothing that look switched carries over.
- **Each journey afresh** (`fresh_phone`): the app's data cleared (or the snapshot loaded
  again), light mode set, the app opened, past its first-launch screens (the model's
  moves the first time, then a recipe whose sometimes-shown dialogs are optional), back
  to how its first screen looked when the walk began (a full map emptied by the clear:
  `start_state.py`, also a recipe once the model did it; else `start_state` in
  `run.json` names the journeys that started otherwise), and to the walk's theme. Only
  then is a step's `fresh_start` true; `run.json` has `restores`.
- **Capture.** A walk can be asked to keep each new screen other ways too (dark mode,
  largest text, another language): the phone is switched for a moment, nothing is
  pressed, and it is put back. The builder asks this of a second pass, never of the
  light walk, so a screen that does not survive a switch cannot disturb the walk. A
  screen gone after one switch is not switched for again, and what a named control
  opened that closed (a menu, a panel) is not photographed again in that walk.
- **Replay.** The second pass follows the saved walk's moves and asks the model only
  where the screen differs. Every replayed move still passes the guard. After the model
  stepped in, the replay finds its place in the recipe again from the screen in front,
  so one move the model had to make does not hand it all the moves after.
- **Hooks, from outside:** a way of perceiving (by ear), probes on each new screen.

## Inside

`agent.py` the loop over journeys · `mover.py` one move · `capture.py` pictures of a
screen under other settings · `closing.py` how a walk ends · `executor.py` the only code
that touches the phone · `replay.py` following an earlier walk · `verifier.py`,
`second_look.py` the second look · `settle.py` waiting for the screen · `alike.py` when a
live screen is the same screen · `no_effect.py` presses that changed nothing ·
`recorder.py` what is saved · `prompts.py` what the agent is told · `turn.py` what it may
answer · `view.py` the hooks · `onboarding.py` what a reset needs redone, as recipes
