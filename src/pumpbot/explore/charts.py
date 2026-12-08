"""Save charts of the data summary as PNGs in reports/.

    python run.py charts
"""
import math

import matplotlib

matplotlib.use("Agg")  # save to files, no window needed
import matplotlib.pyplot as plt

from pumpbot.explore.summary import connect, find_links, get_tables, table_stats
from pumpbot.paths import REPORTS_DIR as OUT_DIR
CATEGORY_MAX = 25  # columns with this many distinct values or fewer look like categories


def column_chart(table, s):
    """Left: % of rows filled per column. Right: distinct values, colored by what the column looks like."""
    cols = s["columns"][::-1]  # first column at the top
    names = [c["name"] for c in cols]
    fill = [100 * c["filled"] / s["rows"] if s["rows"] else 0 for c in cols]
    distinct = [c["distinct"] for c in cols]

    def kind_color(c):
        if c["filled"] and c["distinct"] == c["filled"]:
            return "#4C78A8"  # every value unique -> ID
        if c["distinct"] <= CATEGORY_MAX:
            return "#F58518"  # few values -> category
        return "#9D9D9D"

    fig, (ax1, ax2) = plt.subplots(1, 2, sharey=True, figsize=(13, max(3, 0.32 * len(cols) + 1.5)))
    fig.suptitle(f"{table} ({s['rows']:,} rows)", fontsize=14, fontweight="bold")

    colors = ["#54A24B" if f >= 80 else "#ECA82C" if f >= 20 else "#E45756" for f in fill]
    ax1.barh(names, fill, color=colors)
    ax1.set_xlim(0, 100)
    ax1.set_xlabel("% of rows filled")
    ax1.set_title("How complete is each column?")
    for y, f in enumerate(fill):
        ax1.text(min(f + 1, 88), y, f"{f:.0f}%", va="center", fontsize=8)

    ax2.barh(names, [max(d, 1) for d in distinct], color=[kind_color(c) for c in cols])
    ax2.set_xscale("log")
    ax2.set_xlabel("distinct values (log scale)")
    ax2.set_title("How many different values?")
    for y, d in enumerate(distinct):
        ax2.text(max(d, 1) * 1.1, y, f"{d:,}", va="center", fontsize=8)
    ax2.set_xlim(0.7, max(distinct + [1]) * 4)  # room for the labels
    fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for c in ("#4C78A8", "#F58518", "#9D9D9D")],
               labels=["every value different (ID, date or free text?)", f"≤{CATEGORY_MAX} values (category?)", "other"],
               loc="lower right", ncol=3, fontsize=8, frameon=False)

    fig.tight_layout(rect=(0, 0.06, 1, 1))  # leave space for the legend at the bottom
    path = OUT_DIR / f"columns_{table}.png"
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def relations_chart(stats, links):
    """Tables as boxes; a line for each shared column, labeled with matching values."""
    tables = list(stats)
    n = len(tables)
    pos = {t: (math.cos(2 * math.pi * i / n + math.pi / 2), math.sin(2 * math.pi * i / n + math.pi / 2))
           for i, t in enumerate(tables)}

    fig, ax = plt.subplots(figsize=(9, 7))
    ax.set_title("Possible links between tables (shared column names)", fontsize=13, fontweight="bold")
    for link in links:
        (x1, y1), (x2, y2) = pos[link["a"]], pos[link["b"]]
        good = link["matches"] > 0
        ax.plot([x1, x2], [y1, y2], color="#54A24B" if good else "#E45756",
                linewidth=2 if good else 1, linestyle="-" if good else "--", zorder=1)
        ax.text((x1 + x2) / 2, (y1 + y2) / 2, f"{link['column']}\n{link['matches']:,} matching",
                ha="center", va="center", fontsize=9, zorder=3,
                bbox={"boxstyle": "round", "facecolor": "white", "edgecolor": "#cccccc"})
    for t, (x, y) in pos.items():
        ax.text(x, y, f"{t}\n{stats[t]['rows']:,} rows · {len(stats[t]['columns'])} cols",
                ha="center", va="center", fontsize=11, fontweight="bold", zorder=4,
                bbox={"boxstyle": "round,pad=0.6", "facecolor": "#DCE9F5", "edgecolor": "#4C78A8"})
    if not links:
        ax.text(0, 0, "No shared column names found.\nLinks may use different names\n(e.g. asset_id vs asset_id_tag).",
                ha="center", va="center", fontsize=10, color="#666666")
    ax.set_xlim(-1.6, 1.6)
    ax.set_ylim(-1.5, 1.5)
    ax.axis("off")
    fig.tight_layout()
    path = OUT_DIR / "table_links.png"
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def main():
    OUT_DIR.mkdir(exist_ok=True)
    con = connect()
    stats = {t: table_stats(con, t) for t in get_tables(con)}
    saved = [column_chart(t, s) for t, s in stats.items()]
    saved.append(relations_chart(stats, find_links(con, stats)))
    for p in saved:
        print(f"Saved {p}")


if __name__ == "__main__":
    main()