"""The QC decision rules live in the engine package (partvision/qc.py) so the web/API and the CLI decide the same
way. This module IS that module (same object), kept so existing imports and patches keep working."""
import sys

from partvision import qc as _qc

sys.modules[__name__] = _qc
