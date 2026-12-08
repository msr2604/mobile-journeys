"""Reading the screen (UiAutomator XML) and driving adb, with a fake adb."""

from pathlib import Path
from typing import Any

import pytest
from journey_core.errors import ConfigError, DeviceError
from journey_core.screen import signature, structure
from journey_core.testing import PNG, FakePhone, FakeScreen, el
from journey_walker.device.android import Adb, AndroidDevice, appdata, pick_serial, uitree
from journey_walker.device.android import device as android
from journey_walker.device.android.device import escape_input
from journey_walker.device.android.reader import DumpReader, HelperReader
from journey_walker.device.android.settings import applied
from journey_walker.device.conditions import DARK, LARGE_TEXT, Condition, is_english

XML = """<?xml version='1.0' encoding='UTF-8'?>
<hierarchy rotation="0">
 <node class="android.widget.FrameLayout" package="org.demo" bounds="[0,0][1080,2400]">
  <node class="android.widget.LinearLayout" package="org.demo" clickable="true"
        resource-id="org.demo:id/row" bounds="[0,200][1080,400]">
   <node class="android.widget.TextView" text="Saved articles" package="org.demo"
         bounds="[40,240][600,300]"/>
   <node class="android.widget.TextView" text="12 items" package="org.demo"
         bounds="[40,310][600,360]"/>
  </node>
  <node class="android.widget.EditText" text="" content-desc="Search Wikipedia"
        package="org.demo" clickable="true" focused="true" bounds="[0,400][1080,520]"/>
  <node class="android.widget.ListView" package="org.demo" scrollable="true"
        bounds="[0,520][1080,1200]">
   <node class="android.widget.TextView" text="Dark" package="org.demo" clickable="false"
         bounds="[0,520][1080,640]"/>
  </node>
  <node class="android.view.View" package="org.demo" clickable="true"
        bounds="[100,1300][500,1420]"/>
  <node class="android.widget.TextView" text="Add to list" package="org.demo"
        bounds="[150,1330][450,1390]"/>
  <node class="android.widget.Button" text="Hidden" package="org.demo" clickable="true"
        bounds="[0,0][0,0]"/>
 </node>
</hierarchy>"""


def by_label(elements: list[Any], label: str) -> Any:
    return next(e for e in elements if e.label == label)


def test_a_row_takes_the_text_of_its_children() -> None:
    row = by_label(uitree.parse(XML), "Saved articles 12 items")
    assert row.clickable
    assert row.center == (540, 300)


def test_text_fields_lists_and_menu_items_are_understood() -> None:
    elements = uitree.parse(XML)
    field = by_label(elements, "Search Wikipedia")
    assert field.editable
    assert field.focused
    item = by_label(elements, "Dark")
    assert item.clickable                 # a ListView item works although it says it does not
    assert item.in_list


def test_a_compose_button_gets_the_label_drawn_inside_it() -> None:
    box = by_label(uitree.parse(XML), "Add to list")
    assert box.cls == "android.view.View"
    assert box.clickable


DRAWER = """<hierarchy rotation="0">
 <node class="android.widget.FrameLayout" package="org.demo" bounds="[0,0][1080,2400]">
  <node class="android.webkit.WebView" package="org.demo" bounds="[0,0][1080,2400]">
   <node class="android.widget.TextView" text="It orbits Earth" package="org.demo"
         bounds="[40,500][1000,560]"/>
   <node class="android.widget.TextView" text="every 29.5 days" package="org.demo"
         bounds="[40,820][1000,880]"/>
  </node>
  <node class="android.widget.FrameLayout" resource-id="org.demo:id/contents"
        package="org.demo" bounds="[300,0][1080,2400]">
   <node class="android.widget.LinearLayout" clickable="true" package="org.demo"
         bounds="[300,480][1080,600]">
    <node class="android.widget.TextView" text="Orbit" package="org.demo"
          bounds="[380,500][900,560]"/>
   </node>
   <node class="android.view.View" clickable="true" package="org.demo"
         bounds="[300,800][1080,900]"/>
  </node>
 </node>
</hierarchy>"""


def test_a_panels_rows_take_no_text_from_the_page_beneath_it() -> None:
    """A contents panel open over an article: the article's lines lie inside the rows'
    boxes, but on another layer. A row is named by its own text only, and a row with none
    stays nameless: the tool must not make up a name from the page underneath."""
    elements = uitree.parse(DRAWER)
    row = next(e for e in elements if e.clickable and e.cls.endswith("LinearLayout"))
    blank = next(e for e in elements if e.clickable and e.cls.endswith("View"))
    assert row.label == "Orbit"
    assert blank.label == ""


def test_an_empty_text_field_is_named_by_its_hint() -> None:
    """Flutter gives an empty field's hint apart from its text; it is what the field shows
    ("Search a product") and what a screen reader reads."""
    xml = ('<hierarchy><node class="android.widget.EditText" text="" hint="Search a product" '
           'package="org.demo" clickable="true" bounds="[0,200][1080,320]"/>'
           '<node class="android.widget.TextView" text="Hello" hint="ignored" '
           'package="org.demo" bounds="[0,400][1080,500]"/></hierarchy>')
    field, words = uitree.parse(xml)
    assert field.label == "Search a product"
    assert words.label == "Hello"


def test_zero_size_elements_are_not_actionable_and_bad_xml_is_empty() -> None:
    assert not by_label(uitree.parse(XML), "Hidden").actionable
    assert uitree.parse("<not-closed") == []


def test_the_fingerprint_changes_when_the_screen_does() -> None:
    same = signature(uitree.parse(XML))
    assert same == signature(uitree.parse(XML))
    assert same != signature(uitree.parse(XML.replace("Dark", "Light")))


class FakeAdb(Adb):
    def __init__(self, dump_fails: int = 0) -> None:
        self.exe, self.serial = "adb", ""
        self.calls: list[tuple[str, ...]] = []
        self.dump_fails = dump_fails

    def run(self, *args: str, timeout: float = 30) -> bytes:
        self.calls.append(args)
        joined = " ".join(args)
        if args[0] == "devices":
            return b"List of devices attached\nemulator-5554\tdevice\nR58M\tdevice\n"
        if "uiautomator dump" in joined:
            if self.dump_fails:
                self.dump_fails -= 1
                return b"ERROR: could not get idle state."
            return b"UI hierchary dumped to: /sdcard/journey_window.xml"
        if "cat /sdcard" in joined:
            return XML.encode()
        if "screencap" in joined:
            return PNG
        if "mCurrentFocus" in joined:
            return b"  mCurrentFocus=Window{abc u0 org.demo/org.demo.MainActivity}"
        if "wm size" in joined:
            return b"Physical size: 1080x2400"
        if "InputMethod" in joined:
            return (b"    touchable region=SkRegion((0,1463,1080,2400))\n"
                    b"    isOnScreen=true\n    isVisible=true")
        if "pm list packages" in joined:
            return b"package:org.demo\n"
        if "dumpsys package" in joined:
            return b"    versionName=2.7.1\n"
        return b""


def device(adb: FakeAdb) -> AndroidDevice:
    clock = iter(range(0, 100000, 5))
    return AndroidDevice(adb=adb, sleep=lambda s: None, clock=lambda: float(next(clock)),
                         reader=DumpReader(adb, lambda s: None))


class DenseAdb(FakeAdb):
    """A phone whose `wm density` says `out`."""

    def __init__(self, out: bytes) -> None:
        super().__init__()
        self.out = out

    def run(self, *args: str, timeout: float = 30) -> bytes:
        if " ".join(args) == "shell wm density":
            self.calls.append(args)
            return self.out
        return super().run(*args, timeout=timeout)


def test_the_screen_density_is_read_once_and_an_override_wins() -> None:
    adb = DenseAdb(b"Physical density: 420\n")
    phone = device(adb)
    assert phone.units_per_pixel() == 160 / 420            # dp per pixel
    assert phone.observe().units_per_pixel == 160 / 420     # every look carries it
    assert adb.calls.count(("shell", "wm", "density")) == 1
    overridden = device(DenseAdb(b"Physical density: 420\nOverride density: 480\n"))
    assert overridden.units_per_pixel() == 160 / 480        # what apps lay out with
    assert device(DenseAdb(b"")).observe().units_per_pixel is None    # cannot say: unknown


def test_only_an_emulator_is_picked_unless_a_phone_is_allowed() -> None:
    adb = FakeAdb()
    assert pick_serial(adb) == "emulator-5554"
    with pytest.raises(ConfigError):
        pick_serial(adb, allow_physical=True)          # two devices: ambiguous


def test_one_look_gives_the_screenshot_the_elements_and_who_is_in_front() -> None:
    obs = device(FakeAdb()).observe()
    assert obs.png == PNG
    assert obs.foreground == "org.demo"
    assert obs.size == (1080, 2400)
    assert obs.keyboard
    assert obs.keyboard_top == 1463           # where its keys begin: the guard needs it
    assert any(e.label == "Search Wikipedia" for e in obs.elements)


def test_a_failed_screen_dump_is_retried_never_reused() -> None:
    adb = FakeAdb(dump_fails=2)
    obs = device(adb).observe()
    assert obs.elements
    removed = [c for c in adb.calls if c[:3] == ("shell", "rm", "-f")]
    assert len(removed) == 3                  # the old file is deleted before every try


def test_an_animated_screen_still_gives_a_screenshot() -> None:
    obs = device(FakeAdb(dump_fails=99)).observe()
    assert obs.elements == ()
    assert obs.png == PNG


def test_typed_text_cannot_break_out_of_the_shell() -> None:
    assert escape_input("rock & roll; rm -rf $HOME") == "rock%s\\&%sroll\\;%srm%s-rf%s\\$HOME"


def test_a_field_is_cleared_with_key_events_every_android_knows() -> None:
    adb = FakeAdb()
    device(adb).clear_text(3)
    assert adb.calls[-1] == ("shell", "input", "keyevent", "123", "67", "67", "67")
    device(adb).clear_text(10_000)
    assert adb.calls[-1].count("67") == 500                     # bounded


def test_app_helpers() -> None:
    phone = device(FakeAdb())
    assert phone.installed("org.demo")
    assert not phone.installed("org.dem")              # the name itself, not its beginning
    assert phone.app_version("org.demo") == "2.7.1"
    assert phone.hide_keyboard()


def test_a_bad_screenshot_is_a_device_error() -> None:
    class NoShot(FakeAdb):
        def run(self, *args: str, timeout: float = 30) -> bytes:
            return b"" if "screencap" in " ".join(args) else super().run(*args, timeout=timeout)

    with pytest.raises(DeviceError):
        device(NoShot()).observe()


class FakeHelper:
    def __init__(self, answers: list[Any]) -> None:
        self.answers = answers
        self.stopped = False

    def dump_hierarchy(self, compressed: bool = False, max_depth: int = 50) -> str:
        self.depth = max_depth
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return str(answer)

    def stop_uiautomator(self) -> None:
        self.stopped = True


def helper_reader(adb: FakeAdb, *helpers: FakeHelper) -> tuple[HelperReader, list[str]]:
    connected: list[str] = []
    queue = list(helpers)

    def connect(serial: str) -> FakeHelper:
        connected.append(serial)
        return queue.pop(0)

    return HelperReader(adb, DumpReader(adb, lambda s: None), connect=connect), connected


def test_the_helper_reads_the_screen_without_a_dump() -> None:
    adb = FakeAdb()
    adb.serial = "emulator-5554"
    reader, connected = helper_reader(adb, FakeHelper([XML, XML]))
    assert reader.tree() == XML
    assert reader.tree() == XML
    assert connected == ["emulator-5554"]                 # one connection, kept open
    assert not any("uiautomator" in " ".join(c) for c in adb.calls)


def test_a_helper_that_died_is_reconnected_once() -> None:
    """Loading an emulator snapshot kills the helper; the next read brings it back."""
    adb = FakeAdb()
    reader, connected = helper_reader(adb, FakeHelper([RuntimeError("gone")]),
                                      FakeHelper([XML]))
    assert reader.tree() == XML
    assert len(connected) == 2
    assert reader.name == "uiautomator2 helper"


def test_a_helper_that_stays_dead_hands_over_to_the_plain_reader_for_good() -> None:
    adb = FakeAdb()
    reader, connected = helper_reader(adb, FakeHelper([RuntimeError("gone")]),
                                      FakeHelper([""]))    # an empty screen is a failure too
    assert reader.tree() == XML                            # read with uiautomator dump
    assert reader.name == "uiautomator dump"
    assert reader.tree() == XML
    assert len(connected) == 2                             # it does not keep trying


def test_closing_stops_the_helper_and_removes_its_files() -> None:
    adb = FakeAdb()
    helper = FakeHelper([XML])
    reader, _ = helper_reader(adb, helper)
    reader.tree()
    reader.close()
    assert helper.stopped
    assert ("shell", "rm", "-rf", "/data/local/tmp/u2.jar", "/data/local/tmp/u2") in adb.calls


def test_a_glance_skips_the_screenshot() -> None:
    adb = FakeAdb()
    glance = device(adb).observe(screenshot=False)
    assert glance.png == b""
    assert glance.elements
    assert not any("screencap" in " ".join(c) for c in adb.calls)


def test_only_the_window_in_front_is_kept_and_renumbered() -> None:
    """The fast reader returns every window: the keyboard and the status bar are dropped."""
    keyboard = '''<node class="android.widget.FrameLayout" package="com.keyboard"
        content-desc="Use voice typing" clickable="true" bounds="[0,1600][200,1800]"/>'''
    status = '''<node class="android.widget.TextView" package="com.android.systemui"
        text="10:19 PM" bounds="[0,0][200,60]"/>'''
    everything = XML.replace("</hierarchy>", keyboard + status + "</hierarchy>")
    elements = uitree.in_front(uitree.parse(everything), "org.demo")
    assert {e.package for e in elements} == {"org.demo"}
    assert [e.index for e in elements] == list(range(len(elements)))
    assert len(uitree.in_front(uitree.parse(everything), "")) == len(elements) + 2
    assert len(uitree.in_front(uitree.parse(everything), "org.other")) == len(elements) + 2


def test_the_kind_of_screen_ignores_its_texts() -> None:
    article = [el(0, "Moon", resource_id="org.app:id/title"), el(1, "Save")]
    other_article = [el(0, "Mars", resource_id="org.app:id/title"), el(1, "Save")]
    settings = [el(0, "Theme", resource_id="org.app:id/pref"), el(1, "Save")]
    assert structure(article) == structure(other_article)
    assert structure(article) != structure(settings)


def test_an_emulator_is_driven_by_one_walk_at_a_time(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(android, "CLAIMS", tmp_path / "devices")
    first, second = device(FakeAdb()), device(FakeAdb())
    first.claim()
    first.claim()                                        # already ours: nothing to do
    with pytest.raises(ConfigError, match="another journey process"):
        second.claim()
    first.close()                                        # the walk is over
    second.claim()
    second.close()


class LocaleAdb(FakeAdb):
    def __init__(self, props: dict[str, str], listed: str = "null") -> None:
        super().__init__()
        self.props, self.listed = props, listed

    def run(self, *args: str, timeout: float = 30) -> bytes:
        joined = " ".join(args)
        if "getprop" in joined:
            self.calls.append(args)
            return self.props.get(args[-1], "").encode() + b"\n"
        if "system_locales" in joined:
            self.calls.append(args)
            return self.listed.encode() + b"\n"
        return super().run(*args, timeout=timeout)


def test_the_phones_language_is_the_first_it_is_set_to_else_the_one_it_was_built_with() -> None:
    assert device(LocaleAdb({"persist.sys.locale": "en-US"}, "fr-FR,en-US")).phone_language() \
        == "fr-FR"
    assert device(LocaleAdb({"persist.sys.locale": "de-DE",
                             "ro.product.locale": "en-US"})).phone_language() == "de-DE"
    assert device(LocaleAdb({"ro.product.locale": "en-US"})).phone_language() == "en-US"
    assert device(LocaleAdb({})).phone_language() == ""


def test_english_is_told_by_the_language_not_the_region() -> None:
    assert all(is_english(t) for t in ("en", "en-US", "en_GB", "EN-in"))
    assert not any(is_english(t) for t in ("", "fr", "eng", "es-US", "ar-EG"))


PACKAGE_DUMP = """Packages:
  Package [org.demo] (5a1b2c):
    versionName=2.7.1
    install permissions:
      android.permission.INTERNET: granted=true
    User 0: ceDataInode=1234 installed=true
      gids=[3003]
      runtime permissions:
        android.permission.POST_NOTIFICATIONS: granted=true, flags=[ USER_SET ]
        android.permission.ACCESS_FINE_LOCATION: granted=false, flags=[ USER_SET ]
        android.permission.READ_PHONE_STATE: granted=true, flags=[ SYSTEM_FIXED|GRANTED_BY_DEFAULT ]
        android.permission.CAMERA: granted=true
      enabledComponents:
        org.demo.Other: granted=true
"""


class AppDataAdb(FakeAdb):
    """A phone that answers `dumpsys package` with runtime permissions, and `pm clear`."""

    def __init__(self, grant_fails: str = "") -> None:
        super().__init__()
        self.grant_fails = grant_fails

    def run(self, *args: str, timeout: float = 30) -> bytes:
        joined = " ".join(args)
        if joined.startswith("shell dumpsys package"):
            self.calls.append(args)
            return PACKAGE_DUMP.encode()
        if joined.startswith("shell pm clear"):
            self.calls.append(args)
            return b"Success\n"
        if joined.startswith("shell pm grant"):
            self.calls.append(args)
            if self.grant_fails and args[-1] == self.grant_fails:
                raise DeviceError("Operation not allowed")
            return b""
        return super().run(*args, timeout=timeout)


def test_the_runtime_permissions_granted_are_read_and_fixed_ones_left_out() -> None:
    phone = device(AppDataAdb())
    assert phone.granted_permissions("org.demo") == (
        "android.permission.POST_NOTIFICATIONS", "android.permission.CAMERA")
    assert appdata.parse_granted("nothing here") == ()


def test_clearing_an_apps_data_grants_its_permissions_again() -> None:
    adb = AppDataAdb()
    device(adb).clear_app_data("org.demo", ("android.permission.CAMERA",))
    assert ("shell", "pm", "clear", "org.demo") in adb.calls
    assert adb.calls[-1] == ("shell", "pm", "grant", "org.demo", "android.permission.CAMERA")
    with pytest.raises(DeviceError, match="could not be granted again"):
        device(AppDataAdb(grant_fails="android.permission.CAMERA")).clear_app_data(
            "org.demo", ("android.permission.CAMERA",))


def test_only_a_package_name_is_ever_cleared() -> None:
    adb = AppDataAdb()
    for bad in ("", "org.demo; rm -rf /", "demo", "org.demo com.other"):
        with pytest.raises(DeviceError):
            device(adb).clear_app_data(bad)
    assert not any("clear" in " ".join(call) for call in adb.calls)


# ---- what the guard needs from a look ------------------------------------------------------
def test_other_windows_over_the_app_are_kept_aside_for_the_guard() -> None:
    """A notification that slid in over the toolbar is not listed, but the look keeps it,
    so a touch there can be refused. The status bar and the keyboard count the same way."""
    banner = '''<node class="android.widget.Button" package="com.android.systemui"
        text="Archive" clickable="true" bounds="[700,120][1060,300]"/>
        <node class="android.widget.FrameLayout" package="com.android.systemui"
        bounds="[0,0][1080,2400]"/>'''
    everything = uitree.parse(XML.replace("</hierarchy>", banner + "</hierarchy>"))
    over = uitree.over(everything, "org.demo")
    assert [(e.package, e.label) for e in over] == [("com.android.systemui", "Archive")]
    assert uitree.over(everything, "") == []              # who is in front is not known
    assert uitree.over(everything, "org.other") == []     # then every element is listed

    class Notified(FakeAdb):
        def run(self, *args: str, timeout: float = 30) -> bytes:
            if "cat /sdcard" in " ".join(args):
                return XML.replace("</hierarchy>", banner + "</hierarchy>").encode()
            return super().run(*args, timeout=timeout)

    obs = device(Notified()).observe()
    assert [e.label for e in obs.overlays] == ["Archive"]
    assert all(e.package == "org.demo" for e in obs.elements)


def test_a_keyboard_that_cannot_be_read_counts_as_up() -> None:
    class Mute(FakeAdb):
        def run(self, *args: str, timeout: float = 30) -> bytes:
            if "InputMethod" in " ".join(args):
                raise DeviceError("adb shell dumpsys window InputMethod: no answer in 10 s")
            return super().run(*args, timeout=timeout)

    phone = device(Mute())
    obs = phone.observe()
    assert obs.keyboard                         # the guard keeps off the lower half
    assert obs.keyboard_top == 0
    assert not phone.keyboard_shown()           # but nothing is closed that is not known open


def test_the_helper_reads_deep_screens_whole() -> None:
    adb = FakeAdb()
    helper = FakeHelper([XML])
    reader, _ = helper_reader(adb, helper)
    reader.tree()
    assert helper.depth > 50                    # its own default would cut a deep tree


def test_the_accounts_on_the_phone_are_counted_by_kind_never_by_name() -> None:
    out = """User UserInfo{0:Owner:c13}:
  Accounts: 2
    Account {name=someone@gmail.com, type=com.google}
    Account {name=Someone, type=com.whatsapp}
  Active Sessions: 0
    Account {name=someone@gmail.com, type=com.google}
"""
    assert android.parse_accounts(out) == ("com.google", "com.whatsapp")
    assert android.parse_accounts("User UserInfo{0:Owner:c13}:\n  Accounts: 0\n") == ()
    assert android.parse_accounts("  Accounts: 1\n    something new\n") == ("unknown",)
    assert device(FakeAdb()).accounts() == ()


def test_a_second_ctrl_c_while_settings_are_put_back_still_puts_every_one_back() -> None:
    phone = FakePhone([FakeScreen("home", [])], start="home")
    phone.settings["system", "font_scale"] = "1.0"
    put = phone.put_setting
    interrupted = []

    def impatient(namespace: str, key: str, value: str) -> None:
        if not interrupted:                     # Ctrl-C again, during the first put-back
            interrupted.append(key)
            raise KeyboardInterrupt
        put(namespace, key, value)

    both = Condition("both", "large and dark", text_scale=LARGE_TEXT.text_scale,
                     theme=DARK.theme)

    def walk() -> None:
        with applied(phone, both):
            phone.put_setting = impatient       # type: ignore[method-assign]
            raise KeyboardInterrupt             # the first Ctrl-C

    with pytest.raises(KeyboardInterrupt):
        walk()
    assert interrupted == ["font_scale"]
    assert phone.get_setting("system", "font_scale") == "1.0"
    assert phone.night_mode() == "no"
