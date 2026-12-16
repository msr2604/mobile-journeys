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
| Coverage | yes | yes, by the screen's words (a floor) |
| Modules | yes | yes, except `localization` |
| Builds from a store (`journey add`) | yes | kept and installed on an iPhone only; not walked for now |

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

## 📥 Add an app from its build

No source needed. Give journey the build, and it installs it on the phone when a walk
needs it:

```bash
journey add app.apk                                   # also .apks, .xapk, .apkm, or a folder of splits
journey add de.markusfisch.android.binaryeye --from f-droid
journey add MyApp.app                                 # iOS: built for the simulator
journey add org.wikimedia.wikipedia --from app-store  # iOS: kept, not walked for now (see below)
```

For Android, `--from` is `f-droid`, `apk-pure` or `google-play`. Downloads use
[apkeep](https://github.com/EFForg/apkeep). Google Play needs your own apkeep sign-in
file (`~/.config/apkeep/apkeep.ini`); journey never asks for or keeps a password. Stores
limit downloads: when one says no, wait and try later. Who signed an APKPure build is not
checked.

`app-store` uses [ipatool](https://github.com/majd/ipatool), signed in once by you
(`ipatool auth login`). Free apps only. An App Store build is locked to the Apple ID
that got it, so it runs only on a real iPhone signed in to that Apple ID, not on a
simulator.

**Walks on a real iPhone are switched off for now**: starting each journey afresh would
delete the app's data there. So an App Store build can be kept, and installed on an iPhone
with [mobile-app-depot](https://github.com/msr2604/mobile-app-depot), but not walked. To
walk an iOS app, add a build made for the simulator (a `.app`).

A new app is added to your `apps.toml`; a known one keeps its entry. When the Android and
iOS versions have the same name, they become one app there.

### Which build is walked

Builds are kept in `<workspace>/builds/`, and the newest one counts: the highest version,
then the highest build number, then the one added last. Each walk says which build it
walks.

| On the phone | What the walk does |
|---|---|
| no such app | installs the newest kept build |
| an older version | installs the newest kept build over it; the app's data stays |
| the same version | walks it; if you added that version more than once, installs the last one again |
| a newer version | walks what is on the phone, and says so |

journey never removes an app to change its version. If the phone refuses the kept build
(signed with another key, for example), the walk stops and says what to do. With `--reset
snapshot`, the build inside the snapshot is walked: install the new one and save the
snapshot again.

### When nothing is known about the app

Research reads public pages, so it may find nothing for a private or new app. The walk
then starts with a look around the app, adds the journeys it finds and walks them.

Without source there is no coverage, only the walk and its issues.
The work is done by [mobile-app-depot](https://github.com/msr2604/mobile-app-depot).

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
