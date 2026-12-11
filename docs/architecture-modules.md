# Modules and the builder

Back to [Architecture](ARCHITECTURE.md). For users: [Modules](MODULES.md). To write one:
[Writing a module](WRITING_A_MODULE.md).

```mermaid
flowchart TB
  contract["a11y_lens.module: Walked or Shot in, Result out"]
  contract --> m1[screenreader] & m2[colors] & m3["… each module"]
  m1 & m2 & m3 --> list["a11y_lens.modules: the one list"]
  list --> pipe[pipeline.build]
  pipe -->|walk_for_modules drives the phone| walk[(saved walks)]
  pipe --> builder[journey.builder]
  builder -->|reads| walk
  builder --> results[(results.json)] --> dash[dashboard]
```

## 🧱 Who knows what

| Piece | Knows | Does not know |
|---|---|---|
| a module | the contract, screen types, the model interface | other modules, the phone, the book, the explorer |
| the builder | picks, saved walks, `results.json` | any module by name |
| the dashboard | modules and results, all in one shape | any module by name; it starts nothing |
| the scorecard | the WCAG rules | the modules; each names its own rules |

## 🔁 One walk, one second pass

- The light walk only walks. Every move saves the screen's elements and the control used.
- A second pass follows the saved moves. It is given `Variant`s
  (`journey_walker/explore/view.py`): dark mode, larger text, another language.
- At each new screen it shows each variant for a moment, saves it, and puts the phone back.
  Nothing is pressed meanwhile.
- "The same screen" means the same frame (`PlatformProfile.frame_of`). A picture of another
  frame is never judged.

The second pass replays the saved walk (`journey_walker/explore/replay.py`). A move is
replayed only on the same frame, on a control found again by its id. Elsewhere the model
decides. A replayed move goes through the guard like any other.

Walks for modules run on a scratch copy of the book under `walks/<walk>/`. They start from
the snapshot and put back every phone setting they changed.
