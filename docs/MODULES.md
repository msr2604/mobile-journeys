# Modules

A **module** is one question about a walked journey. It gives back a verdict, a summary
and findings. Run one, several or all of them.

## 🧩 The modules

| Pick it as | What it finds out | For | Judges |
|---|---|---|---|
| `reader` (default) | can each step be followed by what a screen reader says? Unnamed controls, small targets | blind people | light walk |
| `by-ear` (opt-in) | the agent walks again with no picture, only by ear. A full walk | blind people | its own walk |
| `keys` (default) | can each control take focus? Gestures a key cannot make. Code only | keyboard users | light walk |
| `colours` (default) | measured contrast; the screen for other colour vision | low vision, colour blindness | light walk, `colours:dark` |
| `layout` | with text at 200%: anything cut off or overlapping? | low vision | `large-text` |
| `motion` | content that keeps moving, messages that vanish. Code only | slow readers, magnifier users | `motion` |
| `words` (default) | jargon, unclear buttons and errors | cognitive disabilities, second-language readers | light walk |
| `localization:CODE` (opt-in) | in another language: translated, fits, mirrored? | people using another language | `language=CODE` |

`journey modules` prints this list from the code.

- **Default** modules run when you name nothing.
- `all` adds `colours:dark`, `layout` and `motion`. One second pass serves all three.
- **Opt-in** modules run only when you name them.
- `colours` needs Pillow (`pip install "mobile-journeys[fast]"`). Without it, it says
  "not checked".

## 🚀 Run them

```bash
journey build wikipedia                                    # the default modules
journey build wikipedia --with reader,keys,words           # these three
journey build wikipedia --with colours,colours:dark        # one module on two walks
journey build wikipedia --with localization:fr --journey ID
journey build wikipedia --with all
journey build wikipedia --with research,source,walk,reader # the stages first, then a module
journey scorecard wikipedia                                # the WCAG 2.2 table
```

The builder walks only what is missing. `--rewalk` walks again; `--no-walk` never does.

## 🖼️ One screenshot

Modules that can judge one screen work with no app, no walk and no phone:

```bash
journey use colours --png shot.png
journey use reader --png shot.png --tree shot.json --want "my open tabs"
journey use keys --png shot.png --tree shot.json --json   # code only, no model
```

`--tree` is the screen's elements as a walk saves them (`shots/0001.json`).

## 📊 On the dashboard

![The pick-modules page: every module with a tick box, in three groups by what running it takes, and the command the page writes](images/modules-page.png)

Tick modules, and the page writes the `journey build` command to copy. It starts nothing.

## 📚 More

| Page | What it covers |
|---|---|
| [Walks and the second pass](modules-walks.md) | how a module gets its screens, and when a result is out of date |
| [Verdicts and the scorecard](modules-verdicts.md) | how a verdict is reached, what it costs, and what it is not |
| [Writing a module](WRITING_A_MODULE.md) | the contract, an example, and using a module from Python |
