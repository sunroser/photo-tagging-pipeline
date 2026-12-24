#!/usr/bin/env python3
"""Merge _place_scan 结果到 dayNN.json（原子写）
- _place 字段：地名（Rosy 行程表或 Nominatim 反查）
- _place_src 字段：rosy_itinerary / nominatim / none
- Ísland（国家级）归 Unknown
- 无 GPS → Unknown
"""
import json, os
from pathlib import Path

import sys
GROUP = sys.argv[1] if len(sys.argv) > 1 else "2026_Jun_Iceland"
places = json.loads(open(f"/home/dave/photo_tagging/_place_scan/{GROUP}.json").read())
SITE = Path(f"/home/dave/photo_tagging/_site/data/{GROUP}")

def fix_place(p):
    if p in ("Ísland", "Unknown", None):
        return "Unknown"
    return p

total, matched, unknown = 0, 0, 0
for shard in sorted(SITE.glob("day*.json")):
    recs = json.loads(shard.read_text())
    changed = 0
    for r in recs:
        total += 1
        gps = r.get("_exif", {}).get("gps")
        if not gps:
            r["_place"] = "Unknown"; r["_place_src"] = "none"; unknown += 1; changed += 1
            continue
        key = f"{gps[0]:.4f},{gps[1]:.4f}"
        info = places.get(key)
        if info:
            r["_place"] = fix_place(info["place"])
            r["_place_src"] = info["source"]
            if r["_place"] != "Unknown": matched += 1
            else: unknown += 1
        else:
            r["_place"] = "Unknown"; r["_place_src"] = "none"; unknown += 1
        changed += 1
    # 原子写
    tmp = shard.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(recs, ensure_ascii=False))
    os.replace(tmp, shard)
    print(f"{shard.name}: {changed} 条")

print(f"\n总计 {total}: 有地名 {matched}, Unknown {unknown}")