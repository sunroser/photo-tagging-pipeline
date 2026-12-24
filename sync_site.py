#!/usr/bin/env python3
"""Sync local _site/ to NAS /Photos/_site/ (incremental).
- Rebuilds groups.json first (build_groups.py)
- Uploads index.html, data/*.json, thumbs/** (skip identical size)
- Verifies byte size after each upload batch
Usage: python3 sync_site.py [--dry-run]
"""
import os, sys, json, glob, time, hashlib, io
sys.path.insert(0, os.path.expanduser("~/.hermes/skills/productivity/kashilu-nas/scripts"))
from _core import parse_creds
from ftplib import FTP

SITE = "/home/dave/photo_tagging/_site"
NAS_DIR = "/web/photo-ai-search"
CREDS = parse_creds()
DRY = "--dry-run" in sys.argv

def mktree(ftp, path):
    parts = path.strip("/").split("/")
    cur = ""
    for p in parts:
        cur += "/" + p
        try:
            ftp.cwd(cur)
        except Exception:
            try:
                ftp.mkd(cur)
            except Exception:
                pass

def main():
    # 1. rebuild groups.json
    os.system("python3 /home/dave/photo_tagging/build_groups.py")

    # 2. collect local files as (local_path, nas_relative_path) pairs.
    #    NOTE: groups.json is fetched by the frontend from the SITE ROOT, but its
    #    local copy lives in data/ — so it maps to root, not data/. Getting this
    #    wrong silently leaves a stale root copy on the NAS (hit 2026-12-24).
    pairs = [(f"{SITE}/index.html", "index.html")]
    if os.path.exists(f"{SITE}/config.json"):
        pairs.append((f"{SITE}/config.json", "config.json"))
    if os.path.exists(f"{SITE}/data/groups.json"):
        pairs.append((f"{SITE}/data/groups.json", "groups.json"))
    for lp in sorted(glob.glob(f"{SITE}/data/**/*.json", recursive=True)):
        if os.path.basename(lp) == "groups.json":
            continue
        pairs.append((lp, os.path.relpath(lp, SITE)))
    for lp in sorted(glob.glob(f"{SITE}/thumbs/**/*_thumb.jpg", recursive=True)):
        pairs.append((lp, os.path.relpath(lp, SITE)))
    files = pairs
    print(f"local files: {len(files)}")

    uploaded = skipped = errored = 0
    t0 = time.time()
    with FTP("192.168.2.39") as ftp:
        ftp.login(CREDS["USER"], CREDS["PASS"])
        ftp.encoding = "utf-8"
        ftp.sendcmd("OPTS UTF8 ON")
        mktree(ftp, NAS_DIR)
        for i, (lp, rel) in enumerate(files, 1):
            rp = f"{NAS_DIR}/{rel}"
            lsize = os.path.getsize(lp)
            try:
                ftp.cwd(os.path.dirname(rp))
                try:
                    rsize = ftp.size(os.path.basename(rp))
                except Exception:
                    rsize = None
            except Exception:
                mktree(ftp, os.path.dirname(rp))
                ftp.cwd(os.path.dirname(rp))
                rsize = None
            # size-equality is NOT proof of identical content (same-size different
            # content slipped through twice: 2026-12-23 and 2026-12-24). Compare md5.
            if not DRY and rsize == lsize:
                lmd5 = hashlib.md5(open(lp, "rb").read()).hexdigest()
                rbuf = io.BytesIO()
                try:
                    ftp.retrbinary(f"RETR {os.path.basename(rp)}", rbuf.write)
                    if hashlib.md5(rbuf.getvalue()).hexdigest() == lmd5:
                        skipped += 1
                        continue
                except Exception:
                    pass  # fall through and re-upload
            if DRY:
                print(f"  would upload: {rel} ({lsize}B)")
                continue
            try:
                with open(lp, "rb") as f:
                    ftp.storbinary(f"STOR {os.path.basename(rp)}", f)
                vsize = ftp.size(os.path.basename(rp))
                if vsize == lsize:
                    uploaded += 1
                else:
                    errored += 1
                    print(f"  VERIFY FAIL {rel}: local {lsize} vs nas {vsize}")
            except Exception as e:
                errored += 1
                print(f"  ERR {rel}: {str(e)[:60]}")
            if i % 500 == 0:
                print(f"[{time.strftime('%H:%M:%S')}] {i}/{len(files)} "
                      f"(up {uploaded}, skip {skipped}, err {errored})", flush=True)
    print(f"DONE: uploaded {uploaded}, skipped {skipped}, errors {errored} "
          f"in {(time.time()-t0)/60:.1f}min" + (" [DRY RUN]" if DRY else ""))

if __name__ == "__main__":
    main()