# Pump Bot

A local assistant for answering reliability questions about pump maintenance work orders, such as which pumps fail most often, mean time between failures, and which parts are replaced most.

It is designed to run entirely on your own machine: the data is loaded into a local SQLite database, and a small language model (running in llama.cpp) will answer questions by querying that database. No data is sent to external services.

**Status:** work in progress. The data loading and metadata steps are done; the model and the question-answering bot come next.

## How it works

1. **Ingest:** the exported spreadsheet CSVs are loaded into a SQLite database, one table per sheet.
2. **Explore:** scripts summarize each table and look for links between tables.
3. **Metadata:** a schema file describes what each table and column means and how the tables relate. Facts are generated automatically; descriptions and business rules are written by hand.
4. **Check:** the schema is validated against the real data.
5. **Bot (next):** the model reads the schema, writes read-only SQL queries, and answers from the results.

## Project structure

```
pump-bot/
├── config/
│   └── schema.json        Metadata layer (generated, then edited by hand; not committed)
├── data/                  CSV exports and the SQLite database (not committed)
├── docs/
│   └── schema_guide.md    What each check_schema.py message means
├── models/                Language model files (later; not committed)
├── reports/               Generated charts (not committed)
├── src/
│   ├── ingest.py          Loads the CSVs into data/pumps.db
│   ├── explore.py         Prints a summary of every table and column
│   ├── charts.py          Saves charts of the explore.py findings to reports/
│   ├── build_schema.py    Drafts config/schema.json from the database
│   └── check_schema.py    Checks config/schema.json against the data
├── requirements.txt
└── .gitignore
```

## Setup

Requires Python 3.10 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Activate the virtual environment each time you open a new terminal for this project.

## Usage

Run these from the project folder, in order.

**1. Load the data**

Place the exported CSV files in `data/`. The expected file names are listed in `src/ingest.py`.

```bash
python src/ingest.py
```

This creates `data/pumps.db` and prints the columns of each table. Files that aren't UTF-8 are detected and read automatically.

**2. Explore the data**

```bash
python src/explore.py          # full summary
python src/explore.py --safe   # example values masked, e.g. P-101 -> A-999
python src/charts.py           # charts saved to reports/
```

**3. Build the metadata**

```bash
python src/build_schema.py
```

This creates `config/schema.json`. Then open it and fill in:

- a `description` for each table and each column marked `"use": true`
- `"use": false` for anything the bot should ignore
- for each relation, `"confirmed": true` if it's a real link or `"rejected": true` if not
- the `business_rules` section, such as which asset classes count as pumps

Re-running `build_schema.py` is always safe: it refreshes the facts and keeps everything you've written.

**4. Check the metadata**

```bash
python src/check_schema.py
```

Each result is marked OK, WARN, or FAIL. See `docs/schema_guide.md` for what each message means. Aim for zero failures.

## Data handling

The data is proprietary. To keep it out of version control, the following are listed in `.gitignore` and must never be committed:

- `data/`: the CSV exports and database
- `config/schema.json`: contains real values derived from the data
- `reports/`: charts that reveal details of the data
- `models/`: large model files

Back up `config/schema.json` to an approved company location, since its hand-written descriptions take effort to recreate.

## Next steps

- Clean up the tables: date conversion and filtering to pump assets
- Set up llama.cpp with a small model (e.g. Qwen 3B)
- Add a read-only database connection and the question-answering loop
- Add tools for common reliability questions (bad actors, MTBF, repeat failures, part usage)
- Build a set of test questions with known answers to measure accuracy