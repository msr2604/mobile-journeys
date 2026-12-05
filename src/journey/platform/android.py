"""Android, as journey reads it: ids, system packages, dialogs, widget classes.

Its two UI toolkits are listed apart: XML Views and Jetpack Compose. One app often uses
both, and a screen does not say which drew it, so every rule of either holds on Android.
"""

from journey.platform.profile import PlatformProfile, Toolkit

# Android's own UI toolkit: layouts in XML, widgets as View classes.
VIEWS = Toolkit("Android Views")
# Jetpack Compose often wraps a card in an outer box that says it can be pressed, of the
# same size; the card inside is the real item.
COMPOSE = Toolkit("Jetpack Compose", same_size_wrapper=True)

ANDROID = PlatformProfile(
    name="android",
    label="Android",
    own_id_mark=":id/",                          # "org.wikipedia:id/search"
    id_prefix_end=":id/",
    shared_id_prefix="android:",                 # "android:id/button1": every dialog's yes
    system_ui=frozenset({"com.android.systemui"}),
    permission_packages=frozenset({"com.google.android.permissioncontroller",
                                   "com.android.permissioncontroller"}),
    dialog_ids=("parentPanel", "alertTitle", "buttonPanel", "design_bottom_sheet",
                "touch_outside"),
    has_back_button=True,
    back_action="the system back button.",
    scrollers=("ScrollView", "RecyclerView", "ListView", "GridView", "ViewPager"),
    # The words of Android widgets, and some that cross-platform toolkits use on Android
    # too. A word counts when it is the class name's last word, or is followed by one of
    # `kind_tails`: "Switch" and "SwitchCompat" are switches, "ViewSwitcher" and
    # "TableRow" are not a switch or a tab.
    roles=(
        ("checkbox", ("CheckBox", "Checkbox")),
        ("switch", ("Switch", "Toggle")),
        ("radio button", ("RadioButton",)),
        ("slider", ("SeekBar", "Slider")),
        ("tab", ("Tab",)),
        ("button", ("Button", "Fab", "Chip")),
        ("image", ("Image", "ImageView", "Icon")),
    ),
    edit_kinds=("EditText", "TextField", "SearchField", "TextArea"),
    kind_tails=("", "Compat", "Material", "View", "Item", "Cell"),
    content_kinds=("WebView",),
    layer_ids=frozenset({"design_bottom_sheet", "touch_outside", "parentPanel"}),
    drawer_kinds=("DrawerLayout",),
    drawer_panel_kinds=("NavigationView",),
    drawer_id_words=("drawer", "nav_view", "navigation_view"),
    underlined_fields=True,                      # a classic Android field draws one, inset
    touch_target=48,                             # Android's own guidance: 48 dp
    # dp across a Pixel-class phone: 1080 px at 420 dpi is 411.4 dp, called 412. Not 411:
    # a 48 dp control there is 126 px, which 411 would measure as 47.95, under 48.
    typical_width=412,
    toolkits=(VIEWS, COMPOSE),
    map_names=("Google Map",),                   # Google's map is a TextureView named so
    not_text_kinds=("ProgressBar", "SeekBar", "Image", "ImageView", "ImageButton"),
)
