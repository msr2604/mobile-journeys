# What the guard refuses

Back to [Safety](SAFETY.md). The words are in `journey_walker/safety/rules.py`, the logic in
`journey_walker/safety/guard.py` (in mobile-journey-walker).

## 🚫 Refused

| Rule | What is refused |
|---|---|
| Money | pay, buy, order, donate, upgrade, plans, trials, payment methods |
| Accounts | sign in, up or out, register, link an account, change a password |
| Publishing and people | post, send, reply, comment, upload, invite, message, call; "submit" on a form |
| The store | rate, review, install, update, "Open in Play Store" |
| System grants | notifications, location, voice input, granting access, recording |
| Agreements | "accept all", "I agree", consent. A short "no" ("Do not consent") is allowed |
| Risky questions | a yes-button (OK, Yes, Continue…) when the text around it asks about the rows above, is an agreement, or says it "cannot be undone". "Next" or "Continue" past a page that only names a policy, and asks no agreement, is allowed |
| Paste and autofill | never pressed; no long press on a text field |
| Permission dialogs | only "deny" |
| System dialogs | only deny, dismiss, close, back, no, skip and "got it" |
| Paid context | "Subscribe", "Follow", "Continue" and similar when the screen shows a price |
| Deleting data | "delete", "clear", "reset" only from a snapshot **and** with no account on the phone. Deleting the account: never |
| The keyboard | its keys are never tapped. Text goes in through typing, which is judged |
| Other apps | while another app is in front, only going back and reopening the app |
| An unreadable screen | when the elements cannot be read, nothing is tapped |

## ⌨️ Typing

- 1 to 80 plain characters. No links, no addresses, no numbers of six digits or more.
- Never into a field for a password, a code or a card. Enter only in a search field.
- The field is tapped first, and that tap is judged too.

## 👆 Gestures

- Never a swipe from the top edge (the notification panel).
- Near the top, taps only on the app's own controls.
- No sideways swipe on a pressable row (swipe-to-delete). A carousel may be swiped.
- A "Slide to pay" control or a long press is judged like a tap.

## 🎯 How a tap is judged

- By every pressable control under the point, not only the one the model picked.
- An icon-only button is judged by its id (`btnPublish`).
- Right before each tap, the screen is read again. If it changed under the finger,
  nothing is pressed.

## ✅ Allowed on purpose

Opening an editor or the share sheet to look. Saving, bookmarking, searching, display
settings. The guard stops at the step that would publish, pay or reach another person.
