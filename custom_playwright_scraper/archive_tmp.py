#!/usr/bin/env python3
"""Archive non-today JSON files from tmp into date-based subfolders.

Usage:
    python3 custom_playwright_scraper/archive_tmp.py
    python3 custom_playwright_scraper/archive_tmp.py --dry-run
    python3 custom_playwright_scraper/archive_tmp.py --keep-days 7
"""

import os
import re
import sys
import shutil
from datetime import datetime, timedelta

TMP_DIR = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tmp')
)
EXCLUDE_PATTERNS = ['_LATEST.json', '_partial.json']
DATE_REGEX = re.compile(r'_(\d{8})_(\d{6})')


def get_today_yyyymmdd():
    return datetime.now().strftime('%Y%m%d')


def get_file_date_from_name(filename):
    m = DATE_REGEX.search(filename)
    if m:
        return m.group(1), m.group(2)
    return None, None


def strip_date_from_name(filename, date_str):
    return filename.replace(f'_{date_str}_', '_')


def get_mtime_date(filepath):
    mtime = os.path.getmtime(filepath)
    return datetime.fromtimestamp(mtime).strftime('%Y%m%d')


def should_keep(date_str, today, keep_days):
    if keep_days == 0:
        return date_str == today
    file_dt = datetime.strptime(date_str, '%Y%m%d')
    today_dt = datetime.strptime(today, '%Y%m%d')
    return (today_dt - file_dt).days < keep_days


def safe_move(src, dst, dry_run=False):
    dst_dir = os.path.dirname(dst)
    if not dry_run:
        os.makedirs(dst_dir, exist_ok=True)
        if os.path.exists(dst):
            base, ext = os.path.splitext(dst)
            suffix = 1
            while os.path.exists(f"{base}_{suffix}{ext}"):
                suffix += 1
            dst = f"{base}_{suffix}{ext}"
        shutil.move(src, dst)
    return dst


def migrate_archive(dry_run=False):
    archive_dir = os.path.join(TMP_DIR, 'archive')
    if not os.path.isdir(archive_dir):
        return 0

    files = sorted(
        f for f in os.listdir(archive_dir)
        if os.path.isfile(os.path.join(archive_dir, f)) and f.endswith('.json')
    )
    if not files:
        return 0

    print(f"\nMigrating {len(files)} files from archive/ to date subfolders...\n")
    moved = 0
    for fname in files:
        src = os.path.join(archive_dir, fname)
        date_str, time_str = get_file_date_from_name(fname)

        if date_str:
            target_date = date_str
            new_name = strip_date_from_name(fname, date_str)
        else:
            target_date = get_mtime_date(src)
            new_name = fname

        target_dir = os.path.join(TMP_DIR, target_date)
        dst = os.path.join(target_dir, new_name)

        if dry_run:
            print(f"  [DRY-RUN] Move: archive/{fname}  ->  {target_date}/{new_name}")
        else:
            dst = safe_move(src, dst)
            _, rel = os.path.split(dst)
            print(f"  MOVED: archive/{fname}  ->  {target_date}/{rel}")
        moved += 1

    if not dry_run:
        remaining = [f for f in os.listdir(archive_dir)
                     if os.path.isfile(os.path.join(archive_dir, f))]
        if not remaining:
            os.rmdir(archive_dir)
            print(f"\n  Removed empty archive/ directory")
        else:
            print(f"\n  WARNING: {len(remaining)} files remain in archive/: {remaining}")

    print(f"\nMigration complete: {moved} files moved")
    return moved


def archive_old_files(dry_run=False, keep_days=0):
    today = get_today_yyyymmdd()

    all_files = sorted(
        f for f in os.listdir(TMP_DIR)
        if os.path.isfile(os.path.join(TMP_DIR, f)) and f.endswith('.json')
    )

    skipped_excluded = 0
    kept_today = 0
    moved = 0

    for fname in all_files:
        fpath = os.path.join(TMP_DIR, fname)

        if any(fname.endswith(pat) for pat in EXCLUDE_PATTERNS):
            print(f"  SKIP (excluded): {fname}")
            skipped_excluded += 1
            continue

        date_str, time_str = get_file_date_from_name(fname)

        if date_str:
            if should_keep(date_str, today, keep_days):
                print(f"  KEEP (today): {fname}")
                kept_today += 1
                continue
            else:
                target_date = date_str
                new_name = strip_date_from_name(fname, date_str)
        else:
            file_date = get_mtime_date(fpath)
            if should_keep(file_date, today, keep_days):
                print(f"  KEEP (today by mtime): {fname}")
                kept_today += 1
                continue
            else:
                target_date = file_date
                new_name = fname

        target_dir = os.path.join(TMP_DIR, target_date)
        dst = os.path.join(target_dir, new_name)

        if dry_run:
            print(f"  [DRY-RUN] Move: {fname}  ->  {target_date}/{new_name}")
        else:
            dst = safe_move(fpath, dst)
            _, rel = os.path.split(dst)
            print(f"  MOVED: {fname}  ->  {target_date}/{rel}")
        moved += 1

    print(f"\nSummary: {moved} archived, {kept_today} kept, {skipped_excluded} excluded")
    return moved


def main():
    dry_run = '--dry-run' in sys.argv
    keep_days = 0
    for arg in sys.argv:
        if arg.startswith('--keep-days='):
            keep_days = int(arg.split('=')[1])

    today = get_today_yyyymmdd()

    print(f"TMP_DIR  = {TMP_DIR}")
    print(f"Today    = {today}")
    if dry_run:
        print("*** DRY-RUN MODE — no files will be moved ***")

    print("\n" + "=" * 60)
    print("STEP 1: Migrate old archive/ -> date subfolders")
    print("=" * 60)
    migrate_archive(dry_run=dry_run)

    print("\n" + "=" * 60)
    print("STEP 2: Archive stale files from tmp/ root")
    print("=" * 60)
    archive_old_files(dry_run=dry_run, keep_days=keep_days)

    print("\nDone.")


if __name__ == '__main__':
    main()
