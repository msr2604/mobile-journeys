"""journey: find a mobile app's user journeys, then walk them in the real app.

Three stages share one journey list (the *book*):

1. research: public information only, read from a user's point of view
2. source:   count the screens and paths in the app's source code (measurement only)
3. explore:  an AI agent walks each journey on a device and records screenshots

See docs/ARCHITECTURE.md for how the pieces fit.

Created by Mayuresh Raut. Copyright 2026 Mayuresh Raut, licensed under the Apache License
2.0 (see LICENSE and NOTICE).
"""

__version__ = "0.2.2"
