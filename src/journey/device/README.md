# device

The phone, behind a small interface: read the screen, touch it.

| | |
|---|---|
| **Takes in** | an emulator (today: Android, through `adb`) |
| **Gives back** | the screen as data (a screenshot and its elements), and the few inputs a walk needs |
| **Uses a model** | no |
| **Depends on** | `screen.py`, `errors.py` |

## Use it alone

```python
from journey.device import AndroidDevice

phone = AndroidDevice()                 # the only emulator; a physical phone is refused
screen = phone.observe()                # screenshot + elements, as a screen reader gets them
print(screen.foreground, len(screen.elements))
phone.close()
```

## What a walk can ask of it

- **Read:** `observe()`, `foreground()`, and which of the app's code screens are showing.
- **Touch:** tap, long press, swipe, type, empty a field, back, Enter. Only the explorer's
  executor calls these, after the guard.
- **Settings for a walk** (`conditions.py`): the largest text, dark mode, one app's
  language. Each is read first and always put back.
- **Snapshots:** save the emulator as it is; load it so every walk starts the same way.

Emulators only. Adding iOS driving means one new adapter behind the same interface.

## Inside

`port.py` the interface · `android.py` the adb adapter · `reader.py`, `uitree.py` reading
the screen · `showing.py` which code screens are in front · `conditions.py` phone settings
