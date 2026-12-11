# Lessons and decisions

Back to [Architecture](ARCHITECTURE.md).

## 🎓 Lessons

`lessons/` turns a run's records into suggested changes to journey. A person decides.

```mermaid
flowchart LR
  S["signals.collect: counts facts"] --> R["reflect: a model suggests"]
  R --> C{"code checks"}
  C -->|real signal, no app named, says why it is general| F[("lessons.json")]
  C -->|otherwise| X["left out, and reported"]
  F --> P["a person accepts or rejects"]
```

- Facts are counts: guard refusals, missed moves, unconfirmed "done" claims, quotes not found.
- Code sets the confidence, not the model.
- `LessonBook` adds a later sighting to the same lesson, and counts the apps that raised it.
- No code turns a lesson into a prompt or a guard rule. A model must not loosen its own guard.

## 📐 Decisions worth knowing

| Decision | What it means |
|---|---|
| Model output is data | held to a JSON schema, then parsed into bounded types (`JourneyOp.parse`, `Turn.parse`) |
| Safety is code | the prompt asks; the guard refuses. A refusal is an answer the agent reads |
| Measurement stays apart | the explorer's model never sees the source map |
| Time is passed in | stop rules and pacing take a clock, so tests never wait |
| Few dependencies | the five sister packages and the standard library. Extras: `fast`, `api`. Tools: `claude`, `adb`, `git` |
| Every step is timed | the step log records how long looking, deciding and acting took |
| Prompts have versions | each prompt file has a `VERSION`; each run records it |
