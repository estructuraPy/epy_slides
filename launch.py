"""PyInstaller entry point: start the epy_slides GUI.

The installed application uses the gui-script instead.
"""

from epy_slides._design._widgets.app import main

raise SystemExit(main())
