# Contributing

## 🚀 Start

```bash
make setup        # a virtual environment with journey and its dev tools
make check        # lint (ruff), types (mypy --strict), tests (pytest)
```

CI runs the same checks on Python 3.12, 3.13 and 3.14, and also builds and checks the
package. A change is ready when `make check` passes.

## 🧭 How the code is organised

Read [Architecture](docs/ARCHITECTURE.md) first. In short:

- The stages use two interfaces (`LLM`, `Device`). Only `pipeline.py` builds real ones.
- The journey list is the only shared state. Every change goes through `Book`.
- A module knows the contract and nothing else. The builder and dashboard know no module.
- `tests/test_architecture.py` reads every import. If a change trips it, move the code
  rather than loosen the rule. See [Parts and how to split them](docs/architecture-parts.md).

## 🧪 Tests

Tests use the fakes in `journey_core/testing.py`, not mocks. No test needs the network,
an emulator or a model.

- Name a test for what it protects: `test_a_completed_journey_cannot_be_removed`.
- A bug fix comes with the test that would have caught it.
- Anything that waits takes its clock as a parameter.
- The dashboard page has tests in `tests/web/` (`make test-web`, Node 22+). Only `app.js`
  touches the document.

## 🧩 Where each change goes

| Change | Where | Also |
|---|---|---|
| a new module | mobile-a11y-lens | `ALLOWED`; [Writing a module](docs/WRITING_A_MODULE.md) |
| how a module judges | the module | bump its `version` |
| what the agents are told | `journey_finder/prompts.py`, `journey_walker/explore/prompts.py` | bump `VERSION` |
| a safety rule | `journey_walker/safety/rules.py`, `journey_walker/safety/guard.py` | loosening needs a test and a line in [Safety](docs/SAFETY.md) |
| a telemetry field | `telemetry/schema.py` and `telemetry/redact.py` | a line in [Telemetry](docs/TELEMETRY.md) |
| a setting | `config.py`, as a `JOURNEY_*` variable | |
| a new app | `src/journey/catalog.toml` | a `scope_rule` if sign-in screens are missed |

Safety rules never move from code into a prompt. A telemetry field never names an app, a
journey, a person, or what a screen showed.

## 🎓 Acting on a lesson

`journey lessons` lists suggestions. Accept one, make the change with a test, then run
`journey lessons done ID`. Make it work for every app and both platforms.

## 📱 A new kind of app

Check that other apps still count exactly as before, and compare about 50 screenshots by
hand with what coverage says.

## 📝 Documentation

Short pages, one subject each, under `docs/`. Every part has a `README.md` next to its
code. `tests/test_docs.py` fails when a link, command or file named does not exist.

## 📜 Licence

journey was created by Mayuresh Raut and is licensed under the Apache License 2.0. By
opening a pull request you agree that your contribution is licensed the same way. Keep the
[NOTICE](NOTICE) file intact. Notable contributions are named in the
[changelog](CHANGELOG.md). Releases: [RELEASING.md](RELEASING.md).
