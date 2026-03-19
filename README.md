# kinopoisk2csv

Export rated movies from a Kinopoisk `/votes/` page into a Letterboxd-friendly CSV.

The tool opens a fresh Chrome profile, waits for you to log in manually, scrapes the rated items list, and writes a CSV file named `kinopoisk-<user-id>-<yyyyMMdd>.csv`.

## What It Exports

CSV columns:

`LetterboxdURI,tmdbID,imdbID,KinopoiskId,Title,Year,Directors,WatchedDate,Rating,Rating10,Tags,Review`

Populated columns:

- `KinopoiskId`
- `Title`
- `Year`
- `WatchedDate`
- `Rating10`

Intentionally blank:

- `LetterboxdURI`
- `tmdbID`
- `imdbID`
- `Directors`
- `Rating`
- `Tags`
- `Review`

## Requirements

- Windows
- Python 3.11+
- Google Chrome installed

## Install

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Usage

Basic run:

```powershell
python -m kinopoisk2csv --votes-url https://www.kinopoisk.ru/user/3810559/votes/
```

Custom output path:

```powershell
python -m kinopoisk2csv --votes-url https://www.kinopoisk.ru/user/3810559/votes/ --output .\my-export.csv
```

Reuse a Chrome profile directory:

```powershell
python -m kinopoisk2csv --votes-url https://www.kinopoisk.ru/user/3810559/votes/ --profile-dir .\.chrome-profile
```

Increase login timeout:

```powershell
python -m kinopoisk2csv --votes-url https://www.kinopoisk.ru/user/3810559/votes/ --login-timeout 1800
```

## How It Works

1. Opens a Selenium-controlled Chrome window with a clean profile.
2. Waits for the Kinopoisk votes list to appear after manual login.
3. Scrapes all votes pages.
4. Writes a CSV in the current directory unless `--output` is provided.

## Notes

- `WatchedDate` is the date when the rating was recorded on Kinopoisk.
- TV shows and miniseries are skipped only when they are obvious from the votes page title text.
- `Directors` is intentionally empty in the current version.
- The tool does not visit each film page, so exports are much faster.

## Troubleshooting

- If Chrome closes immediately, run the command again and make sure no other process is locking the chosen profile directory.
- If Kinopoisk shows a captcha, solve it in the opened Chrome window and wait until the `/votes/` list is visible.
- If login takes longer than 15 minutes, increase `--login-timeout`.

## Tests

```powershell
python -m unittest discover -s tests -v
```
