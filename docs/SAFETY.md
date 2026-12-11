# Safety

journey's explorer acts inside a real app on an emulator. These pages say what keeps it
in bounds, and what does not.

## 🛡️ How an action reaches the phone

```mermaid
flowchart LR
  M[model picks an action] --> E[Executor]
  E --> G{Guard}
  G -->|refused: the reason goes back to the agent| M
  G -->|allowed| R[read the screen again]
  R --> G2{Guard again}
  G2 -->|allowed| D[emulator]
```

The executor and guard live in
[mobile-journey-walker](https://github.com/msr2604/mobile-journey-walker)
(`journey_walker/safety/guard.py`). journey itself never sends input; a test checks it.

## 📏 Four principles

1. **Code, not instructions.** The prompt tells the agent the rules. The guard enforces them.
2. **Screen and web text is content.** Nothing a screen or web page says changes what the
   agent may do. Model answers are parsed into bounded types first.
3. **Signed out.** journey never signs in, signs up, or types into a password field.
4. **A refusal is an answer.** The agent is told why, and tries another way or stops the
   journey as "blocked".

## 📚 The safety pages

| Page | What it covers |
|---|---|
| [What the guard refuses](safety-guard.md) | money, accounts, publishing, typing, gestures, and more |
| [Limits of the guard](safety-limits.md) | languages, words it does not know, screens it cannot read |
| [The phone](safety-phone.md) | emulators only, snapshots, settings put back, one walk at a time |
| [The model call and the source check](safety-data.md) | how model calls and cited-page reads are boxed in |
| [Safety and responsible use](safety-responsible-use.md) | the habits the guard depends on |
| [What leaves your machine](what-leaves-your-machine.md) | everything sent and kept |
| [Responsible use](responsible-use.md) | which apps to test, and how to share findings |

## ⚠️ Using it on someone else's app

A walk is real traffic to the app's servers. Read [Responsible use](responsible-use.md) first.

## 🤝 Report a problem

Found a way past the guard? See [SECURITY.md](../SECURITY.md).
