# book

The journey list ("book"): the one piece of state every stage shares.

| Item | What |
|---|---|
| **Holds** | every journey of one app: its goal, where it starts, steps, the conditions it depends on, sources, status, screenshots |
| **Takes in** | small operations (add, update, remove) and status changes, from research and the walk |
| **Gives back** | the list now (`book.json`) and every change as an event, in order (`events.jsonl`) |
| **Depends on** | `workspace.py`, `errors.py` |

## Use it alone

```python
from journey.book import read_book, read_events

book = read_book(space)                  # space: where one app's files live
for journey in book["journeys"]:
    print(journey["status"], journey["name"])
for event in read_events(space, 20):     # the last 20 changes
    print(event["at"], event["actor"], event["summary"])
```

## Why one list

```mermaid
flowchart LR
    R["research"] -- "add, update, remove" --> B[("book.json<br/>events.jsonl")]
    B -- "journeys to walk" --> E["explore"]
    E -- "status, screenshots,<br/>journeys found in the app" --> B
    B --> V["dashboard · terminal · report"]
```

The stages never call each other; they only meet here. That is what lets research finish
one day and the walk start the next, and what lets every view show the same thing.
Every change goes through `Book`, which keeps the rules: a completed journey cannot be
removed, and what the app showed outranks what a web page said. A journey's conditions
(region, account type, feature flag, hardware, paid tier, platform) are plain data,
checked when a model sends them; a book saved before they existed opens with none.

## Inside

`model.py` the data · `book.py` the rules · `ops.py` the operations a model may ask for ·
`store.py` saving, the lock, the event log
