# platform

What differs from one phone platform to the next, as plain data, so the rest of journey
reasons about screens in general and never spells out one platform's names.

| Item | What |
|---|---|
| **Takes in** | the name of a platform ("android", "ios"), and a screen's elements to ask about |
| **Gives back** | a `PlatformProfile`: how the app's own ids are written and read, the system's own packages, a dialog's ids, which classes scroll and what kind of control each class is, the touch target, a typical phone's width (to size a screen saved without its density), whether there is a system back button and how to tell the agent about it |
| **Uses a model** | no |
| **Depends on** | `screen.py` only |

## Use it alone

```python
from journey.platform import ANDROID, profile_for

android = profile_for("android")                  # the same as ANDROID
android.short_id("org.wikipedia:id/search")       # "search"
android.id_words("org.wikipedia:id/btnPublish")   # "btn Publish"
android.is_shared_id("android:id/button1")        # True: every dialog's yes-button
android.frame_of(screen.elements)                 # the app's own frame of a screen
android.units_per_pixel((1080, 2400), 160 / 420)  # (0.38, False): what the phone reported
android.units_per_pixel((1080, 2400))             # (0.38, True): a guess, 412 dp across
```

## Sizes

Sizes are measured in points (dp on Android). The phone says how many one pixel is, and a
walk saves that with each screen. A screen saved without it (a walk from before it was
kept) is measured as a typical phone of its platform, its shorter side taken to be:

| Platform | Touch target | Typical width (the guess) |
|---|---|---|
| Android | 48 dp | 412 dp: 1080 px at 420 dpi is 411.4 dp; 411 would make a 48 dp button 47.95 |
| iOS | 44 points | 390 points: a 6.1-inch iPhone |

A finding measured by the guess says so. The guess is right to within a few points on
phones and too large on tablets.

## Who reads it

```mermaid
flowchart LR
    P["pipeline<br/>picks the profile<br/>from the app's platform"] --> G["safety: the guard"]
    P --> X["explore: replay, prompts<br/>(through the guard)"]
    P --> T["module.Tools"] --> M["modules: colors, screenreader"]
    G & X & M -.-> PR["platform/"]
```

The profile is picked once, in `pipeline.py` (`Context.profile`), and handed down: to the
guard, which the explorer reads it from; to the replayer; to the modules through
`module.Tools`. Code that is handed none uses `ANDROID`, the one platform walked today.

## Toolkits

A UI toolkit has habits of its own on top of its platform's. Each is a `Toolkit`, kept with
the platform it runs on, and a profile lists the toolkits its apps are built with:

| Platform | Toolkits | A habit that changes how a screen reads |
|---|---|---|
| Android | `VIEWS` (XML Views), `COMPOSE` (Jetpack Compose) | Compose wraps a card in an outer box of the same size that says it can be pressed (`same_size_wrapper`) |
| iOS | `UIKIT`, `SWIFTUI` | none known yet |

A screen does not say which toolkit drew it, and one app often mixes two, so a rule of any
of a platform's toolkits holds on every screen of that platform.

## Inside

`profile.py` the `PlatformProfile` and `Toolkit` types and what generic code asks of
them · `android.py` Android's profile and toolkits · `ios.py` iOS's profile and toolkits.
Nothing walks an iOS app yet; its profile is what an iOS adapter will be read with.
