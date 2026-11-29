import logging
import sys


def setup_logging(level: str = "INFO") -> None:
    """Plain stdout logging. Never log secrets or chat text; hash user ids if logged."""
    root = logging.getLogger()
    if any(getattr(h, "_readiness", False) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler._readiness = True  # type: ignore[attr-defined]
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root.addHandler(handler)
    root.setLevel(level)
