#!/usr/bin/env python3
"""Inject _dup field into Iceland shards: root <-> production same-name pairs.
Rule: same parent dir tree (path with /production stripped), same filename base (case-insensitive).
Only records with a counterpart get _dup: {id, role}. Idempotent (safe to re-run)."""
import json, glob, os, shutil, time
from collections import defaultdict

SITE = "/home/dave/photo_tagging/_site"
DATA = f"{SITE}/data/2026_Jun_Iceland"
BACKUP = f"{SITE}/data_backup_{time.strftime('%Y%m%d_%H%M%S')}"

def base(fname):
    return fname.rsplit('.', 1)[0].lower()

def parent_of(path):
    p = path.rstrip('/')
    return p[:-len('/production')] if p.endswith('/production') else p

shards = sorted(glob.glob(f"{DATA}/day*.json"))

# backup once
if not os.path.exists(BACKUP):
    shutil.copytree(DATA, BACKUP)
    print(f"backup -> {BACKUP}")

# load each shard once, keep the SAME objects for injection + writeback
shard_data = {s: json.load(open(s)) for s in shards}

# group by (parent, base) across shards; collect (shard, record) refs
groups = defaultdict(list)
for s, recs in shard_data.items():
    for r in recs:
        groups[(parent_of(r['_path']), base(r['_file']))].append((s, r))

paired = 0
for key, lst in groups.items():
    if len(lst) > 1:
        for s, r in lst:
            role = 'production' if r['_path'].rstrip('/').endswith('production') else 'root'
            r['_dup'] = {'id': f"{key[0].split('/')[-1]}_{key[1]}", 'role': role}
        paired += len(lst)

# write back every shard (idempotent: rewrite all)
written = 0
for s, recs in shard_data.items():
    tmp = s + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(recs, f, ensure_ascii=False)
    os.replace(tmp, s)
    written += sum(1 for r in recs if '_dup' in r)

print(f"paired records: {paired} | shards rewritten: {len(shards)} | _dup written: {written}")