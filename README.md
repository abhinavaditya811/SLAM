# Pump Bot

A local assistant for reliability questions about pump maintenance work orders: which assets fail most, MTBF, which PMs are due, and which assets are likely to need service soon.

Everything runs on your own machine. The data is loaded into a local SQLite database, and a small language model (Qwen3 via Ollama) answers questions by routing each one to a specialist that queries the database read-only. No data is sent to external services.

## How it works

1. **Pipeline:** CSV exports are loaded into SQLite (`ingest`), cleaned into real dates, durations and failure/PM flags (`clean`), and summarized into one row per asset (`metrics`).
2. **Metadata:** `config/schema.json` describes each table, column, link and business rule. Facts are generated automatically; descriptions and rules are written by hand.
3. **Bot:** a router picks a specialist for each question and rewrites follow-ups into standalone questions. The specialist answers with its own tested tools, or read-only SQL as a fallback.

## Project structure

```
SLAM/
├── run.py                     Entry point for every command
├── config/schema.json         Metadata layer (not committed)
├── data/
│   ├── raw/                   CSV exports go here (not committed)
│   └── pumps.db               Generated database (not committed)
├── docs/schema_guide.md       What each schema check message means
├── reports/                   Generated charts (not committed)
└── src/pumpbot/
    ├── paths.py               All file locations
    ├── pipeline/              ingest.py, clean.py, metrics.py
    ├── schema/                build.py, check.py
    ├── explore/               summary.py, charts.py, quality.py, reconcile.py
    └── bot/
        ├── ask.py             Chat loop
        ├── router.py          Picks a specialist, rewrites follow-ups
        ├── agent.py           Runs a specialist on one task
        ├── llm.py             Talks to Ollama
        ├── context.py         Turns schema.json into prompts
        ├── db.py              Read-only, guarded database access
        └── skills/            The specialists and their tools
```

## Setup

Requires Python 3.10+ and [Ollama](https://ollama.com).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen3:4b
```

## Usage

Run everything from the project folder with the virtual environment active.

**After a new CSV export**, put the files in `data/raw/` and run:

```bash
python run.py refresh      # ingest -> clean -> metrics -> schema -> check
```

**Ask questions:**

```bash
python run.py ask
```

Each answer shows which specialist handled it and how the question was understood. Commands inside the chat: `/skills`, `/clear`, `/exit`. Options: `MODEL=qwen3:8b`, `THINK=1`, `NUM_CTX=32768`, `HISTORY_TURNS=6` (put them before the command, e.g. `MODEL=qwen3:8b python run.py ask`).

**Individual steps:**

| Command | What it does |
|---|---|
| `python run.py ingest` | Load CSVs from `data/raw/` into `data/pumps.db` |
| `python run.py clean` | Build `work_orders_clean`: dates, durations, failure/PM flags |
| `python run.py metrics` | Build `asset_metrics`: one row per asset |
| `python run.py schema` | Create or update `config/schema.json` (keeps your edits) |
| `python run.py check` | Check `schema.json` against the data |
| `python run.py explore` | Print a summary of every table (`--safe` masks values) |
| `python run.py charts` | Save charts of the summary to `reports/` |
| `python run.py quality` | Data quality scorecard: completeness, validity, integrity, consistency (saved to `reports/quality_report.md`) |
| `python run.py reconcile` | Compare pipeline numbers with the Summary sheet, using checks in `config/reconcile.json` |

**First-time setup:** run `ingest` and `schema`, fill in the work type rules in `schema.json`, then `refresh`. Clean needs those rules to create the failure and PM flags.

## Editing schema.json

- Write a `description` for each table and each column marked `"use": true`.
- Set `"use": false` for anything the bot should ignore, including the raw `work_orders` table.
- For each relation, set `"confirmed": true` if it's a real link or `"rejected": true` if not.
- Fill in `business_rules`: work type column and codes, pump asset classes, and notes.

Run `python run.py check` afterwards. See `docs/schema_guide.md` for what each message means.

## Adding a specialist

Copy a file in `src/pumpbot/bot/skills/`, change its name, description, instructions and tools, and add it to `load_skills()` in `skills/__init__.py`. The description is what the router uses to choose it.

## Data handling

The data is proprietary. `data/`, `config/schema.json`, `config/reconcile.json` and `reports/` are in `.gitignore` and must never be committed. Back up `config/schema.json` to an approved company location.

## Next steps

- Backtest the upcoming-service predictions against history
- More specialists: repair performance, labor hours
- A test set of questions with known answers