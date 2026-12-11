# Security

journey drives a real app on an emulator and sends screens and web pages to a model. So
the safety guard and the boxing-in of model calls matter. How they work:
[Safety](docs/SAFETY.md) and [What leaves your machine](docs/what-leaves-your-machine.md).

## 🔒 Report a problem

Report it privately through GitHub: the repository's **Security** tab, then **Report a
vulnerability**. Please do not open a public issue for it.

Include what you ran, what happened, and what should have happened.

| Examples of what counts |
|---|
| the guard letting through an action it should refuse (paying, signing in, publishing, contacting someone, a system permission) |
| text on a screen or a web page changing what the agent does |
| a model call reaching a tool, file or setting it should not |
| an API key or other secret ending up in a log, a report or the workspace |

You will get an answer within a week. Fixes are released when ready. The reporter is
credited, unless they prefer not to be.

## 📦 Supported versions

Only the latest release.
