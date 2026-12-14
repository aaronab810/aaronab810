from collections import Counter
from datetime import date, timedelta
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import quote
from urllib.request import Request, urlopen


USER = "aaronab810"
OUTPUT = Path(__file__).resolve().parents[1] / "profile-metrics"
PALETTE = ("#25364a", "#2a5875", "#297da0", "#26a5c7", "#55cce8")
LANGUAGE_COLORS = {
    "Jupyter Notebook": "#e98d57",
    "Python": "#67a9e6",
    "Scala": "#f07c85",
    "Shell": "#8acb91",
    "HiveQL": "#c2a9ed",
}


def fetch(url):
    request = Request(url, headers={"User-Agent": "aaronab810-profile-metrics"})
    with urlopen(request, timeout=25) as response:
        return response.read().decode("utf-8")


def api(path):
    return json.loads(fetch(f"https://api.github.com{path}"))


class ContributionCalendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.levels = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "td" and "data-date" in attrs and "data-level" in attrs:
            self.levels[date.fromisoformat(attrs["data-date"])] = int(attrs["data-level"])


def public_calendar():
    page = fetch(f"https://github.com/users/{USER}/contributions")
    summary = re.search(r"([\d,]+)\s+contributions?\s+in the last year", page)
    calendar = ContributionCalendar()
    calendar.feed(page)
    if not summary or len(calendar.levels) < 360 or set(calendar.levels.values()) - set(range(5)):
        raise ValueError("GitHub did not return a complete public contribution calendar")
    return int(summary.group(1).replace(",", "")), calendar.levels


def public_repositories():
    repositories = []
    for page in range(1, 11):
        items = api(f"/users/{USER}/repos?type=owner&per_page=100&page={page}")
        repositories.extend(repo for repo in items if not repo["private"])
        if len(items) < 100:
            return repositories
    raise ValueError("Public repository pagination exceeded the supported limit")


def label(x, y, value, size=13, color="#a8bacd", weight="normal"):
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
        f'font-weight="{weight}">{escape(str(value))}</text>'
    )


def box(x, y, width, height, color, radius=3):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{color}"/>'


def card(title, description, elements):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="424" height="292" viewBox="0 0 424 292" '
        'role="img" aria-labelledby="title desc">\n'
        f'<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>\n'
        '<rect x=".5" y=".5" width="423" height="291" rx="10" fill="#101923" stroke="#344457"/>\n'
        '<g font-family="Segoe UI, Arial, sans-serif">\n' + "\n".join(elements) + "\n</g>\n</svg>\n"
    )


def number(x, value, caption):
    return [label(x, 76, f"{value:,}", 36, "#eff6fc", "bold"), label(x, 98, caption)]


def calendar_tile(x, y, level):
    height = level * 5
    top = y - height
    tile = f'<path d="M{x} {top} l10 -2 5 5 -10 2z" fill="{PALETTE[level]}"/>'
    if not height:
        return tile
    return (
        f'<path d="M{x + 5} {top + 5} l10 -2 v{height} l-10 2z" fill="#225977"/>'
        f'<path d="M{x} {top} l5 5 v{height} l-5 -5z" fill="#2d7f9b"/>'
        + tile
    )


def activity_card(total, levels):
    active = sum(level > 0 for level in levels.values())
    newest = max(levels)
    sunday = newest - timedelta(days=(newest.weekday() + 1) % 7)
    first = sunday - timedelta(weeks=25)
    elements = [label(22, 30, "Past year · GitHub activity", 15, "#7bd5ea", "bold")]
    elements += number(22, total, "Contributions") + number(220, active, "Active days")
    elements += [box(22, 116, 380, 1, "#344457", 0), label(22, 142, "Contribution calendar · last 26 weeks", 13)]
    for day in range(7):
        for week in range(26):
            point = first + timedelta(weeks=week, days=day)
            if point <= newest:
                elements.append(calendar_tile(32 + week * 12 + day * 6, 211 - week * 2 + day * 6, levels.get(point, 0)))
    elements.extend([label(273, 276, "Less", 11), label(379, 276, "More", 11)])
    elements.extend(box(302 + i * 14, 267, 10, 10, color, 2) for i, color in enumerate(PALETTE))
    return card("GitHub contribution activity", f"{total} contributions across {active} active days in the past year.", elements)


def repository_card(repositories, languages):
    elements = [label(22, 30, "Public repositories", 15, "#7bd5ea", "bold")]
    elements += number(22, len(repositories), "Repositories")
    elements += number(220, sum(repo["fork"] for repo in repositories), "Forks")
    elements += [box(22, 116, 380, 1, "#344457", 0), label(22, 142, "Language share · public repos excluding forks", 13)]
    total = languages.total()
    shares = languages.most_common(4)
    if len(languages) > 4:
        shares = shares[:3] + [("Other", total - sum(count for _, count in shares[:3]))]
    if not total:
        elements.append(label(22, 171, "No language bytes reported."))
    for i, (language, count) in enumerate(shares):
        y = 171 + i * 31
        share = count / total
        elements.extend([
            label(22, y, language, 13, "#eff6fc"),
            label(357, y, f"{share:.1%}", 12),
            box(22, y + 7, 380, 5, "#25364a"),
            box(22, y + 7, max(2, round(380 * share)), 5, LANGUAGE_COLORS.get(language, "#a3b5cb")),
        ])
    return card("Language and repository breakdown", "GitHub language bytes from public repositories excluding forks and this profile.", elements)


def main():
    total, levels = public_calendar()
    repositories = public_repositories()
    languages = Counter()
    for repo in repositories:
        if not repo["fork"] and repo["name"].lower() != USER.lower():
            languages.update(api(f'/repos/{USER}/{quote(repo["name"], safe="")}/languages'))
    cards = {
        "activity.svg": activity_card(total, levels),
        "languages.svg": repository_card(repositories, languages),
    }
    OUTPUT.mkdir(exist_ok=True)
    for name, svg in cards.items():
        (OUTPUT / name).write_text(svg, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
