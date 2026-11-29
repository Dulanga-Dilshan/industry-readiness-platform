"""Regenerate src/core/skills.py from the scraper's skill list.

Run:  uv run python scripts/export_skills.py /path/to/Scraper/src
"""

import sys
from pathlib import Path

if len(sys.argv) != 2:
    sys.exit(__doc__)
sys.path.insert(0, sys.argv[1])
from classifier.skills import _SKILLS  # noqa: E402

out = Path(__file__).resolve().parent.parent / "src" / "core" / "skills.py"
text = out.read_text()
head = text.split("SKILLS: tuple[str, ...] = (")[0]
tail = "_BY_LOWER" + text.split("_BY_LOWER", 1)[1]
names = "".join(f"    {s[0]!r},\n" for s in _SKILLS)
out.write_text(head + "SKILLS: tuple[str, ...] = (\n" + names + ")\n\n" + tail)
print(f"wrote {len(_SKILLS)} skills to {out}")
