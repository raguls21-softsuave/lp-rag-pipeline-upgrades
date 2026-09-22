"""
Makes the project root importable as top-level packages (`domain`,
`tools`, `llm`, ...) when pytest is run from anywhere. No src-layout /
packaging config needed for a course project.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
