"""Shared data model. Every scraper returns list[Job]."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit, urlunsplit


def text_value(value):
    return value if isinstance(value, str) and value.strip() else None


def source_id(value):
    if type(value) not in (int, str):
        return None
    text = str(value).strip()
    return text if text and len(text) <= 150 and not any(ord(char) < 32 for char in text) else None


def public_link(value, base="", hosts=()):
    if (not isinstance(value, str) or not value.strip() or len(value) > 1000
            or any(ord(c) <= 32 or c == "\\" for c in value.strip())):
        return None
    try:
        url = urlsplit(urljoin(base, value.strip()))
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None or url.password is not None
                or url.port not in (None, 443 if url.scheme == "https" else 80)
                or (hosts and url.hostname not in hosts)):
            return None
    except ValueError:
        return None
    return urlunsplit(url._replace(fragment=""))


class SourceCollectionError(Exception):
    """An adapter-controlled failure with a safe category and no request details."""


class SourceJobs(list):
    def __init__(self, jobs, *, issue="", invalid=0):
        super().__init__(jobs)
        self.issue = issue
        self.invalid = invalid


class SourceRecords(dict):
    """Adapter's existing dictionary result with collection diagnostics attached."""

    issue = ""
    invalid = 0


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_dt(value):
    """Turn '2026-10-08', '2026-06-23 16:48:41' or an ISO string into an
    aware UTC datetime. Naive values are assumed to be UTC. Returns None if
    the value is empty or cannot be parsed."""
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    try:
        return dt.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        return None


def posted_ago(dt, now=None):
    """'Today', '3 days ago', '2 weeks ago', '5 months ago'."""
    if dt is None:
        return None
    days = ((now or utcnow()) - dt).days
    if days < 1:
        return "Today"
    if days < 7:
        return f"{days} day{'s' if days > 1 else ''} ago"
    if days < 30:
        w = days // 7
        return f"{w} week{'s' if w > 1 else ''} ago"
    if days < 365:
        m = days // 30
        return f"{m} month{'s' if m > 1 else ''} ago"
    y = days // 365
    return f"{y} year{'s' if y > 1 else ''} ago"


@dataclass
class Job:
    source: str                      # "itpro" | "linkedin" | "rooster" | "rootcode"
    source_id: str
    title: str | None = None
    company: str | None = None
    location: str | None = None
    link: str | None = None
    description: str | None = None
    posted_at: datetime | None = None    # UTC, None if the source gives no date
    company_logo_url: str | None = None  # filled by scraper.logos, new jobs only
    scraped_at: datetime = field(default_factory=utcnow)

    @property
    def key(self) -> str:
        """Unique across sources, e.g. 'linkedin:4447346769'."""
        return f"{self.source}:{self.source_id}"

    @classmethod
    def from_dict(cls, source, d):
        """Build from the dict format used by the itpro / linkedin scrapers."""
        return cls(
            source=source,
            source_id=str(d["id"]),
            title=text_value(d.get("title")),
            company=text_value(d.get("company")),
            location=text_value(d.get("location")),
            link=public_link(d.get("link")),
            description=text_value(d.get("description")),
            posted_at=parse_dt(d.get("datetime")),
        )

    def to_dict(self):
        """The JSON shape used so far (fields A-Z) plus 'source'."""
        return {
            "company": self.company,
            "company_logo_url": self.company_logo_url,
            "datetime": self.posted_at.date().isoformat() if self.posted_at else None,
            "description": self.description,
            "id": self.source_id,
            "link": self.link,
            "location": self.location,
            "posted_ago": posted_ago(self.posted_at),
            "source": self.source,
            "title": self.title,
        }
