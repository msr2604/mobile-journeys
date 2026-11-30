"""Which toolkit readers count an app's screens, by its framework (catalog.Framework).

Readers run in the order listed. The first one's start screen is the app's; a later
reader's start screen is reached from it (an Android activity hosting a Compose graph).
`native` is the platform's own toolkits together, as an app often mixes them.
"""

from collections.abc import Callable

from journey.catalog import Framework, Platform
from journey.source.android.readers import ComposeReader, ViewsReader
from journey.source.flutter.reader import FlutterReader
from journey.source.ios.readers import SwiftUIReader, UIKitReader
from journey.source.react_native.reader import ReactNativeReader
from journey.source.reader import ToolkitReader

Make = Callable[[], ToolkitReader]
_NATIVE: tuple[Make, ...] = (ViewsReader, ComposeReader, UIKitReader, SwiftUIReader)

READERS: dict[Framework, tuple[Make, ...]] = {
    Framework.NATIVE: _NATIVE,
    Framework.NATIVE_VIEWS: (ViewsReader,),
    Framework.NATIVE_COMPOSE: (ComposeReader,),
    Framework.UIKIT: (UIKitReader,),
    Framework.SWIFTUI: (SwiftUIReader,),
    # Compose Multiplatform draws with Compose on Android and next to UIKit / SwiftUI on iOS
    Framework.COMPOSE_MULTIPLATFORM: _NATIVE,
    Framework.FLUTTER: (FlutterReader,),
    Framework.REACT_NATIVE: (ReactNativeReader,),
}


def readers_for(framework: Framework, platform: Platform) -> list[ToolkitReader]:
    """Fresh readers for an app of `framework`, read for `platform`, in order."""
    made = [make() for make in READERS[framework]]
    return [r for r in made if r.platform in (None, platform)]
