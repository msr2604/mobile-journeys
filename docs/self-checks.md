# What journey checks of itself

Four checks. Each is narrower than its name.

| Check | What it does | What it cannot do |
|---|---|---|
| Sources | code opens each cited page and looks for the quoted words | say the page is right |
| "Done" | a second look at the last screenshots, without the agent's notes | catch what the same model cannot see |
| Completeness | "found N of about M journeys", from every search that found one | count journeys no search found |
| Your answer key | you mark which journeys are real and which "done" was shown | stand in for an independent list |

## 🔎 Sources

Every researched journey cites pages with exact quotes. A quote counts only when it has
three words or more and a reader can see it on the page. On Wikipedia 14 of 137 have
one; most of the others are from before quotes were saved. The walk, not the sources, shows a journey is real.

A web page can try to steer the model. So one research reply may drop at most two journeys.

## 📝 Your answer key

```bash
journey score wikipedia --fill   # one question at a time: y, n, Enter to skip, q to stop
journey score wikipedia          # how many are real, how often the second look agreed
```

`--fill` asks: do people really do this? For journeys called done, do the screenshots show
it? Each answer is saved at once. journey never fills one in.

It is one person's check, made after seeing journey's list. Recall counts only the missing
journeys that person typed in.

## 💡 Lessons for journey itself

After a walk, or with `journey reflect APP`, journey counts what went wrong: refused moves,
"done" not confirmed, journeys the app lacked. A model suggests changes to journey, each
citing its counts. A lesson must hold for any app.

Nothing is applied on its own:

```bash
journey lessons                                  # list the suggestions
journey lessons accept LESSON_ID --note "why"    # or reject, or done
```
