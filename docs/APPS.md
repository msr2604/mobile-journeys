# Apps

journey comes with six open-source apps ready to use (`journey apps` lists them, with
their packages and source repositories filled in). Wikipedia is the example throughout
this page. journey is not affiliated with the makers of these apps; before you publish
findings about one, read [Using it on someone else's app](SAFETY.md#using-it-on-someone-elses-app).
What works today:

| Stage | Android | iOS |
|---|---|---|
| Research | yes | yes |
| Source counting and coverage | native, Compose, Flutter and React Native apps | native, SwiftUI, Flutter and React Native apps |
| Walking the app | yes | no: iOS is source-count only |
| Modules (they judge walks) | yes | no |

Flutter screens are counted from the app's Dart code, React Native screens from its
JavaScript or TypeScript, and on the phone both are told apart by their own words.

## Add your own app

Any app works, including your company's. Create `apps.toml` in your workspace folder
(`workspace/apps.toml`, or wherever `JOURNEY_HOME` points):

```toml
[[app]]
id = "acme-shop"                      # lower-case letters, digits and dashes
name = "Acme Shop"
android_package = "com.acme.shop"     # and/or ios_bundle = "com.acme.Shop"

# optional: where the source is, so journey can report coverage
android_repo = "git@git.acme.example:mobile/shop-android.git"
ios_repo = "https://git.acme.example/mobile/shop-ios.git"
# optional: the maker's own web sites, so research can tell first-party pages apart
sites = ["acme.example"]
# optional: how the screens are built, which picks the source readers (default "native")
framework = "native"
```

`framework` is one of `native` (the platform's own toolkits: views and Compose on Android,
UIKit and SwiftUI on iOS), `native-views`, `native-compose`, `uikit`, `swiftui`, `flutter`,
`react-native` or `compose-multiplatform`. Case and spacing do not count ("React Native"
is `react-native`); anything else is an error that lists these.

Then use it like any other app: `journey run acme-shop`. An entry with the id of a
built-in app replaces it, which is how you point one at your own fork.

**Where the source can come from.** A repository can be:

- GitHub's short form: `owner/name`
- any git URL, public or private, on any server: `https://...`, `ssh://...` or
  `git@host:team/app.git` (GitHub, GitLab, Bitbucket, Azure DevOps, your own server)
- a folder on your machine: `~/code/shop-android`, read where it is, nothing cloned

or skip it: without a repository journey still researches and walks the app, and just
leaves out the coverage numbers. `journey analyze APP --source FOLDER` points one run at a
folder without changing `apps.toml`.

**Private repositories** are cloned with your own git sign-in (your SSH key, your git
credential helper, or `gh auth login`): if `git clone URL` works in your terminal, it works
for journey. journey never asks for, stores or passes on a password or token, git is never
left waiting at a password prompt, and a token written inside a URL is masked in every
message and folder name.

**Your source stays on your machine.** It is read locally to count screens and paths, and
nothing of it is sent to a model: research reads only public web pages (it may not fetch
a page from the hosts your repositories are on, and the quote check never opens one), and
the agent walking the app never sees the
screen map. The model sees the app's screens as the agent walks them, as a user would.
