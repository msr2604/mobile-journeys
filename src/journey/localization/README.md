# localization

Is a screen properly shown in the language it was asked for?

| Item | What |
|---|---|
| **Takes in** | one screenshot of the app in a language, the screen's elements, and (when known) the texts of the same journey in the app's first language |
| **Gives back** | words left untranslated, translations that do not fit, placeholders shown raw, wrong formats, a screen not mirrored for right-to-left languages |
| **Module** | `localization:CODE` (opt-in): `localization:fr`, `localization:ar` |
| **Uses a model** | to look at the picture; raw placeholders and unchanged texts are found by code |
| **Depends on** | `screen.py`, `module.py`, the model interface |

## Use it alone

```bash
journey use localization --png shot.png --language fr
journey build wikipedia --with localization:fr --journey ID
```

```python
from journey.localization import leftovers, same_as

print(leftovers(["Bonjour %1$s", "settings_title", "Rechercher"]))
# [('placeholder', 'Bonjour %1$s'), ('raw_key', 'settings_title')]
print(same_as(["Rechercher", "Settings"], {"Settings", "Search"}))   # ['Settings']
```

## Another language, without walking in it

```mermaid
sequenceDiagram
    participant W as Second pass (in a language the guard reads)
    participant P as Phone
    W->>P: the saved route reaches a new screen
    W->>P: set only this app's language (never the phone's)
    P-->>W: the screen in that language: picture and elements
    W->>P: put the app's language back
    Note over W,P: nothing is pressed while the app is in the other language
    W->>P: the next move, as before
```

The guard reads words, and in another language it cannot. So no journey is walked in
another language: each screen is shown in it for a moment and photographed
([Safety](../../../docs/SAFETY.md)).

## Inside

`texts.py` what code can tell · `review.py` one screenshot reviewed · `module.py` the
module
