from collections import Counter
from datetime import date, timedelta
from html import escape
from html.parser import HTMLParser
from itertools import groupby, takewhile
import json
from pathlib import Path
import re
from urllib.parse import quote
from urllib.error import URLError
from urllib.request import Request, urlopen


USER = "aaronab810"
OUTPUT = Path(__file__).resolve().parents[1] / "profile-metrics"
PALETTE = ("#d8e2dc", "#a1dfad", "#59b96d", "#2d9850", "#1c713e")
LANGUAGE_COLORS = {
    "Jupyter Notebook": "#e58948",
    "Python": "#5b9cdc",
    "Scala": "#ed6a79",
    "Shell": "#8ccd66",
    "HiveQL": "#b7a2ed",
    "HTML": "#f2795c",
    "JavaScript": "#e8d253",
}
PULL_REQUEST_STATES = (("Open", "#3fb950"), ("Merged", "#a371f7"), ("Closed", "#f85149"))


def fetch(url):
    request = Request(url, headers={
        "User-Agent": "aaronab810-profile-metrics",
        "Cache-Control": "no-cache",
    })
    with urlopen(request, timeout=25) as response:
        return response.read().decode("utf-8")


def api(path):
    return json.loads(fetch(f"https://api.github.com{path}"))


class ContributionCalendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = {}
        self.counts = {}
        self.tooltip_target = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "td" and "data-date" in attrs and "data-level" in attrs:
            self.cells[attrs["id"]] = (date.fromisoformat(attrs["data-date"]), int(attrs["data-level"]))
        if tag == "tool-tip" and attrs.get("for", "").startswith("contribution-day-component-"):
            self.tooltip_target = attrs["for"]

    def handle_data(self, data):
        if self.tooltip_target:
            count = re.match(r"\s*(No|[\d,]+) contributions?\b", data)
            if count:
                value = count[1].replace(",", "")
                self.counts[self.tooltip_target] = 0 if value == "No" else int(value)

    def handle_endtag(self, tag):
        if tag == "tool-tip":
            self.tooltip_target = None


def public_calendar():
    page = fetch(f"https://github.com/users/{USER}/contributions")
    summary = re.search(r"([\d,]+)\s+contributions?\s+in the last year", page)
    calendar = ContributionCalendar()
    calendar.feed(page)
    days = {day: (level, calendar.counts.get(cell)) for cell, (day, level) in calendar.cells.items()}
    if not summary or len(days) < 360 or any(not 0 <= level < len(PALETTE) for level, _ in days.values()):
        raise ValueError("GitHub did not return a complete public contribution calendar")
    return int(summary[1].replace(",", "")), days


def paginated(path):
    for page in range(1, 11):
        items = api(f"{path}&per_page=100&page={page}")
        yield from items
        if len(items) < 100:
            return
    raise ValueError(f"Pagination exceeded the supported limit for {path}")


def authored_pull_requests():
    totals = []
    for state in ("", " is:merged"):
        query = quote(f"is:public is:pr author:{USER}{state}")
        try:
            result = api(f"/search/issues?q={query}&per_page=1")
        except (URLError, TimeoutError) as error:
            print(f"Public pull request search failed: {error}")
            return None
        if result["incomplete_results"]:
            print("Public pull request search returned incomplete results.")
            return None
        totals.append(result["total_count"])
    return tuple(totals)


def label(x, y, value, size=14, color="var(--muted)", weight="normal", anchor="start"):
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
        f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>'
    )


def box(x, y, width, height, color, radius=3):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{color}"/>'


def card(title, description, elements, width=424, height=320):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        'role="img" aria-labelledby="title desc">\n'
        f'<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>\n'
        '<style>:root{--fg:#f0f6fc;--muted:#a9b6c3;--accent:#79b8ff;--line:#303b48;--peak:#3fb950}'
        '@media(prefers-color-scheme:light){:root{--fg:#1f2328;--muted:#495563;'
        '--accent:#0969da;--line:#d1d9e0;--peak:#1a7f37}}</style>\n'
        '<g font-family="Segoe UI, Arial, sans-serif">\n' + "\n".join(elements) + "\n</g>\n</svg>\n"
    )


def section(y, title):
    return label(18, y, title, 18, "var(--accent)", "bold")


def rule(y):
    return box(18, y, 388, 1, "var(--line)", 0)


def meter(y, parts):
    parts = [(value, color) for value, color in parts if value]
    total = sum(value for value, _ in parts)
    offset = 0
    bars = []
    for value, color in parts:
        left = round(388 * offset / total)
        offset += value
        right = round(388 * offset / total)
        bars.append(box(18 + left, y, right - left, 8, color, 0))
    return (
        f'<clipPath id="meter-{y}"><rect x="18" y="{y}" width="388" height="8" rx="4"/></clipPath>'
        f'{box(18, y, 388, 8, "var(--line)", 4)}'
        f'<g clip-path="url(#meter-{y})">{"".join(bars)}</g>'
    )


def legend(x, y, name, color):
    return f'<circle cx="{x}" cy="{y - 4}" r="4" fill="{color}"/>' + label(x + 10, y, name, 14, "var(--fg)")


def calendar_tile(x, y, level):
    height = (0, 3, 6, 11, 16)[level]
    top = y - height
    tile = f'<path d="M{x:g} {top:g} l6 3 -7 4 -6 -3z" fill="{PALETTE[level]}"/>'
    if not height:
        return tile
    return (
        f'<path d="M{x + 6:g} {top + 3:g} l-7 4 v{height} l7 -4z" fill="#185e35"/>'
        f'<path d="M{x - 1:g} {top + 7:g} l-6 -3 v{height} l6 3z" fill="#27834a"/>'
        + tile
    )


def activity_card(total, days):
    active = sum(level > 0 for level, _ in days.values())
    newest = max(days)
    sunday = newest - timedelta(days=(newest.weekday() + 1) % 7)
    first = sunday - timedelta(weeks=25)
    activity = [days.get(first + timedelta(days=i), (0, None)) for i in range((newest - first).days + 1)]
    active_flags = [level > 0 for level, _ in activity]
    longest = max((sum(1 for _ in run) for active_day, run in groupby(active_flags) if active_day), default=0)
    # An empty day in progress does not end yesterday's streak.
    streak_end = len(active_flags) if active_flags[-1] else len(active_flags) - 1
    current = sum(takewhile(bool, reversed(active_flags[:streak_end])))
    elements = [
        section(29, "GitHub activity"), label(18, 51, "Past 12 months"),
        label(18, 82, f"{total:,}", 23, "var(--fg)", "bold"),
        label(86, 82, "Contributions", 15),
        label(229, 82, active, 23, "var(--fg)", "bold"),
        label(272, 82, "Active days", 15),
        rule(111), section(143, "Contribution calendar"),
        label(18, 162, "Last 26 weeks"),
        label(273, 200, current, 18, "var(--fg)", "bold"),
        label(273, 218, "Current streak (days)"),
        label(273, 243, longest, 18, "var(--fg)", "bold"),
        label(273, 261, "Longest streak (days)"),
    ]
    if all(count is not None for _, count in activity):
        elements.extend([
            label(273, 287, max(count for _, count in activity), 18, "var(--fg)", "bold"),
            label(273, 305, "Busiest day"),
        ])
    for week in range(26):
        for day in range(7):
            point = first + timedelta(weeks=week, days=day)
            if point <= newest:
                level, _ = days.get(point, (0, None))
                elements.append(calendar_tile(68 + week * 6.9 - day * 7.4, 188 + week * 3.1 + day * 4.4, level))
    return card("GitHub contribution activity", f"{total} contributions across {active} active days in the past year.", elements)


def week_label(start, end):
    beginning = f"{start:%b} {start.day}"
    if start == end:
        return beginning
    ending = str(end.day) if start.month == end.month else f"{end:%b} {end.day}"
    return f"{beginning}–{ending}"


def contribution_trend(days):
    latest = max(days)
    this_monday = latest - timedelta(days=latest.weekday())
    first_monday = this_monday - timedelta(weeks=11)
    counts = [
        days.get(first_monday + timedelta(days=offset), (0, None))[1]
        for offset in range((latest - first_monday).days + 1)
    ]
    if any(count is None for count in counts):
        return None

    current = sum(counts[-30:])
    previous = sum(counts[-60:-30])
    weekly = [sum(counts[7 * week:7 * (week + 1)]) for week in range(12)]
    peak_index = max(range(12), key=lambda index: (weekly[index], index))
    peak_total = weekly[peak_index]
    peak_start = first_monday + timedelta(weeks=peak_index)
    peak_dates = week_label(peak_start, min(latest, peak_start + timedelta(days=6)))
    peak_label = f"Peak · {peak_dates} · {peak_total:,}" if peak_total else "No contributions in this period"
    comparison = "↑" if current > previous else "↓" if current < previous else "→"
    elements = [
        box(18, 5, 812, 1, "var(--line)", 0),
        label(18, 36, "Contributions in the past 30 days", 16, "var(--accent)", "bold"),
        label(18, 94, f"{current:,}", 45, "var(--fg)", "bold"),
        label(18, 124, f"{comparison} {previous:,} in the previous 30 days", 17),
        box(307, 24, 1, 121, "var(--line)", 0),
        label(333, 36, "12-week contribution trend", 18, "var(--accent)", "bold"),
        label(830, 36, peak_label, 15, "var(--fg)", anchor="end"),
        box(333, 133, 497, 1, "var(--line)", 0),
        label(333, 154, f"{first_monday:%b} {first_monday.day}", 14),
        label(830, 154, "This week", 14, anchor="end"),
    ]
    for index, total in enumerate(weekly):
        x = 335 + 41 * index
        bar = max(2, round(77 * total / peak_total)) if peak_total else 2
        color = "var(--peak)" if total and index == peak_index else "var(--accent)" if total else "var(--line)"
        start = first_monday + timedelta(weeks=index)
        date_range = week_label(start, min(latest, start + timedelta(days=6)))
        elements.append(
            f'<g><title>{date_range} · {total:,} contributions</title>{box(x, 132 - bar, 29, bar, color, 3)}</g>'
        )
    description = (
        f"{current} contributions in the past 30 days and {previous} in the preceding 30 days. "
        f"The chart covers 12 weeks including the current partial week. {peak_label}."
    )
    return card("30-day comparison and 12-week contribution trend", description, elements, width=848, height=166)


def repository_card(repositories, projects, reviews, languages, authored):
    forks = sum(repo["fork"] for repo in repositories)
    shift = 21 if authored is not None else 0
    elements = [
        section(29, "Pull requests"),
        label(18, 51, "Across original public projects"),
        meter(65, [(reviews[state], color) for state, color in PULL_REQUEST_STATES]),
        label(18, 120, f"{len(projects)} original projects  ·  {forks} forks  ·  {len(repositories)} public repos", 14),
        rule(137 + shift), section(165 + shift, "Most used languages"),
        label(18, 188 + shift, "Share of code in original public projects"),
    ]
    if authored is not None:
        opened, merged = authored
        elements.append(label(18, 141, f"My public PRs  ·  {opened:,} authored  ·  {merged:,} merged", 14, "var(--fg)"))
    for i, (state, color) in enumerate(PULL_REQUEST_STATES):
        elements.append(legend(22 + 131 * i, 95, f"{reviews[state]} {state.lower()}", color))
    total = languages.total()
    shares = languages.most_common(6)
    if len(languages) > 6:
        shares = shares[:5] + [("Other", total - sum(count for _, count in shares[:5]))]
    entries = [(name, count, LANGUAGE_COLORS.get(name, "#91a4bb")) for name, count in shares]
    elements.append(meter(201 + shift, [(count, color) for _, count, color in entries]))
    if not entries:
        elements.append(label(18, 235 + shift, "No language bytes reported."))
    for i, (name, count, color) in enumerate(entries):
        x = 22 + 199 * (i % 2)
        y = 233 + shift + 22 * (i // 2)
        elements.extend([
            legend(x, y, name, color),
            label(x + 177, y, f"{count / total:.1%}", 12, anchor="end"),
        ])
    return card("Language and repository breakdown", "Pull requests and code language bytes from original public projects.", elements)


def main():
    total, days = public_calendar()
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "activity.svg").write_text(activity_card(total, days), encoding="utf-8", newline="\n")
    trend = contribution_trend(days)
    if trend is None:
        print("::warning::Keeping the previous contribution trend because GitHub omitted daily totals.")
    else:
        (OUTPUT / "trend.svg").write_text(trend, encoding="utf-8", newline="\n")

    repositories = [repo for repo in paginated(f"/users/{USER}/repos?type=owner") if not repo["private"]]
    projects = [repo for repo in repositories if not repo["fork"] and repo["name"].lower() != USER.lower()]
    languages = Counter()
    reviews = Counter()
    for repo in projects:
        path = f'/repos/{USER}/{quote(repo["name"], safe="")}'
        languages.update(api(f"{path}/languages"))
        for item in paginated(f"{path}/issues?state=all"):
            if "pull_request" not in item:
                continue
            if item["state"] == "open":
                reviews["Open"] += 1
            elif item["pull_request"].get("merged_at"):
                reviews["Merged"] += 1
            else:
                reviews["Closed"] += 1
    authored = authored_pull_requests()
    repository_path = OUTPUT / "languages.svg"
    if authored is None and repository_path.exists():
        print("Keeping the previous repository card until public pull request totals are available.")
        return
    svg = repository_card(repositories, projects, reviews, languages, authored)
    repository_path.write_text(svg, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
