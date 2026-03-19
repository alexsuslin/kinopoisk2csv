import csv
import shutil
import unittest
from pathlib import Path

from kinopoisk2csv.cli import (
    VoteRecord,
    build_csv_row,
    extract_user_id,
    normalize_date,
    parse_vote_item_html,
    resolve_output_path,
    write_csv,
)


VOTE_ITEM_HTML = """
<div class="item">
  <div class="info">
    <div class="nameRus"><a href="/film/5452709/">Великая Элеанор (2025)</a></div>
    <div class="nameEng">Eleanor the Great</div>
  </div>
  <div class="date">14.02.2026, 01:29</div>
  <div class="selects vote_widget">
    <span id="rating_user_5452709">
      <div class="show_vote_5452709 myVote">7</div>
    </span>
  </div>
</div>
"""


class CliTests(unittest.TestCase):
    def test_extract_user_id(self) -> None:
        self.assertEqual(
            extract_user_id("https://www.kinopoisk.ru/user/3810559/votes/"),
            "3810559",
        )

    def test_parse_vote_item(self) -> None:
        record = parse_vote_item_html(VOTE_ITEM_HTML)

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.kinopoisk_id, "5452709")
        self.assertEqual(record.title, "Eleanor the Great")
        self.assertEqual(record.year, "2025")
        self.assertEqual(record.rating10, "7")
        self.assertEqual(record.watched_date, "2026-02-14")

    def test_normalize_date(self) -> None:
        self.assertEqual(normalize_date("14.02.2026, 01:29"), "2026-02-14")
        self.assertEqual(normalize_date(""), "")

    def test_resolve_output_path_default_name(self) -> None:
        output = resolve_output_path(None, "https://www.kinopoisk.ru/user/3810559/votes/")
        self.assertEqual(output.name, "kinopoisk-3810559-20260319.csv")

    def test_write_csv_keeps_expected_blank_columns(self) -> None:
        row = build_csv_row(
            VoteRecord(
                kinopoisk_id="5452709",
                title="Eleanor the Great",
                year="2025",
                rating10="7",
                watched_date="2026-02-14",
            )
        )

        tmp_dir = Path.cwd() / "test-output"
        tmp_dir.mkdir(exist_ok=True)
        output = tmp_dir / "kinopoisk-3810559-20260319.csv"
        try:
            write_csv(output, [row])
            with output.open("r", encoding="utf-8-sig", newline="") as handle:
                loaded = next(csv.DictReader(handle))
        finally:
            if output.exists():
                output.unlink()
            shutil.rmtree(tmp_dir, ignore_errors=True)

        self.assertEqual(loaded["tmdbID"], "")
        self.assertEqual(loaded["Directors"], "")
        self.assertEqual(loaded["KinopoiskId"], "5452709")


if __name__ == "__main__":
    unittest.main()
