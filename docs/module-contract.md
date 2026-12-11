# The module contract in detail

Back to [Writing a module](WRITING_A_MODULE.md). All of it is in `a11y_lens/module.py`.

## 📥 `Walked`: one journey as walked

| Field | What it is |
|---|---|
| `id`, `name`, `goal`, `done_when` | the journey |
| `steps` | one `Step` per move |
| `ended`, `outcome`, `stopped_by` | how it ended (`completed`, `blocked`…), in words, and what stopped it |
| `walk`, `options` | the walk (`light`, `dark`, `language=fr`) and its options |
| `theme_seen`, `wrong_theme` | the theme measured, and the wrong one if it differs |
| `reference` | the light walk of the same journey, when asked for |
| `finished` | the walk reached an end that says something about the app |

## 👣 `Step`: one move

| Field | What it is |
|---|---|
| `name`, `screen`, `picture` | the screen's name, its elements, a function returning its PNG |
| `kind`, `target`, `action` | what was done, on which element, in words |
| `text`, `submit`, `direction` | what was typed, whether Enter followed, which way it scrolled |
| `done`, `replayed` | the move reached the phone; it followed the saved walk |
| `probed`, `missing` | what a probe found; the control this view of the screen lacks |

## 🖼️ `Shot` and `Tools`

- `Shot`: `png`, and optionally `screen`, `name`, `options` (`{"want": "my open tabs"}`).
- `Tools.model()` returns the model, or raises. `Tools.memo` is scratch space for one
  command. `Tools.platform` is the platform's profile.
- Helpers: `screens`, `unfinished`, `verdict_of`, `not_checked`.

## 📤 `Result`: what comes back

```python
Result(verdict, summary, findings=(), facts={}, cost_usd=0.0)
Finding(kind, severity, where, detail)
```

| Field | What it is |
|---|---|
| `verdict` | `no problem found`, `check`, `fails` or `not checked` |
| `summary` | one or two sentences a person can act on |
| `findings` | kind, severity (`blocks`, `serious`, `minor`, `hint`), where, what is wrong |
| `facts`, `cost_usd` | numbers worth keeping; what the model calls cost |

## 🚶 Walks

Walk names are explained in [Walks and the second pass](modules-walks.md). A name ending
in `=` takes a value: `walks=("language=",)` and the pick `localization:fr` give
`language=fr`. A new phone setting goes in `journey_walker/device/conditions.py` and
`pipeline.SETTINGS`.
