# Apps

journey comes with six open-source apps ready to use. Any other app works too, including
a private one. journey is not affiliated with the makers of these apps.

```
$ journey apps
wikipedia        Wikipedia        native                 account: optional
pocket-casts     Pocket Casts     native                 account: optional
onebusaway       OneBusAway       native                 account: none
mbta-go          MBTA Go          native                 account: none
joplin           Joplin           react-native           account: none
open-food-facts  Open Food Facts  flutter                account: optional
```

## ✅ What works today

| Stage | Android | iOS |
|---|---|---|
| Research | yes | yes |
| Counting screens from source | native, Compose, Flutter, React Native | native, SwiftUI, Flutter, React Native |
| Walking the app | yes | yes, on a simulator |
| Coverage | yes | not yet |
| Modules | yes | yes, except `by-ear` and `localization` |

## ➕ Add your own app

Make `apps.toml` in your workspace folder:

```toml
[[app]]
id = "acme-shop"                      # lower-case letters, digits and dashes
name = "Acme Shop"
android_package = "com.acme.shop"     # and/or ios_bundle = "com.acme.Shop"

# optional: the source, so journey can show coverage
android_repo = "git@git.acme.example:mobile/shop-android.git"
# optional: the maker's own sites, so research can tell them apart
sites = ["acme.example"]
# optional: how the screens are built (default "native")
framework = "native"
```

Then `journey run acme-shop`. An entry with a built-in app's id replaces it.

`framework` is one of `native`, `native-views`, `native-compose`, `uikit`, `swiftui`,
`flutter`, `react-native` or `compose-multiplatform`.

## 📦 Where the source can come from

- GitHub's short form: `owner/name`
- any git URL, public or private: `https://...`, `ssh://...`, `git@host:team/app.git`
- a folder on your machine: read where it is, nothing cloned

Or no source at all. journey still researches and walks the app, and coverage says
"unavailable". `journey analyze APP --source FOLDER` points one run at a folder.

## 🔒 Private code

Private repositories are cloned with your own git sign-in. If `git clone URL` works in
your terminal, it works for journey. journey never asks for or stores a password.

Your source stays on your machine. It is read locally to count screens. None of it is
sent to a model. More: [What leaves your machine](what-leaves-your-machine.md).
