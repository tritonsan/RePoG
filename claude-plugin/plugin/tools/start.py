"""Run one helper: `python start.py <helper> [arguments...]`. Without a helper, only check this Python.

The shell scripts try one Python after another. An old one has to fail here,
before anything is read from standard input, so this file keeps to syntax that
old versions can parse, and its exit status tells scripts/python.sh to go on
to the next one. The helper runs as a module, which lets Python keep
its compiled form and start the next call sooner.
"""

import os
import sys

if sys.version_info < (3, 10):
    sys.exit(86)

if len(sys.argv) > 1:
    import runpy

    sys.path[0] = os.path.dirname(os.path.abspath(__file__))
    del sys.argv[0]
    runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
