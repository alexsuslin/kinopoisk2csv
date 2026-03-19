from __future__ import annotations

import argparse
import csv
import html
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select

CSV_HEADERS = [
    "LetterboxdURI",
    "tmdbID",
    "imdbID",
    "KinopoiskId",
    "Title",
    "Year",
    "Directors",
    "WatchedDate",
    "Rating",
    "Rating10",
    "Tags",
    "Review",
]

TITLE_YEAR_RE = re.compile(
    r"^(?P<title>.+?)\s+\((?:(?P<series>(?:мини-)?сериал),\s+)?(?P<year>\d{4})(?:\s+[–-]\s+(?:\d{4}|\.{3}))?\)$",
    re.IGNORECASE,
)
KINOPOISK_ID_RE = re.compile(r"/film/(?P<id>\d+)/")
USER_ID_RE = re.compile(r"/user/(?P<user_id>\d+)/votes/?")
DATE_RE = re.compile(r"^(?P<day>\d{2})\.(?P<month>\d{2})\.(?P<year>\d{4})")
NAME_ENG_RE = re.compile(
    r'<div[^>]+class=["\'][^"\']*nameEng[^"\']*["\'][^>]*>(?P<text>.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
DATE_BLOCK_RE = re.compile(
    r'<div[^>]+class=["\'][^"\']*date[^"\']*["\'][^>]*>(?P<text>.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
VOTE_BLOCK_RE = re.compile(
    r'<div[^>]+class=["\'][^"\']*(?:myVote|userVote|vote)[^"\']*["\'][^>]*>(?P<text>.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
FILM_LINK_RE = re.compile(
    r'<(?:div|a)[^>]+class=["\'][^"\']*(?:nameRus|name)[^"\']*["\'][^>]*>.*?<a[^>]+href=["\'](?P<href>/film/\d+/)["\'][^>]*>(?P<text>.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
FILM_LINK_FALLBACK_RE = re.compile(
    r'<a[^>]+href=["\'](?P<href>/film/\d+/)["\'][^>]*>(?P<text>.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)


@dataclass
class VoteRecord:
    kinopoisk_id: str
    title: str
    year: str
    rating10: str
    watched_date: str


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def get_text(self) -> str:
        return " ".join(part.strip() for part in self.parts if part.strip())


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    runtime_dir = resolve_runtime_dir(args.profile_dir)
    os.environ.setdefault("SE_CACHE_PATH", str(runtime_dir / "selenium-cache"))

    driver = None
    try:
        driver = build_driver(runtime_dir)
        output_path = resolve_output_path(args.output, args.votes_url)
        run_export(driver, args.votes_url, output_path, args.login_timeout)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    except Exception as exc:  # pragma: no cover
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        if driver is not None:
            try:
                driver.quit()
            except WebDriverException:
                pass
        if not args.profile_dir:
            cleanup_runtime_dir(runtime_dir)

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export a Kinopoisk votes page into a Letterboxd-friendly CSV."
    )
    parser.add_argument("--votes-url", required=True, help="Kinopoisk votes URL.")
    parser.add_argument("--output", help="Optional output CSV path.")
    parser.add_argument(
        "--profile-dir",
        help="Optional Chrome profile directory. If omitted, a temporary clean profile is used.",
    )
    parser.add_argument(
        "--login-timeout",
        type=int,
        default=900,
        help="Seconds to wait for manual Kinopoisk login before failing. Default: 900.",
    )
    return parser


def resolve_runtime_dir(profile_dir: str | None) -> Path:
    if profile_dir:
        runtime_dir = Path(profile_dir).resolve()
        runtime_dir.mkdir(parents=True, exist_ok=True)
        return runtime_dir

    runtime_dir = Path.cwd() / ".runtime-chrome"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    return runtime_dir


def cleanup_runtime_dir(runtime_dir: Path) -> None:
    if runtime_dir.name == ".runtime-chrome" and runtime_dir.exists():
        shutil.rmtree(runtime_dir, ignore_errors=True)


def resolve_output_path(output: str | None, votes_url: str) -> Path:
    if output:
        return Path(output).resolve()

    user_id = extract_user_id(votes_url)
    stamp = datetime.now().strftime("%Y%m%d")
    return Path.cwd() / f"kinopoisk-{user_id}-{stamp}.csv"


def extract_user_id(votes_url: str) -> str:
    match = USER_ID_RE.search(votes_url)
    if not match:
        raise ValueError(f"Could not determine user id from URL: {votes_url}")
    return match.group("user_id")


def build_driver(profile_dir: Path) -> webdriver.Chrome:
    options = Options()
    options.add_argument(f"--user-data-dir={profile_dir}")
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    return webdriver.Chrome(options=options)


def run_export(
    driver: webdriver.Chrome, votes_url: str, output_path: Path, login_timeout: int
) -> None:
    print(f"Opening votes page: {votes_url}")
    driver.get(votes_url)
    wait_for_votes_page(driver, login_timeout)
    maximize_items_per_page(driver)

    records, stats = scrape_votes(driver)
    print(
        "Votes scraping complete. "
        f"Collected {len(records)} unique items, "
        f"duplicates skipped: {stats['duplicates']}, "
        f"series filtered from votes page: {stats['series_skipped']}."
    )

    rows = build_csv_rows(records)
    write_csv(output_path, rows)

    print(f"CSV written: {output_path}")
    print(
        "Summary: "
        f"exported={len(rows)}, duplicates={stats['duplicates']}, "
        f"series_skipped={stats['series_skipped']}."
    )


def wait_for_votes_page(driver: webdriver.Chrome, login_timeout: int) -> None:
    print("Log in to Kinopoisk in the opened Chrome window.")
    print("Waiting for the votes list to appear...")
    deadline = time.time() + login_timeout
    while time.time() < deadline:
        try:
            if "/votes" in driver.current_url and select_vote_items(driver):
                time.sleep(1)
                return
        except WebDriverException:
            pass
        time.sleep(1)
    raise TimeoutError("Timed out waiting for Kinopoisk login to complete.")


def maximize_items_per_page(driver: webdriver.Chrome) -> None:
    try:
        select_el = driver.find_element(By.CSS_SELECTOR, "select.navigator_per_page")
    except NoSuchElementException:
        return

    try:
        select = Select(select_el)
        if select.options:
            select.select_by_value(select.options[-1].get_attribute("value"))
            time.sleep(2)
    except Exception:
        return


def scrape_votes(driver: webdriver.Chrome) -> tuple[list[VoteRecord], dict[str, int]]:
    records: dict[str, VoteRecord] = {}
    duplicates = 0
    series_skipped = 0
    page_number = 1

    while True:
        items = select_vote_items(driver)
        print(f"Scraping votes page {page_number}: found {len(items)} items.")

        for item in items:
            item_html = item.get_attribute("outerHTML")
            record = parse_vote_item_html(item_html)
            if record is None:
                continue
            if is_obvious_series_html(item_html):
                series_skipped += 1
                continue
            if record.kinopoisk_id in records:
                duplicates += 1
                continue
            records[record.kinopoisk_id] = record

        if not click_next_page(driver):
            break
        page_number += 1

    return list(records.values()), {
        "duplicates": duplicates,
        "series_skipped": series_skipped,
    }


def select_vote_items(driver: webdriver.Chrome):
    selectors = [".profileFilmsList .item", "#itemList .item", ".item"]
    for selector in selectors:
        candidates = driver.find_elements(By.CSS_SELECTOR, selector)
        filtered = []
        for candidate in candidates:
            try:
                candidate.find_element(By.CSS_SELECTOR, "a[href*='/film/']")
            except NoSuchElementException:
                continue
            filtered.append(candidate)
        if filtered:
            return filtered
    return []


def parse_vote_item_html(item_html: str) -> VoteRecord | None:
    title_link = FILM_LINK_RE.search(item_html) or FILM_LINK_FALLBACK_RE.search(item_html)
    if title_link is None:
        return None

    href = html.unescape(title_link.group("href"))
    match = KINOPOISK_ID_RE.search(href)
    if match is None:
        return None

    raw_title = clean_html_text(title_link.group("text"))
    parsed_title, year = split_title_and_year(raw_title)
    title = extract_preferred_title_html(item_html) or parsed_title
    rating10 = extract_rating10_html(item_html)
    date_match = DATE_BLOCK_RE.search(item_html)
    watched_date = normalize_date(clean_html_text(date_match.group("text")) if date_match else "")

    return VoteRecord(
        kinopoisk_id=match.group("id"),
        title=title,
        year=year,
        rating10=rating10,
        watched_date=watched_date,
    )


def extract_preferred_title_html(item_html: str) -> str:
    eng = NAME_ENG_RE.search(item_html)
    if eng:
        title = clean_html_text(eng.group("text"))
        if title:
            return title

    rus = FILM_LINK_RE.search(item_html) or FILM_LINK_FALLBACK_RE.search(item_html)
    if rus:
        title, _ = split_title_and_year(clean_html_text(rus.group("text")))
        return title

    return ""


def split_title_and_year(raw_title: str) -> tuple[str, str]:
    match = TITLE_YEAR_RE.match(raw_title)
    if not match:
        return raw_title.strip(), ""
    return match.group("title").strip(), match.group("year")


def extract_rating10_html(item_html: str) -> str:
    for candidate in VOTE_BLOCK_RE.finditer(item_html):
        match = re.search(r"\b10\b|\b[1-9]\b", clean_html_text(candidate.group("text")))
        if match:
            return match.group(0)
    return ""


def normalize_date(raw_date: str) -> str:
    match = DATE_RE.search(raw_date)
    if match is None:
        return ""
    return f"{match.group('year')}-{match.group('month')}-{match.group('day')}"


def is_obvious_series_html(item_html: str) -> bool:
    texts = []
    for match in [FILM_LINK_RE.search(item_html), NAME_ENG_RE.search(item_html)]:
        if match:
            texts.append(clean_html_text(match.group("text")).lower())
    joined = " ".join(texts)
    return "мини-сериал" in joined or "сериал" in joined or "tv series" in joined


def click_next_page(driver: webdriver.Chrome) -> bool:
    selectors = [".navigator .list > li.arr:nth-last-child(2) a", "a[rel='next']"]
    for selector in selectors:
        try:
            next_link = driver.find_element(By.CSS_SELECTOR, selector)
        except NoSuchElementException:
            continue
        href = next_link.get_attribute("href")
        if not href:
            continue
        driver.get(href)
        time.sleep(1.5)
        return True
    return False


def build_csv_rows(records: list[VoteRecord]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    total = len(records)
    for index, record in enumerate(records, start=1):
        if index == 1 or index == total or index % 100 == 0:
            print(f"Preparing CSV row {index}/{total}: {record.title} ({record.kinopoisk_id})")
        rows.append(build_csv_row(record))
    return rows


def build_csv_row(record: VoteRecord) -> dict[str, str]:
    return {
        "LetterboxdURI": "",
        "tmdbID": "",
        "imdbID": "",
        "KinopoiskId": record.kinopoisk_id,
        "Title": record.title,
        "Year": record.year,
        "Directors": "",
        "WatchedDate": record.watched_date,
        "Rating": "",
        "Rating10": record.rating10,
        "Tags": "",
        "Review": "",
    }


def write_csv(output_path: Path, rows: list[dict[str, str]]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_HEADERS)
        writer.writeheader()
        writer.writerows(rows)


def clean_html_text(value: str) -> str:
    parser = TextExtractor()
    parser.feed(value)
    parser.close()
    return html.unescape(" ".join(parser.get_text().split()))
