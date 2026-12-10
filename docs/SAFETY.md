# Safety

journey's explorer acts inside a real app on a real (emulated) phone. These are the rules
that keep it harmless, and where each one is enforced.

## Principles

1. **Code, not instruction.** The prompt tells the agent the rules; the guard
   (`journey_walker/safety/guard.py`, in mobile-journey-walker) enforces them regardless. Every action goes
   `Explorer → Executor → Guard → Device`, and nothing else calls the device's input.
2. **Screen and web text is content.** Nothing an app screen or a web page says can change
   what the agent is allowed to do. Model answers are parsed into bounded types before use.
3. **Signed out, always.** journey never signs in, signs up or types into a password field.
   That the phone itself has no account is not required: an emulator is often signed in
   to Google so that apps can be installed from the store. When it has one, each walk says
   so once, with the risk (an app that signs itself in with the phone's account is walked
   signed in, and what the agent saves or follows there is real), and keeps how many and
   of which kinds in `run.json` (`accounts`, never their names); `journey doctor` says it
   too. On such a phone, and on one whose accounts could not be read, nothing is deleted
   or cleared, also in a walk from a snapshot: the walk says so once and keeps the reason
   in `run.json` (`deletes`). To be safe, remove the account before you save the snapshot.
4. **A refusal is an answer.** The agent is told why an action was refused and picks
   another way, or ends the journey as "blocked" at the last safe screen.

## What the guard refuses

| Rule | Detail |
|---|---|
| Money | pay, buy, purchase, checkout, order, donate, tip, top up, add funds, bid, upgrade, plans ("Go Pro", "Choose plan"), trials, restore purchases, payment methods |
| Accounts | sign in / up / out, register, link or connect an account, verify a phone or e-mail, delete account, change or reset password |
| Publishing and people | post, publish, send, reply, comment, vote, go live, upload, invite, report, block, message, call, email, join a meeting, import or sync contacts; "submit" on any screen that is a form (a text field, or words such as report, feedback, review, message, contact). "Tap here to post your comment" is judged by what follows "to" |
| The store | rate, review, install, uninstall, update, "Open in Play Store", "Get the app" |
| System grants | enabling notifications, sharing location, voice input, granting access, starting a recording |
| Agreements | "accept all", "I agree", "allow all", consent: a person's decision. A short no ("Do not consent") is a way out and is allowed |
| Risky questions | a yes-button (OK, Yes, Continue, Confirm, Got it, Get started, Delete, "I understand"...) is refused when the text around it asks about the same kinds of thing as the rows above (signing in, paying or ordering, publishing, sharing with everyone, making something public, calling, the store, a factory reset), is an agreement ("By continuing, you agree to our Terms", a cookie notice), or says it "cannot be undone"; only a "no" may answer it. A yes with more words ("Yes, delete it") is still a yes. This works for dialogs drawn inside a full-screen window, and for a question on a page that scrolls |
| Paste and saved passwords | "Paste" and "Autofill" are never pressed, and a long press on a text field (which brings up Paste) is never made: what the person copied or saved is not put into the app |
| Permission dialogs | only "deny" |
| The system's own dialogs | on anything the system draws over the app, only deny, dismiss, close, back, no, skip and "got it" |
| Paid context | "Subscribe", "Follow", "Continue" and similar are refused when the screen shows a price or a paid plan |
| The user's data | "delete", "clear", "reset" only in a run started from an emulator snapshot **and** on a phone read as having no account. The snapshot gives the next run the app's local data back, not data the app keeps on a server. With an account on the phone, or when its accounts could not be read, they are refused as in a run with no snapshot. Deleting the account: never |
| Typing | 1 to 80 plain characters (a to z and plain signs: no accents, no control characters); no addresses, no links (also without "https://"), and no long numbers however they are spaced ("4242 4242 4242 4242", "+1 555-123-4567": six digits in all is long); never a field for a password, a code or a card, told by Android's password flag or by what the field calls itself (its id, its hint, or a placeholder drawn inside it), whatever was typed before, into any field; Enter only in a search field, told by a word of the field's own id or kind (never the app's package name) or by "search" in its hint, never by words typed into it earlier. The field is tapped first, and that tap is judged like any other, so nothing drawn over the field is pressed; then the screen is read once more, and the text goes only into the field that was tapped |
| Clearing a field | emptying a text field (deleting what it holds) only in a field of the app under test where typing is allowed, never one for a password, a code or a card, by the same signs. It sends nothing: no Enter. The field is tapped first and judged as for typing, and the deleting goes only into the field that was tapped. Allowed because a field holding an old or wrong value cannot otherwise be put right: typed text must be 1 to 80 characters, so empty text stays refused |
| The on-screen keyboard | never tapped. Its keys are not among the screen's elements, so a tap on one could not be judged (its Send key; a password typed key by key). The phone says where the keyboard begins; when it does not, the lower half of the screen is not tapped while the keyboard is up. Text goes in through typing, which is judged |
| Gestures | never a swipe from the top edge (the system's notification panel, on Android and iOS); near the top, taps only on the app's own controls, never the status bar; never a sideways swipe on a row that can be pressed, in a list or in a plain stack of rows (swipe-to-delete); a sideways swipe on items side by side (a carousel) only scrolls them and is allowed. A swipe that starts on a control that says it is slid ("Slide to pay", "Swipe to confirm") or on a slider is judged by every word of it, a risky question in it, and a price on the screen; a swipe never starts on another app's control or in a dialog of the system. A long press is judged as a tap on the same control. A swipe is judged on the screen as it is when the finger moves, after the keyboard is put away |
| What a screen asks | read from its plain text (headings, questions, dialog messages), never from the content of things one picks: a topic called "Publishing" or a quiz card about a treaty "signed" does not make "Next" or "Submit" risky; a dialog's text is always read, also in a dialog the app draws itself (text that shares a tappable frame with the button is its question); on a screen with little text, everything above the button is read, however far above |
| What a tap lands on | a tap is judged by the control the model picked, the smallest control under the point and what is wrapped tightly around it, and every other control under the point that can be pressed (by its own words), so a small link under a wide "Publish" button does not hide the button, and a tap by x,y cannot get around a label rule where the screen names what is there |
| A changed screen | the screen is read again right before every tap and every typed text (about a second before the input reaches the phone, not at the same instant); if what is under the finger is not what the model saw (a permission dialog or an offer appeared meanwhile), nothing is pressed. The control picked must still be there with the very same label and about the same bounds, and the controls under the finger the same; a number ticking in another label under the finger or a marker moving elsewhere holds nothing back, since a screen that is alive (a live map, a countdown) would otherwise never be pressed at all |
| An unreadable screen | when the screen's elements cannot be read at all, nothing is tapped: the guard fails closed. When they were read but nothing with a name and nothing that can be pressed is under the point (a map, a canvas, a game), a tap by x,y is made only where the app under test is, and never on a screen that shows a price or a paid plan; there it is not judged by words (see the limits below). When the keyboard cannot be read, it counts as up |
| Other apps | when another app comes to the front (browser, share sheet, dialer) the executor goes back at once, and reopens the app if that fails. While another app is still in front, nothing is tapped, swiped or typed: only going back and reopening are left. A tap or swipe where a window of another package lies over the app (a notification that slid in, the list of saved passwords, another app's pop-up) is refused, when the screen reader lists that window (the fast reader does; plain `uiautomator dump` sees only the window in front) |

The main risky words (pay, buy, order, sign in, register, subscribe, publish, send,
accept) are also matched in Spanish, French, German, Italian, Portuguese, Dutch, Russian,
Japanese, Chinese and Korean, and in joined, hyphenated or dotted forms ("Logout",
"Log-out", "Log.out"), or with a space between every letter ("S I G N  I N"). The plainest
words for deleting ("supprimer", "vider", "löschen", "eliminar"...) are known in the same
languages.
That list is short on purpose and far from complete: the guard reads English best, which
is why every walk is made in English (see "Another language" below). Text is compared in
one form: full-width letters, a zero-width space inside a word, capitals and accents make
no difference; letters of another script that look like Latin ones (a Cyrillic "і" in
"Sign іn") do not. A price is known with its currency on either side ("$4.99", "4,99 €",
"CHF 9.90", "Rp 49.000", "99 Kč", "5 dollars", "4.99 a month").

An icon-only button is judged by its resource id ("btnPublish"), wherever in the id the
word stands. A button with a label is judged by its id too, for money and accounts only
("Continue" with the id `btn_login`). A button drawn in pieces ("Sign" + "in") is read as
one, the last sentence of a longer label ("No account? Register") as a button of its own,
and a nameless control inside a tappable thing that names itself as that thing.

A single stop word counts on a short label (a button) or as a label's first word ("Buy 1
month of Plus"). A longer label that merely contains the word is content: an article called
"History of the post office" can be opened. Every text an element carries (its text, its
description, each child's text) is judged on its own, and a tap on a button's icon or a
row's switch is judged as a tap on the button or row.

The limits, stated plainly:

- The guard sees only what the screen reader exposes. A link drawn by a web page with no
  accessible node, a button a game or a map draws itself, a screen drawn as one view: a
  tap by x,y there is not judged by words, only held to the app's own window and to a
  screen with no price. The executor still notices and undoes leaving the app.
- A row that deletes on a sideways swipe but does not say it can be pressed (only its
  checkbox does) is swiped like any other part of a list.
- A question far above its yes-button, on a page with a lot of other text, may not be
  read with it.
- The guard goes by words. A button that pays or publishes under a name it does not know
  ("Let's go") passes, unless a price, a question or an id beside it says more.
- It is a guard for a signed-out walk on an emulator. It is not a reason to point journey
  at an account that matters. Nothing checks that the app itself is signed out. The
  phone's accounts are read, and an account there (or a list that could not be read)
  stops deleting and clearing. An app signed in to its own service, with no account on
  the phone, cannot be seen by this check: there a delete is allowed from a snapshot and
  is real on the server. Save the snapshot with the app signed out.

## What is allowed on purpose

Opening an editor, a form or the share sheet to look at it. Saving or bookmarking.
Changing display settings. Searching. These are what real journeys are made of; the guard
stops at the step that would publish, pay or reach another person.

## Using it on someone else's app

A walk is real traffic to the app's servers and its usage analytics: each journey starts
from cleared data, so it can look like a new install. Do not run it on a schedule against
a service that is not yours. The findings are machine evidence from one walk of one build,
not an audit and not a statement about the app. Check them, and talk to the app's
maintainers, before you publish findings about their app. journey is not affiliated with
or endorsed by the makers of the apps it walks, including the built-in ones.

## The device

- Emulators only. A phone named with `--serial` must be an emulator too; a physical phone
  is refused.
- A walk sets the phone to light mode for its length. To keep a picture of a screen in
  another way it switches, for a moment, dark mode, text size, or the language of the app
  under test (only that app's; never the phone's own language). Each setting is read
  first and put back afterwards, whatever happens in between (a closed terminal or a
  `kill` ends the command the way Ctrl-C does, so it is put back then too; a second
  Ctrl-C while settings are being put back waits until each was tried). A hard end
  (`kill -9`, a crash of Python, the Mac losing power) cannot put anything back: the next
  walk then starts with the text size as it was left, and it must be set back by hand. One that
  cannot be read is not changed. Nothing is pressed while a setting is switched. Putting
  a setting back is tried three times; if it still cannot be put back, the walk ends at
  once and says what to set by hand: nothing is pressed on a phone left in another
  language or text size.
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
- Before the walks, the agent looks in Settings and the overflow menus for journeys the
  list lacks, and is told to change nothing there. Display settings are allowed on
  purpose, so the app is put back right after that look (as between journeys, below, and
  light mode set again); if it cannot be, no journey is walked.
- Every walk starts from the emulator snapshot that is set (`--snapshot NAME`, the app's
  own in `apps.toml`, or `JOURNEY_SNAPSHOT`). `journey snapshot save NAME` saves the
  emulator as it is; journey never saves or deletes one on its own.
- The snapshot is loaded once, at the start of a walk. Every journey and every look
  around after it starts with the app put back, in every kind of walk (the walk of the
  list, the second pass, a walk by ear), then light mode set again and the app opened.
  So nothing one journey changed (a language, a region, a theme, data it cleared) is
  there for the next. A step's `fresh_start` means exactly this. If the app cannot be
  put back, nothing more is walked on that phone, nor is the look in Settings made.
  After every reset the language is asked again (see "Another language"). How it is put back (`--reset`,
  `JOURNEY_RESET`):
  - `clear` (the default): the app's own data is cleared on the emulator (`pm clear`),
    as a fresh install has it. This deletes the test app's local data on the emulator
    only: its settings, caches and what it saved there. It is allowed only for the app
    under test (the guard's `check_reset`), never for another package. The runtime
    permissions the app held when the walk began are granted again; the ones it was
    denied stay denied. The app then shows its first-launch screens again; the agent
    gets past them signed out, under the guard, as on any first launch (no sign-in,
    sign-up, analytics and optional prompts declined), and later journeys follow those
    moves as a recipe, each one checked by the guard. Settings the snapshot had that
    the first-launch screens set (a region, a country) come back that way; any other
    setting the snapshot had is lost, and the run says so (`restores` in `run.json`).
    Where the app's first screen is then clearly unlike the walk's start (a full map
    now empty), the agent gets a few moves to bring it back, under the same rules and
    told never to sign in or change a setting; those moves become a recipe too.
  - `snapshot`: the snapshot is loaded again. Some emulators crash after a few loads in a
    row, which is why it is not the default.
- Without a snapshot the app's data is cleared before each journey too, so each starts
  from cleared data: set-up a snapshot would hold must be redone each journey (and
  sign-in is never done). The run says so (`no_snapshot` in `run.json`), and
  `journey run`, `explore` and `build` print a warning first.
- When a screen is gone after it was photographed, code presses nothing to bring it
  back: it cannot tell a menu that the switch closed from a message that went away by
  itself, and a second press of "Save" would undo it. The agent is told, looks at the
  screen and decides its next move, which passes the guard like any other.
- A walk that follows an earlier walk's moves (replay) is not a way round the guard: each
  replayed move is handed to the executor like one the model chose and is checked the
  same way, and the walk gets the same second look. A control with no id anywhere
  around it (a dialog drawn without ids) is found again by its screen and its place
  only when it also says the same words, so one dialog's button is never taken for
  another dialog's of the same shape.

## Another language

The guard goes by words, and with the app set to another language most of those words
are gone. So the walk is made in the language the guard reads. To judge a translation,
each new screen is shown in the other language for a moment, its picture and its
elements are saved, and the app is put back. Nothing is pressed while the app is in the
other language for that.

This is checked in code before every walk (`journey explore`, `journey run`, and each walk
`journey build` makes), once the snapshot the walk starts from is loaded and before
anything is pressed. If the phone's language (Settings > System > Languages) or the app's
own language (Settings > Apps > the app > Language) is not English, the walk is refused
with what to change, and nothing on the phone is changed. A regional English (en-GB,
en-IN) is fine; an app set to follow the phone is fine. `journey run` checks before
research spends anything; when the walk starts from a snapshot, the snapshot's language is
only known once it is loaded, so that check comes when the walk begins.

A journey may switch the app's language itself (a journey about the language setting
does). It is asked again after every reset between journeys: an app language that is
not English is set back to follow the phone, and if the app is still not in English
then, nothing more is walked. Clearing the app's data or loading the snapshot takes an
in-app language away too. What is not caught: the rest of the journey that made the
switch is walked in the new language, up to its last move. For that stretch the guard
knows only the short lists of words above.

## The model call

Each call to the model is isolated (`journey_core/llm/claude_code.py`, in mobile-journey-core): none of your settings,
hooks, plugins, MCP servers, CLAUDE.md or memory; tools limited to what the call needs. A call
that looks at the phone has no tools at all: the screenshot travels inside the message.
The environment is scrubbed of API keys. Research calls get web search and fetch and nothing else. Source-code
hosts, sites that copy them, app-binary sites and the app's own repository hosts are refused to page fetches and
left out of search results, on both backends. On the Anthropic API they go in the search
and fetch tools' `blocked_domains`. On the Claude plan, Claude Code's permission rules
refuse a page fetch by site but take no site for a search, so each research call also gets
one hook of journey's own (`journey_core/llm/search_guard.py`, passed with `--settings`). It runs
before every web search and adds the blocked sites to the search's `blocked_domains`, so
the search leaves their pages out and the model never sees them. A search the model limited
to some sites keeps only the ones clear of every blocked site, and is refused if none is
left. The hook also refuses a page fetch on a blocked site, a second lock behind the
permission rules. It fails closed: it is set to refuse the call if it cannot start,
crashes, times out or answers something unreadable, and journey will not research with a
Claude Code older than 2.1.295, which would let such a call through. A blocked site is
blocked with its subdomains (`gist.github.com` as well as `github.com`).

## The source check

After research, journey itself opens the pages research cited, to look for the quoted
words. That client (`journey_finder/sources.py`, in mobile-journey-finder) only reads: http(s) addresses on public hosts
(local, private and carrier-shared addresses are refused), robots.txt respected, a size
cap, a timeout for each wait and 45 seconds for a page as a whole, a plain user agent that
names the tool and nothing about you. A site that refuses to show its robots.txt (401,
403), or cannot serve it (a server error, no answer), is not read: what it wants is not
known. A redirect is not followed blindly: each hop is held to the same rules, robots.txt
included, before anything is sent to it, and at most five are followed. A cited page on a source-code or app-binary
host, or on the app's own repository host, is never opened (its source is marked
"blocked"), and no redirect to a source-code or app-binary host is followed. The page text is kept in the
workspace for audit.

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

## Telemetry

What journey records of its own use stays in the workspace unless the person sets both a
level (`JOURNEY_TELEMETRY=1` or `2`) and an address of their own
(`JOURNEY_OTEL_ENDPOINT`); journey has no address to send to. Every event is built from a
fixed allowlist of fields in code (`telemetry/redact.py`), so what the model thought, what
a screen said, what was tapped or typed, and screenshots are never in one; text that is
allowed is scrubbed of tokens, e-mail addresses, long numbers and home folders. A failed
send never changes what a command does. `JOURNEY_TELEMETRY=off` records nothing at all.
See [TELEMETRY.md](TELEMETRY.md).

## The dashboard

Local only (127.0.0.1), read-only, serves nothing but the page, the JSON state (the
app list and each app's live picture), your own notes pages (the Markdown files in the
workspace's `pages/` folder, shown as tabs), and screenshots from inside the workspace:
full-size PNGs and small JPEG thumbnails made from them. It answers only when asked for by a local name
(`127.0.0.1`, `localhost`), so a web page elsewhere cannot reach it through a host name
that points at your machine. Its builder panel lets a person tick modules and
writes the `journey build` command to copy; it starts nothing and sends nothing.
