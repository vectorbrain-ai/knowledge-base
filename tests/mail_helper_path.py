"""Puts the mail helper on `sys.path`. Import this before `vbkb_mail`."""

import sys
from pathlib import Path

HELPER = Path(__file__).resolve().parents[1] / "skills" / "vbkb-mail" / "assets" / "helper"

# The helper is part of a skill folder that gets synced: no `__pycache__` may appear there.
sys.dont_write_bytecode = True
if str(HELPER) not in sys.path:
    sys.path.insert(0, str(HELPER))
