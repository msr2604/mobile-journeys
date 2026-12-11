# lessons

What a run says about journey itself: counted facts turned into suggested changes, for a
person to decide.

| Item | What |
|---|---|
| **Takes in** | a run's own records: the step log, the journey list, the change log |
| **Gives back** | lessons in `lessons.json`: a problem, a proposed change, how to tell it worked, and the facts behind it |
| **Uses a model** | to read the facts; code counts them and sets the confidence |
| **Depends on** | `book`, `errors`, the model interface (`llm`) |

## Use it alone

```bash
journey reflect wikipedia                  # after a run: files the lessons it suggests
journey lessons                            # list them
journey lessons accept ID --note "why"     # also: reject, done
```

## How a lesson is made

signals counted from the run → a model suggests → code checks (cites a real signal, names
no app, says why it is general) → `lessons.json` → a person decides. Anything else is left
out, and said so.

- A lesson must help on any app, on Android and iOS. "Seen in 1 app only so far" is shown.
- Pages never opened (`sources_not_opened`) are counted apart from `quotes_not_found`.
- Nothing is applied automatically. No code reads `lessons.json` to change behaviour.

## Inside

| File | Job |
|---|---|
| `signals.py` | counting |
| `reflect.py` | the suggestion and the checks |
| `lesson.py` | the record and the decisions |
