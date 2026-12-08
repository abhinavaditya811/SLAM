"""General questions, answered with free-form SQL."""
from pumpbot.bot.skills import Skill

SKILL = Skill(
    name="explorer",
    description="Anything else: general counts, breakdowns, comparisons, labor hours, repair and response "
                "times, data quality, or anything that doesn't clearly fit another specialist.",
    instructions="You answer general questions by writing SQL with run_sql. Count work orders with "
                "COUNT(DISTINCT wonum) in case of repeated rows. Columns that are already averages or rates "
                "(such as names starting with avg) should not be averaged again unless the question asks about "
                "a typical asset; for a total, use SUM. For per-asset questions, prefer asset_metrics.",
    tables=None,
)