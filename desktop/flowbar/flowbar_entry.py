"""PyInstaller entry point of the Flow Bar (talky-flowbar.exe / talky-flowbar)."""
import os
import flowbar.__main__ as m

os._exit(m.main())
