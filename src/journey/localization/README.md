# localization

Is a screen properly shown in the language it was asked for?

| | |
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

## A walk in another language

```mermaid
sequenceDiagram
    participant B as Builder
    participant P as Phone
    participant G as Guard
    B->>P: set only this app's language (never the phone's)
    loop each move of the light walk
        B->>G: the same control, found without its words
        G-->>B: allowed only if the light walk pressed it
        B->>P: press it, save the screenshot
    end
    B->>P: put the app's language back
```

The guard reads words, and in another language it cannot. So such a walk may press only
what the light walk already pressed ([Safety](../../../docs/SAFETY.md)).

## Inside

`texts.py` what code can tell · `review.py` one screenshot reviewed · `module.py` the
module
