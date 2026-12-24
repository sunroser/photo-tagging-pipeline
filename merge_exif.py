#!/usr/bin/env python3
"""Merge _exif_scan 结果到 dayNN.json（原子写）"""
import json
from pathlib import Path

import sys
GROUP_ID = sys.argv[1] if len(sys.argv) > 1 else "2026_Jun_Iceland"
exif = json.loads(open(f"_exif_scan/{GROUP_ID}.json").read())
SITE = Path(f"_site/data/{GROUP_ID}")
total_injected = 0
total_recs = 0

for shard in sorted(SITE.glob("day*.json")):
    records = json.loads(shard.read_text())
    injected = 0
    for rec in records:
        key = f"{rec['_path']}/{rec['_file']}"
        if key in exif:
            rec["_exif"] = exif[key]
            rec["_device"] = exif[key].get("device", "Unknown")
            injected += 1
        total_recs += 1
    tmp = shard.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(records, ensure_ascii=False, indent=1))
    tmp.replace(shard)
    total_injected += injected
    print(f"{shard.name}: {injected}/{len(records)} 注入")

print(f"\n总计: {total_injected}/{total_recs} 注入")