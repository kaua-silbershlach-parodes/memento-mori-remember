#!/usr/bin/env python3
"""Preflight dry-run for the life-calendar workflow. No network, no publish.

Checks, in order:
  1. update_calendar.py compiles and the workflow YAML parses (cron, steps,
     permissions, no tabs).
  2. CLI edge cases: --message, invalid date, date before birth, README
     without a numbers line (the script must succeed: the README holds only
     the image and never changes), running from another directory.
  3. Date matrix: every Friday 2026-12-04 -> 2031-12-31 (a new week starts
     each Friday) plus spot dates: leap day, 10,000th day, 30th/50th/80th/
     90th birthdays, 2,000th week, grid-full day, past 90, far future.
     For each: exit 0, README byte-identical (never touched), PNG is
     1009x1717, cell colours are exactly right (filled black, current
     week red, future white, full grid all black), AND the archive step:
     the week's poster lands at calendar/decades/decade-N/year-YY/
     week-NNNN.png byte-identical to the main poster (no archive file once
     the grid is full).
  4. Idempotency: running twice for today changes nothing (README, poster,
     archive file all identical).

Exit 0 only if every check passes. Prints a PASS/FAIL line per check.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

from PIL import Image

# Paths resolve repo-relative first (when run from the repo's tests/ dir),
# falling back to the workspace staging copies for local runs.
_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)


def _resolve(repo_rel, fallback):
    p = os.path.join(_REPO_ROOT, repo_rel)
    return p if os.path.exists(p) else fallback


SCRIPT = _resolve("tools/update_calendar.py",
                  "/home/hatch/workspace/memento-workflow/tools/update_calendar.py")
WORKFLOW = _resolve(".github/workflows/update-calendar.yml",
                    "/home/hatch/workspace/memento-workflow/.github/workflows/update-calendar.yml")
README_SRC = _resolve("README.md", "/home/hatch/workspace/memento-mori-README.md")
IMAGE_SRC = _resolve("docs/life-calendar.png",
                     "/home/hatch/workspace/your_files/life-calendar-kaua.png")

BIRTH = date(2003, 8, 8)
TOTAL_WEEKS = 4680
TOTAL_DAYS = round(90 * 365.2425)
MX, TOP = 90, 150
BLACK, RED, WHITE = (0, 0, 0), (192, 57, 43), (255, 255, 255)

results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def fresh_dir():
    tmp = tempfile.mkdtemp(prefix="memento-preflight-")
    os.makedirs(os.path.join(tmp, "docs"))
    os.makedirs(os.path.join(tmp, "tools"))
    shutil.copy(README_SRC, os.path.join(tmp, "README.md"))
    shutil.copy(IMAGE_SRC, os.path.join(tmp, "docs", "life-calendar.png"))
    shutil.copy(SCRIPT, os.path.join(tmp, "tools", "update_calendar.py"))
    return tmp


def run_script(tmp, day=None, args=None, cwd=None):
    env = dict(os.environ)
    if day is not None:
        env["CALENDAR_TODAY"] = day.isoformat()
    elif "CALENDAR_TODAY" in env:
        del env["CALENDAR_TODAY"]
    script = os.path.join(tmp, "tools", "update_calendar.py")
    return subprocess.run(
        [sys.executable, script] + (args or []),
        cwd=cwd or tmp, env=env, capture_output=True, text=True, timeout=120,
    )


def cell_color(img, i):
    r, c = divmod(i, 52)
    return img.getpixel((MX + c * 16 + 7, TOP + r * 16 + 7))


def check_date(d, label):
    tmp = fresh_dir()
    try:
        p = run_script(tmp, day=d)
        if p.returncode != 0:
            check(label, False, f"exit {p.returncode}: {p.stdout.strip()} {p.stderr.strip()[-200:]}")
            return
        readme = open(os.path.join(tmp, "README.md"), "rb").read()
        if readme != open(README_SRC, "rb").read():
            check(label, False, "README changed (it must stay untouched)")
            return
        img = Image.open(os.path.join(tmp, "docs", "life-calendar.png"))
        if img.size != (1009, 1717) or img.mode != "RGB":
            check(label, False, f"PNG size/mode {img.size} {img.mode}")
            return
        weeks = (d - BIRTH).days // 7
        last_filled = min(weeks, TOTAL_WEEKS) - 1
        if weeks >= 1 and cell_color(img, last_filled) != BLACK:
            check(label, False, f"cell {last_filled} not black")
            return
        if weeks < TOTAL_WEEKS:
            if cell_color(img, weeks) != RED:
                check(label, False, f"current cell {weeks} not red")
                return
            if weeks + 1 < TOTAL_WEEKS and cell_color(img, weeks + 1) != WHITE:
                check(label, False, f"next cell {weeks+1} not white")
                return
        else:
            if cell_color(img, TOTAL_WEEKS - 1) != BLACK or cell_color(img, 0) != BLACK:
                check(label, False, "full grid not all black")
                return
        # Archive step: week's poster at the age-folder path, byte-identical
        # to the main poster; no archive file once the grid is full.
        week_now = weeks + 1
        if week_now <= TOTAL_WEEKS:
            friday = BIRTH + timedelta(days=(week_now - 1) * 7)
            age = friday.year - BIRTH.year - ((friday.month, friday.day) < (BIRTH.month, BIRTH.day))
            arch = os.path.join(tmp, "calendar", "decades", f"decade-{age // 10}",
                                f"year-{age:02d}", f"week-{week_now:04d}.png")
            main_png = open(os.path.join(tmp, "docs", "life-calendar.png"), "rb").read()
            if not os.path.exists(arch):
                check(label, False, f"archive file missing: {arch}")
                return
            if open(arch, "rb").read() != main_png:
                check(label, False, "archive PNG differs from main poster")
                return
        else:
            cal = os.path.join(tmp, "calendar")
            stray = list(Path(cal).rglob("*.png")) if os.path.exists(cal) else []
            if stray:
                check(label, False, f"archive file created past grid: {stray[0]}")
                return
        check(label, True, f"{d} weeks={weeks:,}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    # 1. YAML + compile
    import py_compile
    try:
        py_compile.compile(SCRIPT, doraise=True)
        check("script compiles", True)
    except Exception as e:
        check("script compiles", False, str(e))
    try:
        import yaml
        wf = yaml.safe_load(open(WORKFLOW))
        # PyYAML (YAML 1.1) parses unquoted `on` as boolean True; GitHub
        # Actions reads it as the string "on". Both spellings are checked.
        on = wf.get(True, wf.get("on"))
        cron = on["schedule"][0]["cron"]
        check("workflow YAML parses", True)
        check("cron is Friday 03:00 UTC", cron == "0 3 * * 5", cron)
        check("permissions contents: write", wf.get("permissions", {}).get("contents") == "write")
        check("workflow_dispatch present", "workflow_dispatch" in on)
        steps = " ".join(str(s) for s in wf["jobs"]["update"]["steps"])
        check("steps: checkout", "actions/checkout" in steps)
        check("steps: setup-python", "actions/setup-python" in steps)
        check("steps: pip install pillow", "pip install pillow" in steps)
        check("steps: run script", "python tools/update_calendar.py" in steps)
        check("steps: commit+push", "git push" in steps and "git commit" in steps)
        check("steps: git add includes calendar/", "calendar/" in steps)
        check("no tabs in YAML", "\t" not in open(WORKFLOW).read())
    except Exception as e:
        check("workflow YAML parses", False, str(e))

    # 2. CLI edge cases
    tmp = fresh_dir()
    try:
        p = run_script(tmp, day=date(2026, 12, 4), args=["--message"])
        check("--message", p.returncode == 0 and p.stdout.strip() ==
              "Update life calendar to week 1,218 (as of 4 December 2026)", p.stdout.strip())
        env = dict(os.environ, CALENDAR_TODAY="not-a-date")
        p = subprocess.run([sys.executable, "tools/update_calendar.py"], cwd=tmp,
                           env=env, capture_output=True, text=True, timeout=60)
        check("invalid date exits 2", p.returncode == 2 and "YYYY-MM-DD" in p.stdout)
        p = run_script(tmp, day=date(2003, 8, 7))
        check("date before birth exits 2", p.returncode == 2)
        bad = os.path.join(tmp, "README.md")
        open(bad, "w").write("# Memento Mori\n\nNo numbers line here.\n")
        before = open(bad, "rb").read()
        p = run_script(tmp, day=date(2026, 12, 4))
        check("README without numbers line succeeds",
              p.returncode == 0 and open(bad, "rb").read() == before,
              f"exit {p.returncode}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    tmp = fresh_dir()
    try:
        p = run_script(tmp, day=date(2026, 12, 4), cwd="/")
        arch = os.path.join(tmp, "calendar", "decades", "decade-2", "year-23",
                            "week-1218.png")
        check("runs from another cwd", p.returncode == 0 and os.path.exists(arch),
              f"exit {p.returncode}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 3. Date matrix: every Friday 2026-12-04 -> 2031-12-31
    d = date(2026, 12, 4)
    fridays = []
    while d <= date(2031, 12, 31):
        fridays.append(d)
        d += timedelta(days=7)
    failed = 0
    for f in fridays:
        before = len(results)
        check_date(f, f"friday {f}")
        if not results[-1][1]:
            failed += 1
            if failed >= 3:
                print("stopping Friday sweep after 3 failures")
                break
    check(f"Friday sweep {len(fridays)} weeks", failed == 0, f"{failed} failed")

    # Spot dates
    for d, label in [
        (date(2026, 12, 3), "today"),
        (date(2028, 2, 29), "leap day 2028"),
        (date(2029, 2, 28), "day after leap-year Feb"),
        (date(2030, 12, 23), "10,000th day"),
        (date(2033, 8, 8), "30th birthday"),
        (date(2041, 11, 29), "2,000th week"),
        (date(2053, 8, 8), "50th birthday"),
        (date(2083, 8, 8), "80th birthday"),
        (date(2093, 4, 21), "grid fills (week 4,680)"),
        (date(2093, 8, 8), "90th birthday"),
        (date(2093, 8, 9), "past 90"),
        (date(2100, 1, 1), "year 2100"),
    ]:
        check_date(d, f"spot: {label} {d}")

    # 4. Idempotency for today
    tmp = fresh_dir()
    try:
        r1 = run_script(tmp, day=date(2026, 12, 3))
        import hashlib
        arch = os.path.join(tmp, "calendar", "decades", "decade-2", "year-23",
                            "week-1217.png")
        h1 = (hashlib.md5(open(os.path.join(tmp, "README.md"), "rb").read()).hexdigest(),
              hashlib.md5(open(os.path.join(tmp, "docs", "life-calendar.png"), "rb").read()).hexdigest(),
              hashlib.md5(open(arch, "rb").read()).hexdigest() if os.path.exists(arch) else None)
        r2 = run_script(tmp, day=date(2026, 12, 3))
        h2 = (hashlib.md5(open(os.path.join(tmp, "README.md"), "rb").read()).hexdigest(),
              hashlib.md5(open(os.path.join(tmp, "docs", "life-calendar.png"), "rb").read()).hexdigest(),
              hashlib.md5(open(arch, "rb").read()).hexdigest() if os.path.exists(arch) else None)
        check("idempotent for today", r1.returncode == 0 and r2.returncode == 0 and h1 == h2
              and h1[2] is not None,
              f"rc={r1.returncode}/{r2.returncode} {h1[0][:8]} / {h1[1][:8]} / archive={str(h1[2])[:8]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    n_fail = sum(1 for _, ok in results if not ok)
    print(f"\nPREFLIGHT: {len(results) - n_fail}/{len(results)} passed, {n_fail} failed")
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
