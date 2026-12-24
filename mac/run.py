"""What the Mac app starts: Baseline's server, using only what's inside the app."""

import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here / "app"), str(here / "packages")]

from desktop.server import main  # noqa: E402  (found through the paths just added)

main()
