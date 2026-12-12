"""Compatibility entry point for the shared taxonomy generator."""

import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    generator = Path(__file__).resolve().parents[2] / "ml-services/Scraper/scripts/export_taxonomy.py"
    raise SystemExit(subprocess.call([sys.executable, str(generator), *sys.argv[1:]]))
