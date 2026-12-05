# device/ios

Empty on purpose. An adapter that drives an iOS simulator would go here, next to
[`android/`](../android/README.md), behind the same interface
([`port.py`](../port.py)).

| Item | What |
|---|---|
| **Takes in** | (would) a booted iOS simulator |
| **Gives back** | (would) what `Device` promises: the screen as elements, the code screens in front, the few inputs a walk needs |
| **Depends on** | (would) `journey.device`, `journey.screen`, `journey.errors` |

What it would need to bring, each in its own file like the Android adapter:

- a way to read the screen's accessibility tree and turn it into `journey.screen.Element`s
- the names of the app's code screens in front, as plain names
- how to put the simulator under each `journey.device.conditions.Condition` (text size,
  dark mode, one app's language) and back again

Nothing outside `device/` would change, except `pipeline.py` picking it for iOS.
