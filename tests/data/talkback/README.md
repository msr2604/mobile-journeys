# TalkBack recordings

20 screens of the Wikipedia Android app (`org.wikipedia`), recorded on an API 37 emulator,
signed out, with a generic reading history. `tests/test_screenreader.py` holds journey's
screen reader to them.

- `NAME.xml`: the screen's tree as journey reads it (TalkBack off; trimmed to the app's
  windows and to attributes that are not at their default).
- `NAME.talkback.txt`: what TalkBack 17 said at each stop, in order, stepping with swipes
  from the first item to the last (`left top right bottom<TAB>speech`, `-` when its focus
  box was not seen).

## Where the text comes from

- The app's own words (buttons, menus, settings) are from the Wikipedia Android app,
  © Wikimedia Foundation, under the Apache License 2.0.
- Article titles, extracts and descriptions are from Wikipedia, under the Creative Commons
  Attribution-ShareAlike 4.0 licence (CC BY-SA 4.0), by Wikipedia's contributors.

They are here only as test data. journey is not affiliated with or endorsed by the
Wikimedia Foundation; "Wikipedia" is its trademark.
