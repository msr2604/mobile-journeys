# safety

The guard: may this action touch the phone? It is code, not a prompt, so it holds
whatever the model was told and whatever a screen says.

| Item | What |
|---|---|
| **Takes in** | the screen as it is, the action about to happen (a tap at a point, a swipe, text into a field, emptying a field), and the phone's platform profile (which packages are the system's own, how ids and dialogs are named; Android unless told) |
| **Gives back** | allowed, or refused with the reason |
| **Uses a model** | no |
| **Depends on** | `screen.py` and `platform/` only |

## Use it alone

```python
from journey.safety import Guard

guard = Guard("org.wikipedia")                      # the app under test, on Android
# Guard("org.wikipedia", platform=IOS)              # from journey.platform
verdict = guard.check_tap(screen, x, y)             # screen: an Observation
if not verdict.ok:
    print(verdict.reason)       # "'donate' is never pressed ('Donate')"
```

## Where it sits

```mermaid
flowchart LR
    M["Model<br/>picks an action"] --> X["Executor"]
    X --> G{"Guard"}
    G -- allowed --> P["Phone"]
    G -- "refused, and why" --> M
```

Only the executor can touch the phone, and it asks the guard first; a test fails if any
other code calls the phone's input. A refusal is an ordinary answer: the agent reads why
and picks something else.

What it refuses: money, accounts, publishing, contacting people, store actions and system
grants; a "yes" to a risky question; clearing data in a run that cannot put it back.
Between journeys only the app under test's own data is ever cleared (`check_reset`).
The full list is in [Safety](../../../docs/SAFETY.md).

## Inside

`guard.py` the checks · `rules.py` the words it goes by · `identity.py` what a control
is, said without its words (for a walk that follows another)
