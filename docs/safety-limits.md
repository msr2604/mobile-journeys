# Limits of the guard

Back to [Safety](SAFETY.md). The guard goes by words. Here words are not enough. The guard
is part of mobile-journey-walker, whose
[own page](https://github.com/msr2604/mobile-journey-walker/blob/main/docs/safety-limits.md)
has the newest list.

## 🌍 Languages

- The main risky words are also known in Spanish, French, German, Italian, Portuguese,
  Dutch, Russian, Japanese, Chinese and Korean. That list is short and far from complete.
- Joined or spaced-out forms count ("Logout", "Log-out", "S I G N  I N").
- Capitals, accents, full-width letters and hidden spaces make no difference.
- Cyrillic and Greek letters drawn like Latin ones ("Sign іn" with a Cyrillic "і") are
  read as the plain letter. Look-alikes from other scripts are not known.

**So every walk is in English.** Before each walk, code checks the phone's and the app's
language. If either is not English, the walk is refused. Regional English is fine.
Translations are judged from pictures, and nothing is pressed in that language.

A journey about the language setting may switch it. The rest of that one journey is then
walked in the new language. The language is checked again after each reset.

## ⚠️ What it does not catch

| Case | What happens |
|---|---|
| a paying button with an unknown name ("Let's go") | passes, unless a price or id nearby says more |
| a web link with no accessible node, a game, a map | a tap there is not judged by words; it stays inside the app, off priced screens |
| a row that deletes on a sideways swipe but does not say it can be pressed | swiped like any list |
| a question far above its yes-button, among a lot of text | may not be read with it |
| another app's window over this one | refused only when the screen reader lists it. Plain `uiautomator dump` does not |
| an app signed in to its own service, with no account on the phone | not seen. A delete from a snapshot is real on the server |

## 🔑 Accounts on the phone

An emulator is often signed in to Google. When it is, each walk says so once, and nothing
is deleted or cleared. `run.json` keeps the number and kinds of accounts (`accounts`),
never their names. `journey doctor` says it too.

Remove the account, and sign the app out, before you save the snapshot. The guard is built
for a signed-out walk on an emulator, not for an account that matters.
