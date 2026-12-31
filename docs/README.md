# Documentation

Short pages, one topic each. Start with the [README](../README.md).

## 🚀 Start

| Page | About |
|---|---|
| [Example: six apps](EXAMPLE.md) | what a run gives, without running it |
| [Getting started](GETTING_STARTED.md) | from nothing to a first walk |
| [Troubleshooting](troubleshooting.md) | messages and exit codes |
| [Apps](APPS.md) | built-in apps, and adding yours |
| [Glossary](GLOSSARY.md) | the words journey uses |

## 🧭 How it works

| Page | About |
|---|---|
| [How it works](HOW_IT_WORKS.md) | the stages, one move, how a journey ends |
| [Self-checks](self-checks.md) | how journey checks its results; lessons |
| [Coverage](COVERAGE.md) | what the numbers mean |
| [What is counted as a screen](coverage-sources.md) | screens and paths per toolkit |
| [Coverage limits](coverage-limits.md) | what the numbers cannot tell you |

## 🔧 Use it

| Page | About |
|---|---|
| [Commands](COMMANDS.md) | every command |
| [Settings](settings.md) | the `JOURNEY_*` variables |
| [Files](files.md) | what journey writes |
| [Dashboard](dashboard.md) | the live page and the report |
| [Modules](MODULES.md) | the accessibility questions |
| [Walks and the second pass](modules-walks.md) | the walks a module judges |
| [Verdicts and the scorecard](modules-verdicts.md) | answers laid against WCAG 2.2 |
| [Writing a module](WRITING_A_MODULE.md) | add a question of your own |
| [The module contract](module-contract.md) | what a module takes and gives |
| [A module, start to finish](module-example.md) | a worked example |

## 🛡️ Safety and privacy

| Page | About |
|---|---|
| [Responsible use](responsible-use.md) | apps you may test, signed out, on an emulator |
| [What leaves your machine](what-leaves-your-machine.md) | what is sent where |
| [Telemetry](TELEMETRY.md) | what journey records of its own use |
| [Sending telemetry](telemetry-sending.md) | to your own OpenTelemetry tool |
| [Safety](SAFETY.md) | what keeps the agent in bounds |
| [What the guard refuses](safety-guard.md) | the guard's rules |
| [Limits of the guard](safety-limits.md) | what it does not catch |
| [The phone](safety-phone.md) | emulator, snapshots, resets |
| [Safety: data](safety-data.md) | the model call in detail |
| [Safety: responsible use](safety-responsible-use.md) | the safety section's rules |

## 🏗️ The code

| Page | About |
|---|---|
| [Architecture](ARCHITECTURE.md) | the design in short |
| [The stages](architecture-stages.md) | research, source, explore in code |
| [Parts](architecture-parts.md) | the parts and how to split them |
| [Ports and the book](architecture-ports.md) | phone, model, journey list |
| [Modules and the builder](architecture-modules.md) | how modules plug in |
| [Lessons and decisions](architecture-decisions.md) | why it is built this way |
| [Contributing](../CONTRIBUTING.md) · [Releasing](../RELEASING.md) · [Security](../SECURITY.md) | for people who change the code |
| [bench](../bench/README.md) | the offline benchmark |

Each part has its own README:
[builder](../src/journey/builder/README.md) ·
[coverage](../src/journey/coverage/README.md) ·
[lessons](../src/journey/lessons/README.md) ·
[live](../src/journey/live/README.md) ·
[scorecard](../src/journey/scorecard/README.md) ·
[telemetry](../src/journey/telemetry/README.md) ·
[wcag21](../src/journey/wcag21/README.md).

Other packages ([which one do I need?](ARCHITECTURE.md#-the-packages)):
[journey-finder](https://github.com/msr2604/mobile-journey-finder) ·
[screen-graph](https://github.com/msr2604/mobile-screen-graph) ·
[journey-walker](https://github.com/msr2604/mobile-journey-walker) ·
[a11y-lens](https://github.com/msr2604/mobile-a11y-lens) ·
[app-depot](https://github.com/msr2604/mobile-app-depot) ·
[mobile-journey-core](https://github.com/msr2604/mobile-journey-core).
