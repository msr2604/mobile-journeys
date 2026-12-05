# source/react_native

The React Native reader: screens, paths, the start screen and each screen's own words,
read from the app's JavaScript and TypeScript. Code only, regex-level, nothing built or
run. One code base serves Android and iOS, so both read the same.

| Item | What |
|---|---|
| **Takes in** | a folder with the app's `.js`, `.jsx`, `.ts`, `.tsx` code and its English locale file |
| **Gives back** | React Native screens (`kind = "react_native"`), the paths between them, the start screen, the words only each screen draws, and notes on what it could not read |
| **Uses a model** | no |
| **Depends on** | `catalog.py`, `source/model.py`, `source/scan.py`, `source/code.py`, `source/lang/js.py`, `source/words.py` |

## What it reads

- **Screens** (`routes.py`): a route name tied to the component that draws it. React
  Navigation as elements (`<Stack.Screen name="Home" component={Home} />`,
  `getComponent`, a child function) and as objects (`createStackNavigator({ Home: Home })`,
  `screens: {...}`, any `Name: { screen: Component }` table, which an app's own
  navigation often keeps); react-native-navigation's `Navigation.registerComponent`; and an
  app's own `switch` over route names (`case 'Home': return <Home />`), counted only when
  some code opens that name. A route name is a string or a constant set once to one
  (`HOME`, `Routes.Home`, an enum member).
- **Which code a name means** (`modules.py`): a file's own top-level declaration, else
  what it imports, followed through `export ... from` and `export default`. Only the app's
  own files (`./x`, `../y`, with each extension, platform file and `index`) are followed;
  a package is not.
- **Paths**: a call in the code a screen runs (its component, the components it draws,
  the hooks and helpers it calls, other screens left out) that hands a route name on:
  `navigation.navigate('X')`, `push`, `replace`, `jumpTo`, an app's own `go('X')`, or an
  action or parameter (`dispatch({ type: 'NAV_GO', routeName: 'X' })`, `{ screen: 'X' }`,
  `routes: [{ name: 'X' }]`, react-native-navigation's `component: { name: 'X' }`). A
  navigator drawn inside a screen opens its screens from that one (every tab or drawer
  item; a stack's first screen). Calls in the code around the top navigator (a side menu,
  a header) count as paths from the start screen.
- **Start screen**: the route the app's state starts on (`DEFAULT_ROUTE = { routeName:
  'Home' }`, `initialState`), else the screen react-native-navigation's `setRoot` shows,
  else the top navigator's `initialRouteName` or its first screen.
- **Own words** (`texts.py`): text written in a text element (`<Text>Save</Text>`,
  `{'Save'}`), a title or label (`title:`, `headerTitle`, `placeholder`,
  `accessibilityLabel`, `Alert.alert`), and translation calls (`_('…')`, `t('key')`,
  `i18n.t('key')`) looked up in the English locale file (JSON, flat or nested, or `.po`);
  a key that is not there stands for itself, as gettext's English text does. Kept only when
  one screen alone draws them.

## What it cannot read

Said in the source map's notes, never guessed: a route name known only at run time (a
variable, a parameter), deep links, what a web view inside a screen shows, Expo Router's
file routes, and a screen drawn by a component that is not the app's own code. Modals and
dialogs are part of the screen that draws them. A command or event that navigates
somewhere else by name (`execute('openSettings')`) is not followed. Test files, mocks, type
declarations, bundles and web-only files are skipped.
