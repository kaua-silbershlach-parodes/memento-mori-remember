#!/usr/bin/env python3
"""Update the life calendar: poster image + README numbers line.

Runs in the memento-mori-remember repo (locally or in GitHub Actions).
Reads nothing from the network. Writes:
  - docs/life-calendar.png (regenerated poster)
  - README.md (numbers line: days lived, weeks lived, % of 4,680)

The calendar counts from birth, Friday 8 August 2003. One square is one
week; a new week starts every Friday. Today is read in America/Sao_Paulo.
Set CALENDAR_TODAY=YYYY-MM-DD to simulate another date (tests only).

Usage:
  python3 tools/update_calendar.py            # update both files
  python3 tools/update_calendar.py --message  # print the commit message only

After rendering, the poster is also saved into the weekly archive at
calendar/decades/decade-N/year-YY/week-NNNN.png (the folder of the age at
that week's Friday; no file once the grid is full, past week 4,680).
"""
import os
import re
import shutil
import sys
from datetime import date, timedelta
from zoneinfo import ZoneInfo

BIRTH = date(2003, 8, 8)
TOTAL_WEEKS = 90 * 52  # 4,680
TOTAL_DAYS = round(90 * 365.2425)  # 32,872
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMAGE = os.path.join(ROOT, "docs", "life-calendar.png")
README = os.path.join(ROOT, "README.md")

DATE_FMT = "%-d %B %Y"  # 3 December 2026


def today():
    override = os.environ.get("CALENDAR_TODAY")
    if override:
        try:
            return date.fromisoformat(override)
        except ValueError:
            print(f"CALENDAR_TODAY={override!r} is not a YYYY-MM-DD date")
            raise SystemExit(2)
    from datetime import datetime
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


def numbers(d):
    days = (d - BIRTH).days
    if days < 0:
        print(f"date {d} is before birth {BIRTH}")
        raise SystemExit(2)
    weeks = days // 7
    # The grid holds 4,680 boxes (90 rows of 52). Real weeks run slightly
    # longer (52.1775 per year), so the grid fills up before the 90th
    # birthday; past that point the calendar is complete: no current week,
    # nothing left to count.
    pct = min(100.0, weeks / TOTAL_WEEKS * 100)
    return {
        "date": d.strftime(DATE_FMT),
        "days": days,
        "weeks": weeks,
        "week_now": weeks + 1,
        "pct": f"{pct:.1f}",
        "weeks_left": max(0, TOTAL_WEEKS - weeks),
        "days_left": max(0, TOTAL_DAYS - days),
        "grid_full": weeks >= TOTAL_WEEKS,
    }


def render_poster(n):
    from PIL import Image, ImageDraw, ImageFont

    rows, cols = 90, 52
    weeks_lived = min(n["weeks"], rows * cols)
    grid_full = n["grid_full"]
    cell, gap = 13, 3
    grid_w = cols * (cell + gap) - gap
    grid_h = rows * (cell + gap) - gap
    mx, top, bottom = 90, 150, 130
    w, h = mx * 2 + grid_w, top + grid_h + bottom

    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f_title = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44)
    f_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
    f_small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)

    d.text((mx, 30), "KAUÃ — LIFE IN WEEKS", fill="black", font=f_title)
    d.text((mx, 90), f"Born 8 August 2003 · {n['date']} · {n['weeks']:,} of 4,680 weeks ({n['pct']}%)",
           fill="#444444", font=f_sub)

    for i in range(rows * cols):
        r, c = divmod(i, cols)
        x = mx + c * (cell + gap)
        y = top + r * (cell + gap)
        if i < weeks_lived:
            d.rectangle([x, y, x + cell, y + cell], fill="black")
        elif i == weeks_lived and not grid_full:
            d.rectangle([x, y, x + cell, y + cell], fill="#c0392b")
        else:
            d.rectangle([x, y, x + cell, y + cell], outline="#bbbbbb", width=1)

    for age in range(0, 91, 10):
        y = top + age * (cell + gap)
        d.text((mx - 55, y - 2), str(age), fill="#444444", font=f_small)
    y80 = top + 80 * (cell + gap) - 2
    d.line([mx - 8, y80, mx + grid_w, y80], fill="#c0392b", width=2)
    d.text((mx + grid_w + 10, y80 - 8), "80", fill="#c0392b", font=f_small)

    ly = top + grid_h + 25
    d.rectangle([mx, ly, mx + 18, ly + 18], fill="black")
    d.text((mx + 26, ly), "lived", fill="black", font=f_small)
    d.rectangle([mx + 110, ly, mx + 128, ly + 18], fill="#c0392b")
    d.text((mx + 136, ly), "this week", fill="black", font=f_small)
    d.rectangle([mx + 250, ly, mx + 268, ly + 18], outline="#bbbbbb", width=1)
    d.text((mx + 276, ly), "ahead", fill="black", font=f_small)
    d.text((mx, ly + 38),
           f"90 years: {n['weeks_left']:,} weeks left · {n['days_left']:,} days left · 10,000th day: 23 Dec 2030",
           fill="#444444", font=f_small)
    d.text((mx, ly + 66), "MEMENTO MORI — remember you will die.", fill="black", font=f_sub)

    img.save(IMAGE)


def archive_path(n):
    """Archive path for the current week's poster, or None past the grid."""
    week = n["week_now"]
    if week > TOTAL_WEEKS:
        return None
    friday = BIRTH + timedelta(days=(week - 1) * 7)
    age = friday.year - BIRTH.year - ((friday.month, friday.day) < (BIRTH.month, BIRTH.day))
    return os.path.join(ROOT, "calendar", "decades", f"decade-{age // 10}",
                        f"year-{age:02d}", f"week-{week:04d}.png")


def archive_poster(n):
    """Save this week's poster into the weekly archive. Returns the path,
    or None when the grid is already full (no slot for this week)."""
    path = archive_path(n)
    if path is None:
        print("past the grid — no archive file for this week")
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copyfile(IMAGE, path)
    return path


def update_readme(n):
    text = open(README).read()
    pattern = re.compile(
        r"As of [^:]+: [\d,]+ days lived, [\d,]+ weeks of 4,680 \([\d.]+%\)"
    )
    new = (f"As of {n['date']}: {n['days']:,} days lived, "
           f"{n['weeks']:,} weeks of 4,680 ({n['pct']}%)")
    updated, count = pattern.subn(new, text)
    if count != 1:
        print(f"README numbers line found {count} times, expected 1 — not updated")
        return False
    open(README, "w").write(updated)
    return True


def main():
    n = numbers(today())
    if "--message" in sys.argv:
        print(f"Update life calendar to week {n['week_now']:,} (as of {n['date']})")
        return 0
    render_poster(n)
    archived = archive_poster(n)
    ok = update_readme(n)
    print(f"date: {n['date']} | days lived: {n['days']:,} | weeks lived: {n['weeks']:,} "
          f"({n['pct']}%) | week now: {n['week_now']:,} | weeks left: {n['weeks_left']:,} | "
          f"days left: {n['days_left']:,} | archived: {archived} | readme updated: {ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
