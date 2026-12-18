"""ONS data releases (P2 step 12): the releases published since the last digest, which of them are
headline releases, the bulletin each links to, and the main points behind the figures.

The release calendar has an API. Each release page has a JSON twin listing its bulletins, but
bulletins have none any more, so their main points are read from the HTML.

A failed request is logged and skipped; it never fails the run. A release whose page can't be read
links to its calendar page instead, and a bulletin that can't be read adds no main points.
"""

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from importlib.resources import files
from time import sleep

import yaml
from bs4 import BeautifulSoup

log = logging.getLogger("newsdesk")

CALENDAR_API = "https://api.beta.ons.gov.uk/v1/search/releases"
SITE = "https://www.ons.gov.uk"
TIMEOUT = 15  # seconds per request
CALENDAR_LIMIT = 100  # releases per calendar request: the ONS publishes about four a working day
SAME_SITE_SPACING = 1.0  # seconds between requests to www.ons.gov.uk, as for the news feeds
MAIN_POINTS_PER_BULLETIN = 8  # enough to reach the figures, which some bulletins put after caveats


@dataclass(frozen=True)
class DataRelease:
    uri: str  # its calendar page, e.g. /releases/consumerpriceinflationuknovember2026
    title: str
    summary: str  # the calendar's description of it
    published: datetime
    headline: str | None  # the headline release's series, if it is one
    link: str  # its bulletin, or its calendar page when it has none
    main_points: tuple[str, ...]  # headline releases only: from each of its bulletins, the linked one first


@dataclass(frozen=True)
class HeadlineRelease:
    series: str  # the release title before its last colon, e.g. "Consumer price inflation, UK"
    tag: str  # a word or two, for the In brief list
    bulletin: str | None = None  # the bulletin to link, where the release has several


def load_headline_releases(text: str | None = None) -> tuple[HeadlineRelease, ...]:
    """The headline releases in headline_releases.yaml, which ships inside the package."""
    text = text if text is not None else files("newsdesk").joinpath("headline_releases.yaml").read_text()
    return tuple(HeadlineRelease(entry["series"], entry["tag"], entry.get("bulletin")) for entry in yaml.safe_load(text))


class _Site:
    """GET requests to www.ons.gov.uk, a second apart."""

    def __init__(self, session, pause):
        self.session, self.pause, self.requested = session, pause, False

    def get(self, path: str):
        if self.requested:
            self.pause(SAME_SITE_SPACING)
        self.requested = True
        response = self.session.get(f"{SITE}{path}", timeout=TIMEOUT)
        response.raise_for_status()
        return response


def data_releases(session, since: datetime, now: datetime,
                  headlines: tuple[HeadlineRelease, ...] | None = None, pause=None) -> tuple[DataRelease, ...]:
    """The data releases published after `since` and up to `now`, oldest first, leaving out time
    series releases and cancelled ones."""
    headlines = headlines if headlines is not None else load_headline_releases()
    site = _Site(session, pause or sleep)
    by_series = {_series_key(headline.series): headline for headline in headlines}
    try:
        response = session.get(CALENDAR_API, params={
            "release-type": "type-published",
            "fromDate": (since - timedelta(days=1)).date().isoformat(),  # dates only; the window is applied below
            "toDate": now.date().isoformat(),
            "limit": CALENDAR_LIMIT,
            "sort": "release_date_asc",
        }, timeout=TIMEOUT)
        response.raise_for_status()
        calendar = response.json()["releases"]
    except Exception as error:  # any failure is logged, never raised
        log.warning("Couldn't read the ONS release calendar: %s", error)
        return ()
    releases = []
    for entry in calendar:
        description = entry["description"]
        published = datetime.fromisoformat(description["release_date"])
        if not since < published <= now or description.get("cancelled") or _is_time_series(description["title"]):
            continue
        title = description["title"].strip()
        headline = by_series.get(_series_key(_series(title)))
        bulletins = _bulletins(site, entry["uri"], title, headline)
        link = SITE + (bulletins[0] if bulletins else entry["uri"])
        main_points = tuple(point for uri in bulletins for point in _main_points(site, uri)) if headline else ()
        releases.append(DataRelease(entry["uri"], title, description.get("summary", "").strip(), published,
                                    headline.series if headline else None, link, main_points))
    return tuple(sorted(releases, key=lambda release: (release.published, release.title)))


def _bulletins(site: _Site, uri: str, title: str, headline: HeadlineRelease | None) -> list[str]:
    """The release's bulletins (or articles), from its page's JSON, the one to link first: the
    bulletin a headline release names, or else the release's own, whose title matches. A release
    page can list an older related article first."""
    try:
        documents = site.get(f"{uri}/data").json().get("related_documents") or []
    except Exception as error:
        log.warning("Couldn't read the ONS release page %s: %s", uri, error)
        return []
    named = _series_key(headline.bulletin) if headline and headline.bulletin else None
    own, series = _series_key(title), _series_key(_series(title))

    def preference(document) -> tuple[bool, ...]:
        key = _series_key(document["title"])
        return (_series_key(_series(document["title"])) != named, key != own,
                _series_key(_series(document["title"])) != series, "/bulletins/" not in document["uri"])

    return [document["uri"] for document in sorted(documents, key=preference)]


def _main_points(site: _Site, uri: str) -> list[str]:
    """A bulletin's main points, or its overview where it has none, as the labour market overview does."""
    try:
        soup = BeautifulSoup(site.get(uri).text, "html.parser")
    except Exception as error:
        log.warning("Couldn't read the ONS bulletin %s: %s", uri, error)
        return []
    if section := soup.find(id="main-points"):
        points = section.find_all("li")
    elif section := soup.find(id="overview"):
        points = section.find_all("p")
    else:
        return []
    return [" ".join(point.get_text(" ", strip=True).split()) for point in points][:MAIN_POINTS_PER_BULLETIN]


def _series(title: str) -> str:
    """The series a release belongs to: its title before the last colon."""
    return title.rsplit(":", 1)[0] if ":" in title else title


def _series_key(name: str) -> str:
    """A series name without case or punctuation, so "Retail Sales; Great Britain" matches
    "Retail sales, Great Britain"."""
    return " ".join(re.findall(r"[a-z0-9]+", name.lower()))


def _is_time_series(title: str) -> bool:
    """Most headline releases come with a separate time series release, which holds only the data."""
    return "time series" in title.lower()
