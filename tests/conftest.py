import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("YAKUPC_HOME", tempfile.mkdtemp(prefix="yakupc-test-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
