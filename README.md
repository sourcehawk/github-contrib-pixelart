# gitscribe

Write text into your GitHub contribution graph.

The green "contribution graph" on your profile is really a tiny display: **7 rows**
(Sunday → Saturday) by **~53 columns** (weeks), where the horizontal axis is *time*.
gitscribe treats it as a `7 × 53` bitmap. You give it a string; it renders the string
in a 5-row pixel font, figures out the calendar date behind each lit pixel, and emits
**backdated commits** so those cells fill in and spell your text.

```
..........................................................................................................
..................................##..##..######............####..######..######..##..##..##..##..####....
..................................##..##....##............##........##......##....##..##..##..##..##..##..
..................................######....##............##..##....##......##....######..##..##..####....
..................................##..##....##............##..##....##......##....##..##..##..##..##..##..
..................................##..##..######............####..######....##....##..##....####..####....
..........................................................................................................
```

## How the graph is laid out

Getting this right is the whole point, so to be precise:

- **Columns are weeks, rows are days.** Leftmost column ≈ 52 weeks ago; rightmost is
  the current week.
- **Row 0 is Sunday (top), row 6 is Saturday (bottom).**
- **Days advance *downward* a column, then wrap to the next column right.** Vertical
  motion happens once per day; horizontal motion once per week. So the date behind any
  cell is:

  ```
  date(row, col) = first_column_sunday + col weeks + row days
  ```

Because each glyph is drawn 5 rows tall within a span of columns, its vertical slices
are days-within-a-week and it advances across weeks horizontally — which is why letters
render upright and read left-to-right.

## Alignment: anchored at "now", extending back

By default (`--align right`) the message is **right-anchored**: its last character sits
at the most recent fully-paintable week and the text **extends backward into the past**.
The graph reads left→right = old→new, so this also reads naturally — first character
oldest, last character at today.

The rolling 12-month window is only ~53 columns ≈ **13 characters** at default spacing.
If a message is longer, the **oldest (leftmost) characters fall off the left edge** and
are dropped (with a warning); the recent end stays pinned to now. Lower `--spacing` to
squeeze in a couple more characters.

## Quick start

Preview first — nothing is written:

```bash
python3 gitscribe.py "HI GITHUB" --preview
```

When you like it, build a local repo automatically:

```bash
python3 gitscribe.py "HI GITHUB" --init ./mygraph
cd mygraph
git remote add origin git@github.com:<you>/<repo>.git
git push -u origin main
```

…or generate a reviewable shell script and run it yourself:

```bash
python3 gitscribe.py "HI GITHUB" -o paint.sh   # writes paint.sh
mkdir mygraph && cd mygraph && git init -b main
bash ../paint.sh
git remote add origin git@github.com:<you>/<repo>.git
git push -u origin main
```

No dependencies — just Python 3 and git.

## Options

| flag | meaning |
|---|---|
| `text` | the string to draw (uppercase reads best at this resolution) |
| `-i, --intensity N` | commits per filled cell (default 4). Raise it so your text out-shades your real activity. |
| `--align {left,center,right}` | placement. `right` (default) = anchored at now, extending back. |
| `--col-offset N` | manual leftmost column instead of `--align` (may be negative) |
| `-s, --spacing N` | blank columns between letters (default 1) |
| `--row-offset N` | vertical position of the 5-row font in the 7 rows (default 1) |
| `--init DIR` | build a real git repo at `DIR` instead of a script |
| `-o, --output FILE` | shell-script path (default `paint.sh`) |
| `--preview` | show the art and stats only; write nothing |

## The rules that make it actually show up

A commit only lands on your profile contribution graph if **all** of these hold:

- **Verified email.** The commit's author email must be one that's added and verified
  on your GitHub account (or your GitHub `noreply` address). Set it before committing:
  `git config user.email "you@verified.example"`.
- **Default branch, non-fork repo.** Commits only count on the repository's **default
  branch** (e.g. `main`) of a **standalone, non-fork** repo. Push there directly.
- **Within the last 12 months.** The graph is a rolling 365-day window, so dates must
  be in the past year. gitscribe skips any cell that would land on a future date.
- **Relative shading.** Square darkness is relative to your **busiest day** of the year,
  not an absolute scale. If you have real heavy-commit days, bump `--intensity` so the
  text doesn't wash out.
- **Private repos:** enable *Include private contributions* in your profile, or just make
  the repo public.

After pushing it can take **up to ~24 hours** to appear. GitHub also notes it may not
display "suspicious activity patterns," so keep this to a dedicated repo and don't
overdo the volume.

## Customising the font

`font.py` holds a 3×5 glyph per character as five strings of `#` (on) and `.` (off).
Don't like a letter? Edit the strings — the renderer reads each glyph's width from the
string length, so you can make a glyph wider (e.g. a 5-wide `M`) and it just works. Run
`--preview` to check before committing anything.

## Undo

It's a normal repo. To remove the art, delete the repo on GitHub (and the local folder),
or reset the branch and force-push. Because the commits are dated in the past, there's
nothing to "wait out" — removing the commits removes the squares.

## A note on honesty

This paints squares; it doesn't represent real work. It's fun for a banner, a name, or a
message on a throwaway repo. It won't (and shouldn't) make anyone think you shipped code.
