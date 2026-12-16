# Verdicts and the scorecard

Back to [Modules](MODULES.md).

## ⚖️ How a verdict is reached

| A module says | A finding is |
|---|---|
| **no problem found**, **check**, **fails** or **not checked** | **blocks**, **serious**, **minor**, or a **hint** (counts for nothing) |

**Code measures; the model perceives.** The model says what it sees, and each finding says
whether it was measured or seen. Code sets the verdict from both.

- A walk that was stopped, ran out of moves or never started is "not checked", never a failure.
- A way of seeing with no picture of a journey's screens is "not checked".
- Touch targets under 24 dp are a finding. From 24 to 44 dp, only a hint.

## 📋 The scorecard

`journey scorecard` lays every finding against the WCAG 2.2 rules the modules name:

| Rule reads | When |
|---|---|
| **fails** | a serious or blocking finding |
| **to look at** | only minor findings, for a person to judge |
| **no problem found** | a module that covers it judged every completed journey |
| **not checked** | otherwise; the row says how far it got ("motion: 41 of 42 journeys") |

## 💰 What it costs

One measurement, not a promise: Wikipedia for Android, Claude Opus 5.5, November 2026.

| What | Time | Cost |
|---|---|---|
| one step by ear | | about $0.01 |
| one screen's colour or large-text review | | about $0.04 |
| light walk of one six-move journey | about 2 min | about $0.45 |
| second pass of that journey | about 3 min | about $0.21 |
| light walk of 56 journeys | 3 h 03 min | $53.60 |

Every run's own cost is on the dashboard.

## 🔊 How close the screen reader is

What a screen reader says is worked out in code, not heard. On the 20 native Wikipedia
screens it was tuned on, it makes 249 of TalkBack's 250 stops, in order. That says nothing
about other apps. It does not cover Flutter, mostly-Compose screens, web content or headings.
[Details](https://github.com/msr2604/mobile-a11y-lens/blob/main/src/a11y_lens/screenreader/README.md#how-close-it-is-to-talkback).

## ⚠️ What this is not

Not a replacement for testing with people who use these tools. Not a statement that an app
conforms to WCAG. A machine can show a rule is broken, never that it is met.
