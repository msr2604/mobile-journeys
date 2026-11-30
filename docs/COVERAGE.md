# Coverage: what the numbers mean

At the end of a run journey reports two fractions:

- **screens covered** = in-scope screens the explorer reached ÷ in-scope screens in the code
- **paths covered** = in-scope paths the explorer took ÷ in-scope paths in the code

This page says exactly what is counted, so the numbers can be trusted for what they are
and not for more.

## What a screen and a path are

Read from source, without building the app (`journey/source`):

| Platform | Screens | Paths |
|---|---|---|
| Android | activities declared in a manifest (also one whose base class comes from a library, said in a note); concrete `Fragment` / `DialogFragment` subclasses; Jetpack Compose navigation destinations (`composable<Route>`, `composable("route")`, `composable(Screen.Home.route)`) | a line in screen A's code that uses screen B as code (`B(`, `B.`, `B::`); `navigate(X)` or `navigate(X.route)` inside a Compose destination, or in a function it calls (a screen function, a wrapper handed the route, a launcher that puts the route in an Intent) |
| iOS | concrete `UIViewController` subclasses; SwiftUI views used as a screen (hosting root, `NavigationLink`, sheet, cover, destination) | a line in screen A's code that uses screen B as code |

Base classes, test code, build output and third-party folders are skipped. Every path keeps
the `file:line` of each place it was seen.

## What is in scope

journey never signs in, so anything behind an account is out of scope, and so is anything a
user cannot reach, or can reach only by a step the guard never takes. Four rules, each writing its reason next to the screen or path
(`source.json`), so a person can check any decision:

1. **Names.** A class name that says sign-in or account (`LoginActivity`) is *sign-in*; one
   that says developer or debug is *internal*; one that says paying or donating
   (`GooglePayActivity`, `CheckoutView`, `DonateDialog`) or names the page shown after a
   transaction went through (`EditSuccessActivity`, `ReceiptViewController`) is *behind a
   safety limit*: the guard never pays, donates or publishes, so no walk can open it.
   Names are read word by word on any platform, so `DisplayActivity` is not "pay", and a
   paywall or plans screen, which one can look at without paying, stays in scope.
2. **Signed-in checks in the code.** A path whose call site sits under a "signed in?"
   condition (or in the `else` of a "not signed in" check) is a sign-in path. A screen
   whose every way in is a sign-in path is a sign-in screen, and one whose every way in is
   past a safety limit (or needs sign-in) is behind a safety limit. Out-of-scope spreads: a path
   from or to an out-of-scope screen is out too. The app's start screen is never ruled out
   this way: launching the app gets there.
3. **Links.** A screen with no in-scope way in from the app's start is *unlinked* and left
   out ("when in doubt, leave it out"). A way in is a path, or a chain through helper
   classes that are not screens (adapters, routers). The rule is skipped, and the report
   says so, when the code graph is too thin to judge.

An app may add reviewed rules of its own in `catalog.toml` (`scope_rule`), each with a
stated reason. Wikipedia has six: five for features that need an account (notifications,
suggested edits, the watchlist and similar) and one for debugging screens.

## How reaching is measured

While the explorer runs, a referee reads which of the app's code screens are showing
(`dumpsys activity top`: the resumed activity and its visible, resumed fragments). Its
readings go to the step log only. The explorer's model never sees them, and never sees the
source map, so the measure cannot leak into the behaviour being measured.

- A screen is **reached** when the referee saw it showing at any step.
- A path A → B is **covered** when B came on screen right after an action taken while A was
  showing, or B appeared inside A (an activity and the fragment it hosts).

4. **What can be seen on the phone.** Android says which activity and which fragments are
   showing, not which Compose destination. A Compose destination that is otherwise in
   scope is *unseen*: it is counted in the source totals and left out of both fractions,
   because a walk that reaches it cannot be told from one that did not.

Screens the explorer reached that the source reader does not know are listed as "unknown",
not counted.

## What the numbers cannot tell you

- **The source reader is regex-level.** It over-counts (a reference that is not
  navigation) and under-counts (navigation built from strings, reflection or XML). Paths
  are the noisier of the two numbers.
- **Some code screens are not reachable in practice** (behind a server switch, a region, a
  date, an experiment). They stay in the denominator, so real coverage of what a user can
  reach is somewhat higher than the number shown.
- **Flutter and React Native apps** draw every screen inside one host screen. Their screens
  are not counted yet, and the referee cannot tell them apart; coverage is reported for
  native apps only.
- **Jetpack Compose screens** are counted from source but cannot be told apart on the
  phone, so they are left out of coverage (rule 4). For an app built mostly in Compose,
  coverage says little: read the screenshots instead.
- **iOS** is counted from source today; the explorer drives Android, so iOS coverage is not
  measured yet.
- **Coverage is not quality.** Reaching a screen says the agent got there, not that the
  journey through it was the one a user would take. The screenshot strips answer that.
