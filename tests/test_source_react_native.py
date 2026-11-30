"""Stage 2 for React Native: screens, paths, the start screen and each screen's own words
read from small made-up apps' JavaScript and TypeScript."""

import json
from pathlib import Path

import pytest

from journey.catalog import App, Framework, Platform
from journey.source import Scope, analyze
from journey.source.code import strip_comments
from journey.source.lang import js


def rn_app() -> App:
    return App(id="demo", name="Demo", kind="reference", framework=Framework.REACT_NATIVE,
               account="optional", android_package="com.example", ios_bundle="com.example",
               android_repo="x/y", ios_repo="x/y")


def write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


STACK_APP = {
    "src/App.tsx": """
import React from 'react';
import { NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import HomeScreen from './screens/Home';
import { DetailsScreen } from './screens/Details';
import Tabs from './Tabs';

const Stack = createNativeStackNavigator();

export default function App() {
  return (
    <NavigationContainer>
      <Stack.Navigator initialRouteName="Home">
        <Stack.Screen name="Details" component={DetailsScreen} options={{ title: 'Details' }} />
        <Stack.Screen name="Home" component={HomeScreen} />
        <Stack.Screen name="More" component={Tabs} />
        <Stack.Screen name="Lazy" getComponent={() => require('./screens/Lazy').default} />
      </Stack.Navigator>
    </NavigationContainer>
  );
}
""",
    "src/screens/Home.tsx": """
import { openDetails } from '../helpers/open';

const HomeScreen = ({ navigation }) => {
  return (
    <View>
      <Text>Welcome to the demo</Text>
      <Button title="Show details" onPress={() => openDetails(navigation)} />
      <Button title="More things" onPress={() => navigation.navigate('More')} />
    </View>
  );
};

export default HomeScreen;
""",
    "src/helpers/open.ts": """
export function openDetails(navigation) {
  navigation.push('Details', { id: 1 });
}
""",
    "src/screens/Details.tsx": """
export const DetailsScreen = ({ navigation, route }) => (
  <View>
    <Text>{'Everything about it'}</Text>
    <Text>Shared words</Text>
    <Button title="Next" onPress={() => navigation.navigate(route.params.next)} />
  </View>
);
""",
    "src/screens/Lazy.tsx": """
export default function Lazy() {
  return <Text>Loaded when asked</Text>;
}
""",
    "src/Tabs.tsx": """
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import Feed from './screens/Feed';
import Inbox from './screens/Inbox';

const Tab = createBottomTabNavigator();

export default function Tabs() {
  return (
    <Tab.Navigator>
      <Tab.Screen name="Feed" component={Feed} />
      <Tab.Screen name="Inbox" component={Inbox} />
    </Tab.Navigator>
  );
}
""",
    "src/screens/Feed.tsx": "export default () => <Text>Latest posts</Text>;\n",
    "src/screens/Inbox.tsx": """
export default () => (
  <View>
    <Text>Your messages</Text>
    <Text>Shared words</Text>
  </View>
);
""",
    "src/screens/Home.test.tsx": "navigation.navigate('Nowhere');\n",
}


@pytest.fixture
def stack_app(tmp_path: Path) -> Path:
    return write(tmp_path, STACK_APP)


def test_react_navigation_screens_are_the_names_of_stack_and_tab_screens(stack_app: Path) -> None:
    source = analyze(rn_app(), Platform.ANDROID, stack_app)
    screens = {s.name: s for s in source.screens}
    assert set(screens) == {"Home", "Details", "More", "Lazy", "Feed", "Inbox"}
    assert screens["Home"].file == "src/screens/Home.tsx"
    assert screens["Lazy"].file == "src/screens/Lazy.tsx"
    assert {s.kind for s in source.screens} == {"react_native"}


def test_the_initial_route_is_the_start_screen(stack_app: Path) -> None:
    assert analyze(rn_app(), Platform.IOS, stack_app).start == "Home"


def test_a_navigate_call_in_a_screen_or_a_helper_it_calls_is_a_path(stack_app: Path) -> None:
    source = analyze(rn_app(), Platform.ANDROID, stack_app)
    paths = {(p.src, p.dst): p.sites for p in source.paths}
    assert paths[("Home", "Details")] == ["src/helpers/open.ts:3"]     # through the helper
    assert ("Home", "More") in paths
    # a tab navigator drawn by a screen opens all its tabs from that screen
    assert {("More", "Feed"), ("More", "Inbox")} <= set(paths)
    assert not any(dst == "Nowhere" for _, dst in paths)               # test code is skipped


def test_a_route_named_at_run_time_is_not_a_path_and_is_said_so(stack_app: Path) -> None:
    source = analyze(rn_app(), Platform.ANDROID, stack_app)
    assert not any(p.src == "Details" for p in source.paths)
    assert any("name their route at run time" in n for n in source.notes)
    assert {s.name for s in source.screens if s.scope is Scope.UNLINKED} == {"Lazy"}


def test_a_screens_own_words_are_the_text_it_alone_draws(stack_app: Path) -> None:
    source = analyze(rn_app(), Platform.ANDROID, stack_app)
    texts = {s.name: s.texts for s in source.screens}
    assert texts["Home"] == ["More things", "Show details", "Welcome to the demo"]
    assert texts["Details"] == ["Everything about it", "Next"]   # not "Shared words": two draw it
    assert texts["Inbox"] == ["Your messages"]


ROUTE_TABLE_APP = {
    "root.tsx": """
import NotesScreen from './screens/Notes';
import ConfigScreen from './screens/Config';
import SideMenu from './SideMenu';
const { AboutScreen } = require('./screens/About.js');

class AppComponent extends React.Component {
  render() {
    const screens = {
      Notes: { screen: NotesScreen },
      Config: { screen: ConfigScreen },
      About: { screen: AboutScreen },
    };
    return <View><SideMenu /><AppNav screens={screens} /></View>;
  }
}
""",
    "SideMenu.tsx": """
import NavService from '@app/lib/NavService';

export default function SideMenu() {
  return <Button onPress={() => NavService.go('Config')} title={_('Settings')} />;
}
""",
    "state.ts": """
export const DEFAULT_ROUTE = { type: 'NAV_GO', routeName: 'Notes' };
""",
    "screens/Notes.tsx": """
class NotesComponent extends React.Component {
  render() {
    return <Text>{_('Your notes')}</Text>;
  }
}
export default connect(mapStateToProps)(NotesComponent);
""",
    "screens/Config.tsx": """
const ConfigScreen = (props) => {
  const about = () => props.dispatch({ type: 'NAV_GO', routeName: 'About' });
  return <Button title={_('settings.sync')} onPress={about} />;
};
export default ConfigScreen;
""",
    "screens/About.ts": """
export const AboutScreen = () => <Text>{_('About %s', name)}</Text>;
""",
    "locales/en.json": json.dumps({"settings": {"sync": "Synchronisation"}}),
}


def test_an_apps_own_route_table_and_nav_go_dispatches_are_read(tmp_path: Path) -> None:
    source = analyze(rn_app(), Platform.ANDROID, write(tmp_path, ROUTE_TABLE_APP))
    assert {s.name for s in source.screens} == {"Notes", "Config", "About"}
    assert source.start == "Notes"                           # the app's default route
    paths = {(p.src, p.dst): p.sites for p in source.paths}
    assert paths[("Config", "About")] == ["screens/Config.tsx:3"]
    # the side menu drawn around the navigator opens its screens from the start screen
    assert paths[("Notes", "Config")] == ["SideMenu.tsx:5"]
    assert any("around the top navigator" in n for n in source.notes)


def test_translated_words_are_looked_up_in_the_english_locale_file(tmp_path: Path) -> None:
    source = analyze(rn_app(), Platform.ANDROID, write(tmp_path, ROUTE_TABLE_APP))
    texts = {s.name: s.texts for s in source.screens}
    assert texts["Config"] == ["Synchronisation"]           # a key, through en.json
    assert texts["Notes"] == ["Your notes"]                 # gettext: the key is the English
    assert texts["About"] == []                             # a placeholder says nothing


def test_a_switch_case_is_a_screen_only_when_the_code_opens_its_name(tmp_path: Path) -> None:
    files = {
        "Router.tsx": """
import { HOME, SETTINGS } from './names';
export const DEFAULT_STATE = { routeName: HOME };
export function Screen({ route }) {
  switch (route) {
    case HOME: return <Home />;
    case SETTINGS: return <Settings />;
    case 'warning': return <Icon />;
  }
}
const Home = () => <Button title="Open settings" onPress={() => go(SETTINGS)} />;
const Settings = () => <Text>Settings page</Text>;
const Icon = () => <Text>Careful</Text>;
""",
        "names.ts": "export const HOME = 'home';\nexport const SETTINGS = 'settings';\n",
    }
    source = analyze(rn_app(), Platform.ANDROID, write(tmp_path, files))
    assert {s.name for s in source.screens} == {"home", "settings"}
    assert source.start == "home"
    assert [(p.src, p.dst) for p in source.paths] == [("home", "settings")]


def test_route_constants_and_react_native_navigation_are_read(tmp_path: Path) -> None:
    files = {
        "index.js": """
import { Navigation } from 'react-native-navigation';
import Home from './Home';
import Profile from './Profile';
import { Screens } from './Screens';

Navigation.registerComponent(Screens.Home, () => Home);
Navigation.registerComponent(Screens.Profile, () => Profile);
Navigation.events().registerAppLaunchedListener(() => {
  Navigation.setRoot({ root: { stack: { children: [{ component: { name: Screens.Home } }] } } });
});
""",
        "Screens.ts": "export enum Screens {\n  Home = 'app.Home',\n  Profile = 'app.Profile'\n}\n",
        "Home.js": """
export default function Home(props) {
  const open = () => Navigation.push(props.componentId, { component: { name: Screens.Profile } });
  return <Button title="See profile" onPress={open} />;
}
""",
        "Profile.js": "export default function Profile() { return <Text>About you</Text>; }\n",
    }
    source = analyze(rn_app(), Platform.IOS, write(tmp_path, files))
    assert {s.name for s in source.screens} == {"app.Home", "app.Profile"}
    assert source.start == "app.Home"
    assert [(p.src, p.dst) for p in source.paths] == [("app.Home", "app.Profile")]


def test_object_navigators_with_an_initial_route_are_read(tmp_path: Path) -> None:
    files = {"App.js": """
import { createStackNavigator } from 'react-navigation-stack';
const Main = createStackNavigator({
  List: ListScreen,
  Item: { screen: ItemScreen },
}, { initialRouteName: 'Item' });
function ListScreen({ navigation }) {
  return <Button title="Open" onPress={() => navigation.navigate({ name: 'Item' })} />;
}
function ItemScreen() { return <Text>One item</Text>; }
"""}
    source = analyze(rn_app(), Platform.ANDROID, write(tmp_path, files))
    assert {s.name for s in source.screens} == {"List", "Item"}
    assert source.start == "Item"
    assert [(p.src, p.dst) for p in source.paths] == [("List", "Item")]


def test_an_app_with_no_screens_says_so(tmp_path: Path) -> None:
    source = analyze(rn_app(), Platform.ANDROID, write(tmp_path, {"index.js": "run();\n"}))
    assert source.screens == []
    assert any("no react-native screen found" in n for n in source.notes)


def test_js_declarations_imports_and_exports_are_read() -> None:
    text = strip_comments("""
import Big, { a as b, c } from './x';
import * as all from '../y';
import type { T } from './t';
const { d, e: f } = require('./z');
export const g = () => { const inner = 1; return '{'; };
export default function Main() { return null; }
function helper(x) {
  return x;
}
export { helper as aid };
export * from './more';
export { h } from './h';
""")
    names = [s.name for s in js.declarations(js.mask_strings(text))]
    assert names == ["g", "Main", "helper"]
    assert {(i.local, i.module, i.imported) for i in js.imports(text)} == {
        ("Big", "./x", "default"), ("b", "./x", "a"), ("c", "./x", "c"),
        ("all", "../y", "*"), ("d", "./z", "d"), ("f", "./z", "e")}
    out = js.exports(text)
    assert out.own == {"g": "g", "default": "Main", "aid": "helper"}
    assert (out.passed, out.whole) == ({"h": ("./h", "h")}, ["./more"])
