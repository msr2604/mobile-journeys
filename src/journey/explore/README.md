# explore

Stage 3: an AI agent walks each journey in the real app and records what it saw.

| | |
|---|---|
| **Takes in** | the journey list, a phone, a model, the guard |
| **Gives back** | for every move a screenshot, the screen's elements and what was done; for every journey how it ended |
| **Uses a model** | yes: one call per move, and one second look per journey called done |
| **Depends on** | `book`, `device`, the model interface, `safety`, `screen.py`, `stopping.py` |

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

- **The second look.** When the agent says a journey is done, a separate check sees only
  the last screenshots and decides whether the result is really shown.
- **Replay.** A walk made to see a journey another way (dark mode, largest text, another
  language) follows the light walk's moves and asks the model only where the screen
  differs. Every replayed move still passes the guard.
- **Hooks, given from outside.** A walk can be handed another way of perceiving (by ear)
  and probes that look at each new screen. The explorer does not know what they are for.

## Inside

`agent.py` the loop over journeys · `mover.py` one move · `executor.py` the only code
that touches the phone · `replay.py` following an earlier walk · `verifier.py`,
`second_look.py` the second look · `settle.py` waiting for the screen · `recorder.py` what
is saved · `prompts.py` what the agent is told · `turn.py` what it may answer · `view.py` the hooks
