# lessons

What a run says about journey itself: counted facts turned into suggested changes, for a
person to decide.

| Item | What |
|---|---|
| **Takes in** | a run's own records: the step log, the journey list, the change log |
| **Gives back** | lessons: a problem, a proposed change to journey, how to tell it worked, and the facts behind it |
| **Uses a model** | to interpret the facts; code counts them and sets the confidence |
| **Depends on** | `book`, the model interface |

## Use it alone

```bash
journey reflect wikipedia       # after a run: files the lessons it suggests
journey lessons                 # list them
journey lessons accept ID --note "why"      # also: reject, done
```

## How a lesson is made

```mermaid
flowchart LR
    S["Signals<br/>counted from the run"] --> M["Model<br/>what should journey<br/>do differently?"]
    M --> C{"Code checks"}
    C -- "cites a real signal,<br/>names no app,<br/>says why it is general" --> F[("lessons.json")]
    C -- otherwise --> X["left out,<br/>and said so"]
    F --> P["A person decides"]
```

- **A lesson must be general.** It has to help on any app, on Android and iOS. One that
  names the tested app, or gives no reason it holds beyond it, is left out.
- **How widely it was seen is shown:** "seen in 1 app only so far" until a second app
  raises the same thing.
- **A source never opened is not a quote not found.** A cited page on a source-code host
  is never opened, so `sources_not_opened` counts it ("4 of 6 cited sources are on
  source-code hosts and were not opened", with the top hosts), and `quotes_not_found`
  counts only the pages that were opened.
- **Nothing is applied automatically.** No code reads `lessons.json` to change behaviour.
  An accepted lesson is carried out by a developer, with a test.

## Inside

`signals.py` counting · `reflect.py` the suggestion and the checks · `lesson.py` the
record and the decisions
