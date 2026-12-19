#!/usr/bin/env python3
"""Build groups.json for the photo index site.
Scans data/<group>/dayNN.json shards, derives group metadata + per-day date ranges.
Thumbnail paths are scoped per subdirectory (basename collisions exist: 2303 dups).
"""
import json, os, re, glob
from collections import defaultdict

SITE = "/home/dave/photo_tagging/_site"
GROUP_ID = "2026_Jun_Iceland"
GROUP_NAME = "Iceland 2026"
DATA = f"{SITE}/data/{GROUP_ID}"

# month name -> number
MON = {m: i+1 for i, m in enumerate(
    ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"])}

def parse_dir(meta_path):
    """From '/Photos/2026_Jun_Iceland/2026_Jun_21_Iceland_Day02_Z9' extract date+device."""
    base = meta_path.rstrip("/").split("/")[-1]
    m = re.match(r"(\d{4})_([A-Za-z]{3})_(\d{2})_(.+?)_(Day\d+)_(.+)$", base)
    if not m:
        return None, None, None
    yr, mon, dd, region, day, device = m.groups()
    date = f"{yr}-{MON.get(mon,0):02d}-{dd}" if mon in MON else None
    return date, day, device

groups = []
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
def thumb_rel(meta_path, fname):
    subdir = meta_path.rstrip("/").split("/")[-1]
    base = fname.rsplit(".", 1)[0]
    return f"thumbs/{GROUP_ID}/{subdir}/{base}_thumb.jpg"

cover = None
first_shard = f"{DATA}/{day_index[0][0]}.json" if day_index else None
if first_shard and os.path.exists(first_shard):
    recs = json.load(open(first_shard))
    if recs:
        cover = thumb_rel(recs[0]["_path"], recs[0]["_file"])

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

out = f"{SITE}/data/groups.json"
json.dump(groups, open(out, "w"), ensure_ascii=False, indent=2)
print(f"wrote {out}")
print(f"groups: {len(groups)}, total photos: {total}, date_range: {date_range}")
for d, dt, n in day_index:
    print(f"  {d}: {dt}  ({n})")