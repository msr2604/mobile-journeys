# words

Are the app's own words plain enough to follow?

| Item | What |
|---|---|
| **Takes in** | the texts on one screen, or on the screens of a walked journey |
| **Gives back** | jargon, buttons that do not say what happens, unclear errors, one thing under two names |
| **Module** | `words` (default) |
| **Uses a model** | yes: it judges the wording; code sets the verdict |
| **Depends on** | `screen.py`, `module.py`, the model interface |

## Use it alone

```bash
journey use words --png shot.png --tree shot.json
journey build wikipedia --with words
```

```python
from journey.llm import ClaudeCodeLLM
from journey.words import review, texts_of

found = review(ClaudeCodeLLM("claude-opus-5-5", "medium"),
               [("Settings", texts_of(screen.elements))])
for seen in found.seen:
    print(seen.kind, seen.words, "->", seen.plainer)
```

Only the app's own words are judged (buttons, labels, messages). Content written by others
that the app merely shows, such as an article or a product name, is left alone.

## Inside

`review.py` the review · `module.py` the module
