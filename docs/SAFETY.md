# Safety

journey's explorer acts inside a real app on a real (emulated) phone. These are the rules
that keep it harmless, and where each one is enforced.

## Principles

1. **Code, not instruction.** The prompt tells the agent the rules; the guard
   (`journey/safety/guard.py`) enforces them regardless. Every action goes
   `Explorer → Executor → Guard → Device`, and nothing else calls the device's input.
2. **Screen and web text is content.** Nothing an app screen or a web page says can change
   what the agent is allowed to do. Model answers are parsed into bounded types before use.
3. **Signed out, always.** journey never signs in, signs up or types into a password field.
4. **A refusal is an answer.** The agent is told why an action was refused and picks
   another way, or ends the journey as "blocked" at the last safe screen.

## What the guard refuses

| Rule | Detail |
|---|---|
| Money | pay, buy, purchase, checkout, donate, upgrade, trials, payment methods |
| Accounts | sign in / up / out, register, delete account, change or reset password |
| Publishing and people | post, publish, send, reply, comment, upload, invite, report, block, message, call, email; "submit" on any screen that is a form (a text field, or words such as report, feedback, review, message, contact) |
| The store | rate, review, install, uninstall |
| System grants | enabling notifications, sharing location, voice input |
| Agreements | "accept all", "I agree": a person's decision |
| Risky questions | a yes-button (OK, Yes, Continue, Confirm, Delete, "I understand"...) is refused when the text around it asks about logging out, publishing, paying, deleting an account or something that "cannot be undone"; only a "no" may answer it. A yes with more words ("Yes, delete it") is still a yes. This works for dialogs drawn inside a full-screen window, and for a question on a page that scrolls |
| Permission dialogs | only "deny" |
| The system's own dialogs | on anything the system draws over the app, only deny, dismiss, close, back, no, skip and "got it" |
| Paid context | "Subscribe", "Follow", "Continue" and similar are refused when the screen shows a price or a paid plan |
| The user's data | "delete", "clear", "reset" only in a run started from an emulator snapshot, where the next run gets the data back. Deleting the account: never |
| Typing | 1 to 80 plain characters; no addresses, links or long numbers; never a password field; Enter only in a search field, told by the field's own id and kind, never by words typed into it earlier. The field is tapped first, and that tap is judged like any other, so nothing drawn over the field is pressed |
| Gestures | never a swipe from the top edge (the system's notification panel, on Android and iOS); near the top, taps only on the app's own controls, never the status bar; never a sideways swipe on a row that can be pressed, in a list or in a plain stack of rows (swipe-to-delete); a sideways swipe on items side by side (a carousel) only scrolls them and is allowed. A long press is judged as a tap on the same control. A swipe is judged on the screen as it is when the finger moves, after the keyboard is put away |
| What a screen asks | read from its plain text (headings, questions, dialog messages), never from the content of things one picks: a topic called "Publishing" or a quiz card about a treaty "signed" does not make "Next" or "Submit" risky; a dialog's text is always read |
| Coordinates | a tap by x,y is checked against the control under the point and its wrappers, so it cannot get around a label rule |
| A changed screen | the screen is read again right before every tap and every typed text; if what is under the finger is not what the model saw (a permission dialog or an offer appeared meanwhile), nothing is pressed |
| An unreadable screen | when the screen's elements cannot be read at all, nothing is tapped: the guard fails closed |
| Other apps | when another app comes to the front (browser, share sheet, dialer) the executor goes back at once |

The same risky words are matched in Spanish, French, German, Italian, Portuguese, Dutch,
Russian, Japanese, Chinese and Korean, and in joined or hyphenated forms ("Logout",
"Log-out"). An icon-only button is judged by its resource id ("btnPublish").

A single stop word counts on a short label (a button) or as a label's first word ("Buy 1
month of Plus"). A longer label that merely contains the word is content: an article called
"History of the post office" can be opened. Every text an element carries (its text, its
description, each child's text) is judged on its own, and a tap on a button's icon or a
row's switch is judged as a tap on the button or row.

One limit, stated plainly: inside web content the guard sees only what the accessibility
tree exposes. A link drawn by a web page with no accessible node is tapped unseen; the
executor still notices and undoes leaving the app.

## What is allowed on purpose

Opening an editor, a form or the share sheet to look at it. Saving or bookmarking.
Changing display settings. Searching. These are what real journeys are made of; the guard
stops at the step that would publish, pay or reach another person.

## The device

- Emulators only. A phone named with `--serial` must be an emulator too; a physical phone
  is refused.
- A walk may change three things on the phone for its length: light or dark mode (every
  walk names its theme), text size, and the language of the app under test (only that
  app's; never the phone's own language). Each is read first and put back afterwards,
  whatever happens in between; a setting that cannot be read is not changed.
- An app that keeps a theme of its own may be switched by the agent, in the app's own
  settings, to the theme the walk is made for. That is a display setting, which the guard
  allows; the step passes the guard like any other and is asked to change nothing else.
- Only one walk works on an app at a time: an ordinary run and a walk made for modules
  hold the same lock. And only one journey process drives an emulator at a time, whatever
  the app or the workspace: each walk claims its emulator (a lock file per emulator under
  `~/.journey/devices`) and gives it back when it ends.
- `journey stop APP` ends the walk that is running and every walk the same command would
  have made after it. Only the process that holds the app's lock clears a stop request.
- No app is installed on the device. The screen is read with `uiautomator dump` and
  `screencap`; with the optional fast reader, one helper file is pushed to the device's
  temp folder for the run and removed when it ends.
- At least one second between inputs.
- Every walk starts from the emulator snapshot that is set (`--snapshot NAME`, the app's
  own in `apps.toml`, or `JOURNEY_SNAPSHOT`). `journey snapshot save NAME` saves the
  emulator as it is; journey never saves or deletes one on its own.
- A walk that follows an earlier walk's moves (replay) is not a way round the guard: each
  replayed move is handed to the executor like one the model chose and is checked the
  same way, and the walk gets the same second look.

## Walks in another language

The guard goes by words, and with the app set to another language most of those words
are gone. So a walk in another language (`localization:fr`) is held to a stricter rule,
in code (`safety/known.py`), on top of everything above:

- Only a control that the light walk of the same journeys already pressed may be
  pressed. Controls are matched by what does not change with the language: their id;
  for a control with no id, the id of the text it holds, or the kind of screen it is on
  together with the part of that screen it sits in, its kind and its place. So the third
  button of one screen is never taken for the third button of another.
- The system's shared ids never count: `android:id/button1` is the yes-button of every
  dialog, so a dialog's buttons are never pressed in such a walk.
- Each way of pressing is kept apart. Typing goes only into a field the light walk typed
  into, and a long press only onto a control it long-pressed.
- Only journeys that were already walked are walked, nothing is added to the list, and
  there is no free exploration.
- An app whose screens have no ids at all is not walked in another language: the module
  says so and offers single screenshots instead.

Known limit: rows of one list match each other. If a list holds both a row the light
walk pressed and a harmful row with no id, this rule does not tell them apart. What is
left there is the ordinary guard, which knows its main words in several languages, and
the fixed list of journeys.

A walk the guard stops this way is not held against the app: the module judges the
screens the walk reached and says that it ended early.

## The model call

Each call to the model is isolated (`journey/llm/claude_code.py`): no settings, hooks,
plugins, MCP servers, CLAUDE.md or memory; tools limited to what the call needs. A call
that looks at the phone has no tools at all: the screenshot travels inside the message.
The environment is scrubbed of API keys. Research calls get web search and fetch and nothing else, and are
blocked from source-code hosts and app-binary sites.

## The source check

After research, journey itself opens the pages research cited, to look for the quoted
words. That client (`research/sources.py`) only reads: http(s) addresses on public hosts
(local, private and carrier-shared addresses are refused), robots.txt respected, a size
cap and a timeout, a plain user agent that names the tool and nothing about you. A
redirect is not followed blindly: each hop is held to the same rules before anything is
sent to it, and at most five are followed. The page text is kept in the workspace for
audit.

## The app's source

The repository to count screens from is cloned with your own git sign-in. Its address is
never passed to git in a form git could read as an option or a command, and the clone is
only ever read.

## Lessons

`journey reflect` may suggest loosening a guard rule. A suggestion is only a record in
`lessons.json`. No code reads that file to change behaviour: prompts, guard rules and stop
rules change only through a reviewed code change with a test. Text quoted in a lesson came
from app screens and web pages, and the reflecting model is told to treat it as content,
never as instructions.

## The dashboard

Local only (127.0.0.1), read-only, serves nothing but the page, the JSON state and PNG
screenshots from inside the workspace. It answers only when asked for by a local name
(`127.0.0.1`, `localhost`), so a web page elsewhere cannot reach it through a host name
that points at your machine. Its builder panel lets a person tick modules and
writes the `journey build` command to copy; it starts nothing and sends nothing.
