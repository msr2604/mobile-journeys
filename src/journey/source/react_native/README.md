# source/react_native

The React Native reader. Not written yet: `reader.py` is a `ToolkitReader` that counts no
screen and adds a note saying so, so a React Native app's source map is empty rather than
wrong.

| | |
|---|---|
| **Takes in** | a folder with the app's JavaScript or TypeScript |
| **Gives back** | today: no screens, no paths, one note |
| **Uses a model** | no |
| **Depends on** | `catalog.py`, `source/model.py` |

## What it would read

Code only, like the other readers, and heuristic in the same plain way:

- **Screens.** Each `<Stack.Screen name="..." component={X} />` (and `Tab.Screen`,
  `Drawer.Screen`), each entry of `createStackNavigator({...})` and similar, and each file
  under an Expo Router `app/` folder (`app/settings.tsx` is the route `/settings`).
- **Paths.** `navigation.navigate("Name")`, `navigation.push("Name")`,
  `router.push("/path")` and `<Link href="/path">` inside a screen's component, or in a
  function or component it uses, matched by name as the Compose and Flutter readers do.
- **Start screen.** The navigator's `initialRouteName`, else its first screen; for Expo
  Router, `app/index`.
- **Own words.** Android and iOS name no React Native screen (one activity, one view
  controller), so each screen would be told apart by its own words: the literals inside
  `<Text>` and the keys it reads through `t("key")` / `i18n.t("key")`, resolved in the
  app's default-language JSON.

What it cannot read (a route name built at run time, a navigator made in a loop) would go
in the source map's notes.
