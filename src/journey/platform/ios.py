"""iOS, as journey reads it: accessibility identifiers, the system's own apps, element
types.

Nothing walks an iOS app yet (iOS is counted from source only), so this profile is what
an iOS adapter will be read with, written from Apple's element types. Its two UI toolkits
are listed apart: UIKit and SwiftUI.
"""

from journey.platform.profile import PlatformProfile, Toolkit

UIKIT = Toolkit("UIKit")
SWIFTUI = Toolkit("SwiftUI")

IOS = PlatformProfile(
    name="ios",
    label="iOS",
    own_id_mark="",                              # an accessibility identifier is the app's
    id_prefix_end="",                            # own, and is written whole
    shared_id_prefix="",
    system_ui=frozenset({"com.apple.springboard"}),
    # a permission alert is drawn by SpringBoard: there, only "deny" is pressed
    permission_packages=frozenset({"com.apple.springboard"}),
    dialog_ids=(),                               # an alert is known by its type, not an id
    has_back_button=False,
    back_action=("go back one screen. iOS has no system back button: this uses the app's "
                 "own back control, top left, or the swipe from the left edge."),
    scrollers=("ScrollView", "Table", "CollectionView"),
    roles=(
        ("checkbox", ("CheckBox",)),
        ("switch", ("Switch", "Toggle")),
        ("radio button", ("RadioButton",)),
        ("slider", ("Slider", "Stepper")),
        ("tab", ("Tab",)),
        ("button", ("Button",)),
        ("image", ("Image", "Icon")),
    ),
    edit_kinds=("TextField", "SearchField", "TextView", "TextArea"),
    kind_tails=("", "Cell"),
    content_kinds=("WebView",),
    layer_ids=frozenset(),
    drawer_kinds=(),
    drawer_panel_kinds=(),
    drawer_id_words=(),
    underlined_fields=False,
    touch_target=44,                             # Apple's own minimum, in points
    typical_width=390,                           # points: a 6.1-inch iPhone
    toolkits=(UIKIT, SWIFTUI),
)
