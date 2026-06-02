#!/usr/bin/env python3
"""
gitscribe -- write text into your GitHub contribution graph.

The contribution graph is a 7-row (Sun..Sat) by ~53-column (weeks) grid where
the horizontal axis is time. gitscribe turns a string into a bitmap, maps each
"on" pixel to the calendar date of its cell, and produces backdated commits so
the filled cells spell out your text.

Layout semantics (verified against how GitHub renders the graph):
  - Columns are weeks; the leftmost column is ~52 weeks ago, rightmost is now.
  - Rows are days of the week: row 0 = Sunday (top) ... row 6 = Saturday.
  - Calendar days advance DOWN a column, then wrap to the next column right:
        date(row, col) = first_column_sunday + col weeks + row days

By default the text is RIGHT-ANCHORED: its last character sits at the most
recent fully-paintable week ("now") and it extends backward into the past. If
the message is longer than the graph is wide, the OLDEST (leftmost) characters
fall off the left edge and are dropped, with a warning -- the recent end stays
pinned to now.

Two ways to use it:

  1) Generate a reviewable shell script (default):
        python gitscribe.py "HELLO WORLD" -o paint.sh
     ...then run it inside a fresh, empty repo and push.

  2) Let gitscribe build a local repo for you:
        python gitscribe.py "HELLO WORLD" --init ./mygraph
     ...then add a remote and push (it prints the commands).

Run with --preview to just see the art, no files written.

See README.md for the GitHub rules that make this actually show up.
"""

import argparse
import datetime as dt
import os
import subprocess
import sys

from font import FONT, GLYPH_HEIGHT, glyph_for

GRAPH_ROWS = 7          # Sunday (top) .. Saturday (bottom)
GRAPH_COLS = 53         # weeks visible on the rolling graph
DEFAULT_VOFFSET = 1     # leave a 1-cell margin top & bottom (5-tall font in 7 rows)

# The most recent fully-paintable column. Column GRAPH_COLS-1 is the current
# (partial) week, whose later days are in the future; anchoring one column back
# guarantees the final glyph renders without being clipped by future dates.
LAST_COMPLETE_COL = GRAPH_COLS - 2


# ----------------------------------------------------------------------------
# Building the bitmap
# ----------------------------------------------------------------------------
def text_to_bitmap(text, letter_spacing=1):
    """Turn text into a list of GLYPH_HEIGHT-row strings of '1'/'0'.

    Returns (rows, unknown_chars).
    """
    columns = []  # list of column strings (each GLYPH_HEIGHT tall), built sideways
    unknown = []

    def add_glyph(bitmap):
        width = max(len(r) for r in bitmap)
        for x in range(width):
            col = ""
            for y in range(GLYPH_HEIGHT):
                row = bitmap[y]
                ch = row[x] if x < len(row) else "."
                col += "1" if ch == "#" else "0"
            columns.append(col)

    for i, ch in enumerate(text):
        g = glyph_for(ch)
        if g is None:
            unknown.append(ch)
            g = FONT[" "]
        add_glyph(g)
        # spacing column(s) between glyphs (not after the last one)
        if i != len(text) - 1:
            for _ in range(letter_spacing):
                columns.append("0" * GLYPH_HEIGHT)

    rows = []
    for y in range(GLYPH_HEIGHT):
        rows.append("".join(col[y] for col in columns))
    return rows, unknown


def place_in_graph(bitmap_rows, col_offset, voffset):
    """Place the bitmap into a 7-row x 53-col grid of 0/1 ints.

    col_offset may be negative: cells landing at gx < 0 (the oldest, leftmost
    columns) are silently dropped, which is how a too-long message clips on its
    oldest end while staying anchored at the recent end.
    """
    grid = [[0] * GRAPH_COLS for _ in range(GRAPH_ROWS)]
    for y, row in enumerate(bitmap_rows):
        gy = y + voffset
        if gy < 0 or gy >= GRAPH_ROWS:
            continue
        for x, bit in enumerate(row):
            gx = x + col_offset
            if 0 <= gx < GRAPH_COLS and bit == "1":
                grid[gy][gx] = 1
    return grid


# ----------------------------------------------------------------------------
# Dates
# ----------------------------------------------------------------------------
def first_column_sunday(today=None):
    """The Sunday of the graph's leftmost column (~52 weeks back)."""
    today = today or dt.date.today()
    days_since_sunday = (today.weekday() + 1) % 7  # Python: Mon=0..Sun=6 -> Sun=0
    this_sunday = today - dt.timedelta(days=days_since_sunday)
    return this_sunday - dt.timedelta(weeks=GRAPH_COLS - 1)


def cell_date(start_sunday, row, col):
    return start_sunday + dt.timedelta(weeks=col, days=row)


# ----------------------------------------------------------------------------
# Placement
# ----------------------------------------------------------------------------
def resolve_col_offset(align, text_width, override=None):
    """Leftmost column index for the text given the alignment.

    'right' (default) anchors the text's right edge at the last complete week
    and may return a NEGATIVE offset so a long message clips on its oldest end.
    """
    if override is not None:
        return override
    if align == "left":
        return 0
    if align == "center":
        return max(0, (GRAPH_COLS - text_width) // 2)
    # right: end at the last complete column, extend back (offset may be < 0)
    return LAST_COMPLETE_COL - text_width + 1


# ----------------------------------------------------------------------------
# Preview
# ----------------------------------------------------------------------------
def render_preview(grid):
    on, off = "##", ".."
    return "\n".join("".join(on if c else off for c in row) for row in grid)


# ----------------------------------------------------------------------------
# Commit plan
# ----------------------------------------------------------------------------
def build_plan(grid, start_sunday, intensity, today=None):
    """Return (commits, skipped_future) where commits is a list of (date, n)."""
    today = today or dt.date.today()
    commits = []
    skipped = 0
    for col in range(GRAPH_COLS):
        for row in range(GRAPH_ROWS):
            if not grid[row][col]:
                continue
            d = cell_date(start_sunday, row, col)
            if d > today:
                skipped += 1
                continue
            commits.append((d, intensity))
    commits.sort(key=lambda t: t[0])
    return commits, skipped


# ----------------------------------------------------------------------------
# Output: shell script
# ----------------------------------------------------------------------------
SH_HEADER = """#!/usr/bin/env bash
# Generated by gitscribe. Review before running.
# Run this INSIDE a fresh, empty git repo whose default branch you will push.
set -euo pipefail

if [ ! -d .git ]; then
  echo "No .git here. Run:  git init -b main  first (in an empty dir)." >&2
  exit 1
fi

paint () {  # paint <YYYY-MM-DD> <seq>
  echo "$1 #$2" >> art_log.txt
  git add art_log.txt
  GIT_AUTHOR_DATE="$1T12:00:00 +0000" GIT_COMMITTER_DATE="$1T12:00:00 +0000" \\
    git commit -q -m "paint $1 #$2"
}

"""

SH_FOOTER = """
echo
echo "Done. Now push to a NON-FORK repo on GitHub, on its default branch:"
echo "  git remote add origin git@github.com:<you>/<repo>.git"
echo "  git push -u origin HEAD"
echo
echo "Reminder: the commit email must be verified on your GitHub account."
"""


def write_shell_script(path, commits):
    seq = 0
    with open(path, "w") as f:
        f.write(SH_HEADER)
        for d, n in commits:
            for _ in range(n):
                seq += 1
                f.write(f"paint {d.isoformat()} {seq}\n")
        f.write(SH_FOOTER)
    os.chmod(path, 0o755)


# ----------------------------------------------------------------------------
# Output: build a real repo locally
# ----------------------------------------------------------------------------
def run_init(repo_dir, commits, branch="main"):
    os.makedirs(repo_dir, exist_ok=True)

    def git(*args, **env):
        e = dict(os.environ)
        e.update(env)
        subprocess.run(["git", "-C", repo_dir, *args], check=True,
                       env=e, stdout=subprocess.DEVNULL)

    if not os.path.isdir(os.path.join(repo_dir, ".git")):
        git("init", "-b", branch)
    log = os.path.join(repo_dir, "art_log.txt")
    seq = 0
    for d, n in commits:
        for _ in range(n):
            seq += 1
            with open(log, "a") as f:
                f.write(f"{d.isoformat()} #{seq}\n")
            git("add", "art_log.txt")
            stamp = f"{d.isoformat()}T12:00:00 +0000"
            git("commit", "-q", "-m", f"paint {d.isoformat()} #{seq}",
                GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def main(argv=None):
    p = argparse.ArgumentParser(
        description="Write text into your GitHub contribution graph.")
    p.add_argument("text", help="text to draw (uppercase looks best)")
    p.add_argument("-i", "--intensity", type=int, default=4,
                   help="commits per filled cell; raise it to out-shade your "
                        "real activity (default 4)")
    p.add_argument("-s", "--spacing", type=int, default=1,
                   help="blank columns between letters (default 1)")
    p.add_argument("--align", choices=["left", "center", "right"],
                   default="right",
                   help="horizontal placement. 'right' (default) anchors the "
                        "message at the most recent week and extends back in "
                        "time, clipping the oldest characters if too long.")
    p.add_argument("--col-offset", type=int, default=None,
                   help="override: leftmost column index of the text "
                        "(may be negative)")
    p.add_argument("--row-offset", type=int, default=DEFAULT_VOFFSET,
                   help="vertical offset of the font in the 7-row graph "
                        "(default 1)")
    p.add_argument("-o", "--output", default="paint.sh",
                   help="path of the generated shell script (default paint.sh)")
    p.add_argument("--init", metavar="DIR",
                   help="instead of a script, build a real git repo at DIR")
    p.add_argument("--branch", default="main",
                   help="default branch name when using --init (default main)")
    p.add_argument("--preview", action="store_true",
                   help="only show the art; write nothing")
    args = p.parse_args(argv)

    bitmap, unknown = text_to_bitmap(args.text, letter_spacing=args.spacing)
    text_width = len(bitmap[0]) if bitmap else 0

    col_offset = resolve_col_offset(args.align, text_width, args.col_offset)

    grid = place_in_graph(bitmap, col_offset, args.row_offset)
    start = first_column_sunday()
    commits, skipped = build_plan(grid, start, args.intensity)
    total = sum(n for _, n in commits)

    # How many leading (oldest) / trailing (newest) columns fell off the edges.
    clipped_old = max(0, -col_offset)
    clipped_new = max(0, (col_offset + text_width) - GRAPH_COLS)

    print(render_preview(grid))
    print()
    print(f"text        : {args.text!r}")
    print(f"width       : {text_width} cols, placed at column {col_offset} "
          f"({args.align})")
    print(f"date range  : {start.isoformat()} .. {dt.date.today().isoformat()}")
    print(f"filled cells: {len(commits)}  x  {args.intensity} commits  "
          f"=  {total} commits")
    if unknown:
        print(f"unknown chars (drawn as blanks): {''.join(sorted(set(unknown)))}")
    if text_width > GRAPH_COLS:
        print(f"!! Text is {text_width} columns wide but the graph is only "
              f"{GRAPH_COLS}. It does not fit in the rolling 12-month window.",
              file=sys.stderr)
    if clipped_old:
        print(f"!! {clipped_old} oldest column(s) fell off the left edge "
              f"(>12 months ago) and were dropped. Shorten the message or "
              f"lower --spacing to fit more.", file=sys.stderr)
    if clipped_new:
        print(f"!! {clipped_new} newest column(s) ran past the right edge "
              f"and were dropped. Use --align right (default) to keep the "
              f"recent end.", file=sys.stderr)
    if skipped:
        print(f"!! {skipped} cell(s) fell on future dates and were skipped.",
              file=sys.stderr)

    if args.preview:
        return 0

    if args.init:
        run_init(args.init, commits, branch=args.branch)
        print(f"\nBuilt repo at {args.init} on branch '{args.branch}'. Next:")
        print(f"  cd {args.init}")
        print(f"  git remote add origin git@github.com:<you>/<repo>.git")
        print(f"  git push -u origin {args.branch}")
        print("\nThe repo must be a NON-fork and the commit email must be "
              "verified on your GitHub account.")
    else:
        write_shell_script(args.output, commits)
        print(f"\nWrote {args.output}. Review it, then:")
        print("  mkdir mygraph && cd mygraph && git init -b main")
        print(f"  bash ../{args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
