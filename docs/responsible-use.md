# Responsible use

journey uses real apps that talk to real servers. Use it with care.

## ✅ Do

| Rule | Why |
|---|---|
| Walk only apps you may test | a walk is real traffic to the app's servers |
| Stay signed out | journey never signs in; the guard is built for signed-out walks |
| Use an emulator | journey refuses a physical phone; an emulator goes back to a snapshot |
| Keep accounts and personal data off the phone | screenshots go to the model |
| Respect the store's and the app's terms | journey does not check them for you |
| Check your model terms | the Claude plan has its own terms ([Getting started](GETTING_STARTED.md)) |

## 🚫 Don't

- Run it again and again against a service that is not yours.
- Point it at an account or a phone that matters.
- Publish findings about someone else's app without checking them by hand.

## 🛡️ The guard is a filter

A guard in code refuses taps that would pay, sign in, post, delete an account or contact
anyone. It is a filter, not a promise. See [Safety](SAFETY.md).

## 📝 Sharing findings

Findings are machine evidence from one walk of one build, not an audit. Talk to the app's
makers before you publish anything about their app. journey is not affiliated with the
makers of the apps it walks.
