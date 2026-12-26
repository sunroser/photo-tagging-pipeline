#!/usr/bin/env python3
"""Build groups.json for the photo index site.
Scans data/<group>/dayNN.json shards, derives group metadata + per-day date ranges.
Thumbnail paths are scoped per subdirectory (basename collisions exist: 2303 dups).
"""
import json, os, re, glob
from collections import defaultdict

SITE = "/home/dave/photo_tagging/_site"
GROUPS = [
    {"id": "2026_Jun_Iceland", "name": "Iceland 2026"},
    {"id": "2025_Japan", "name": "Japan 2025"},
    {"id": "2026_Dec_BlueMountain", "name": "Blue Mountain 2026"},
    {"id": "2023_June_29_Newfoundland", "name": "Newfoundland 2023"},
]

# month name -> number
MON = {m: i+1 for i, m in enumerate(
    ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"])}

def parse_dir(meta_path):
    """From '/Photos/<group>/<subdir>' extract date+device.
    Iceland: YYYY_Mon_DD_<region>_DayNN_<device>; Japan: YYYY_Mon_D_<place>_<device> (no DayNN)."""
    base = meta_path.rstrip("/").split("/")[-1]
    m = re.match(r"(\d{4})_([A-Za-z]{3})_(\d{1,2})_(.+?)_(Day\d+)_(.+)$", base)
    if not m:
        m = re.match(r"(\d{4})_([A-Za-z]{3})_(\d{1,2})_(.+)$", base)
        if not m:
            return None, None, None
        yr, mon, dd, rest = m.groups()
        date = f"{yr}-{MON.get(mon,0):02d}-{int(dd):02d}" if mon in MON else None
        return date, None, None
    yr, mon, dd, region, day, device = m.groups()
    date = f"{yr}-{MON.get(mon,0):02d}-{dd}" if mon in MON else None
    return date, day, device

def thumb_rel(gid, meta_path, fname):
    subdir = meta_path.rstrip("/").split("/")[-1]
    base = fname.rsplit(".", 1)[0]
    return f"thumbs/{gid}/{subdir}/{base}_thumb.jpg"

groups = []
for gspec in GROUPS:
    GROUP_ID, GROUP_NAME = gspec["id"], gspec["name"]
    DATA = f"{SITE}/data/{GROUP_ID}"
    if not os.path.isdir(DATA):
        continue
    day_index = []  # (day, date, count) for ordering
    total = 0
    dates = []
    for shard in sorted(glob.glob(f"{DATA}/day*.json")):
        day = os.path.basename(shard).replace(".json", "")
        recs = json.load(open(shard))
        total += len(recs)
        shard_dates = set()
        for r in recs:
            d, _, _ = parse_dir(r["_path"])
            if d:
                shard_dates.add(d)
        if shard_dates:
            dates.extend(shard_dates)
        day_index.append((day, min(shard_dates) if shard_dates else None, len(recs)))

    day_index.sort()
    date_range = [min(dates), max(dates)] if dates else None

    # Cover: first record of earliest day shard, thumb URL (subdir-scoped)
    cover = None
    first_shard = f"{DATA}/{day_index[0][0]}.json" if day_index else None
    if first_shard and os.path.exists(first_shard):
        recs = json.load(open(first_shard))
        if recs:
            cover = thumb_rel(GROUP_ID, recs[0]["_path"], recs[0]["_file"])

    groups.append({
        "id": GROUP_ID,
        "name": GROUP_NAME,
        "days": len(day_index),
        "count": total,
        "date_range": date_range,
        "shards": [d for d, _, _ in day_index],
        "day_dates": {d: dt for d, dt, _ in day_index},
        "cover": cover,
    })
    print(f"group {GROUP_ID}: {total} photos, {len(day_index)} days, range {date_range}")

out = f"{SITE}/data/groups.json"
json.dump(groups, open(out, "w"), ensure_ascii=False, indent=2)
print(f"wrote {out}")
print(f"groups: {len(groups)}, total photos: {total}, date_range: {date_range}")
for d, dt, n in day_index:
    print(f"  {d}: {dt}  ({n})")