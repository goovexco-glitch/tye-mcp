"""Run a script (normally tye_mcp_server.py) with the socket guard installed in exit mode.

Usage: python -I tests/guarded_server.py <script> [args...]
-I (isolated mode) leaves the script folder off sys.path, so guard.py is loaded by its path.
"""

import importlib.util
import os
import runpy
import sys

sys.dont_write_bytecode = True
_here = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("tye_test_guard", os.path.join(_here, "guard.py"))
_guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_guard)
_guard.install(mode="exit")

_target = sys.argv[1]
sys.argv = [_target] + sys.argv[2:]
runpy.run_path(_target, run_name="__main__")
