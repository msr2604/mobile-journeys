# device/android

An Android emulator driven through `adb`, behind `journey.device.Device`. Nothing is
installed on the device; the optional `fast` extra pushes one helper file to its temp
folder and removes it again.

| Item | What |
|---|---|
| **Takes in** | one running emulator (a physical phone only with `allow_physical=True`) |
| **Gives back** | the screen as `journey.screen` elements, the app's code screens in front as names, raw input, the walk's settings set and put back |
| **Depends on** | `journey.device` (the port and the conditions), `journey.screen`, `journey.errors`, `journey.platform` (the Android profile: which classes scroll) |

## Use it alone

```python
from journey.device.android import AndroidDevice
from journey.device.android.settings import applied
from journey.device.conditions import DARK

phone = AndroidDevice()
with applied(phone, DARK):              # dark mode for a moment, then back as it was
    screen = phone.observe()
phone.close()
```

## Inside

| File | Takes in | Gives back |
|---|---|---|
| `adb.py` | adb's location, a serial | `Adb`: one command run for one device; the one emulator to drive |
| `device.py` | an `Adb` | `AndroidDevice`: looking, input, the app, snapshots, the claim on the emulator; the density, read once from `wm density` (an override wins): dp per pixel is 160 / dpi |
| `reader.py` | an `Adb` | the screen's UiAutomator XML: `uiautomator dump`, or the faster helper |
| `uitree.py` | UiAutomator XML | a flat list of `Element`s, named as TalkBack would read them |
| `showing.py` | `dumpsys activity top` | the resumed activity and the fragments really visible |
| `appdata.py` | a package | the runtime permissions it holds (`dumpsys package`); its data cleared (`pm clear`) and those granted again |
| `settings.py` | a `Condition` | `settings put`, `cmd uimode`, `cmd locale`; `applied` puts them back; `not_english` |
