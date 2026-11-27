"""The naming editor moved to dialogs in V1.8.18; use the current regression scenario."""
from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).with_name('browser_v1818.py')), run_name='__main__')
