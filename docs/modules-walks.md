# Walks and the second pass

Back to [Modules](MODULES.md).

## 🚶 One walk, then one second pass

**The walk.** The agent goes through each journey by sight, in light mode.

**The second pass.** When a module needs the same screens another way, the saved route is
followed again. Each new screen is also kept as:

| Kept as | What it is |
|---|---|
| `dark` | the screen in dark mode |
| `large-text` | the screen with text at 200% |
| `language=CODE` | the screen with the app in another language |
| `motion` | what moved or vanished while the screen was watched |

The phone is switched for a moment, the picture saved, and the phone put back. **Nothing
is pressed while it is switched.** One second pass serves every module. `by-ear` is the
exception: it is a walk of its own.

```mermaid
flowchart LR
  pick["you pick modules"] --> need{"walks saved?"}
  need -- no --> phone["emulator: the walk, then one second pass"]
  need -- yes --> material["screens, pictures, steps"]
  phone --> material
  material --> out["each module judges → results.json"]
```

## ⚠️ What switching can cost

An open menu may close when a setting changes. A picture of another screen is kept for a
person, never judged. Nothing is pressed to bring the screen back; the agent decides.
`captures` in `run.json` counts what was taken and lost.

## 🌓 The theme

Some apps keep their own theme. Code measures it from the screenshots. If the app shows
the wrong one, the agent switches the app's own theme first. If that fails, `colours` says
"not checked" for it.

## 🕰️ Out of date

Each result names its walk and run. It is **out of date** when its walk is older than the
journey's light walk, or a newer walk of its kind is saved. The dashboard then says "out
of date: build again", and `journey build` names the modules to build again.

Walks for modules use a scratch copy of the list under `walks/<walk>/`.
