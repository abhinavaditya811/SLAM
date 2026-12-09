"""One entry point for everything. Run from the project folder:

    python run.py refresh        ingest -> clean -> metrics -> schema -> check (after a new CSV export)
    python run.py ask            start the bot

    python run.py ingest         load CSVs from data/raw/ into data/pumps.db
    python run.py clean          build work_orders_clean (dates, durations, flags)
    python run.py metrics        build asset_metrics (one row per asset)
    python run.py schema         create/update config/schema.json (keeps your edits)
    python run.py check          check config/schema.json against the data
    python run.py explore        print a summary of every table (add --safe to mask values)
    python run.py charts         save charts of the summary to reports/
    python run.py quality        data quality scorecard, saved to reports/quality_report.md
    python run.py reconcile      compare pipeline numbers with the Summary sheet (--labels to list its labels)
"""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

COMMANDS = {
    "ingest": "pumpbot.pipeline.ingest",
    "clean": "pumpbot.pipeline.clean",
    "metrics": "pumpbot.pipeline.metrics",
    "schema": "pumpbot.schema.build",
    "check": "pumpbot.schema.check",
    "explore": "pumpbot.explore.summary",
    "charts": "pumpbot.explore.charts",
    "quality": "pumpbot.explore.quality",
    "reconcile": "pumpbot.explore.reconcile",
    "ask": "pumpbot.bot.ask",
}
REFRESH = ["ingest", "clean", "metrics", "schema", "check"]


def run(command, args):
    sys.argv = [f"run.py {command}", *args]  # so each command sees only its own options
    importlib.import_module(COMMANDS[command]).main()


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in [*COMMANDS, "refresh"]:
        print(__doc__)
        sys.exit(1)
    command, args = sys.argv[1], sys.argv[2:]
    if command != "refresh":
        run(command, args)
        return
    for step in REFRESH:
        print(f"\n===== {step} =====")
        try:
            run(step, [])
        except SystemExit as e:
            if e.code not in (0, None):
                print(f"\nStopped at '{step}'. Fix the problem above, then run: python run.py refresh")
                sys.exit(1)


if __name__ == "__main__":
    main()