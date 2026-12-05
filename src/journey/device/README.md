# device

The phone, behind a small interface: read the screen, touch it. One port, and one adapter
a platform beside it.

| Item | What |
|---|---|
| **Takes in** | an emulator (today: Android, through `adb`) |
| **Gives back** | plain data: the screen (a screenshot and its elements), the names of the app's code screens in front, and the few inputs a walk needs |
| **Uses a model** | no |
| **Depends on** | `screen.py`, `errors.py`; the Android adapter also `platform/` (its profile: which classes scroll) |

## Use it alone

```python
from journey.device.android import AndroidDevice

phone = AndroidDevice()                 # the only emulator; a physical phone is refused
screen = phone.observe()                # screenshot + elements, as a screen reader gets them
print(screen.foreground, len(screen.elements))
print(phone.showing("org.wikipedia"))   # ("MainActivity", "HomeFragment")
phone.close()
```

## What a walk can ask of it

- **Read:** `observe()`, `foreground()`, and `showing(package)`: which of the app's code
  screens are in front, as plain names. `units_per_pixel()` is the screen's density: how
  many dp (points on iOS) one pixel is, or None when the phone cannot say; every look
  carries it (`Observation.units_per_pixel`) and a walk saves it with the screen. The adapter reads its own output; the explorer
  never parses a platform's text.
- **Touch:** tap, long press, swipe, type, empty a field, back, Enter. Only the explorer's
  executor calls these, after the guard.
- **Settings for a walk:** the largest text, dark or light mode, one app's language.
  `conditions.py` says what each means; the adapter says how its phone does it, reads it
  first and always puts it back.
- **Snapshots:** save the emulator as it is; load it so every walk starts the same way.
- **The app's own data:** the runtime permissions it holds; its data cleared, and those
  permissions granted again. Only for the app under test, after the guard.

Emulators only. Adding iOS driving means one new adapter in `ios/` behind the same
interface; nothing outside `device/` changes but the line in `pipeline.py` that picks it.

## Inside

| File | Takes in | Gives back |
|---|---|---|
| `port.py` | nothing | the `Device` interface every adapter keeps |
| `conditions.py` | a setting by its meaning | `Condition`: text scale, theme, one app's language |
| `android/` | an Android emulator, through adb | `AndroidDevice` ([README](android/README.md)) |
| `ios/` | nothing yet | where a simulator adapter would go ([README](ios/README.md)) |
