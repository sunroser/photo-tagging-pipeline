#!/usr/bin/env python3
"""
Nightly photo tagging worker for Iceland photo groups.
- Processes JPG and HEIC files from NAS /Photos/2026_Jun_Iceland/
- Tags via :8081 (qwen4-35b-a3b-ud-iq4xs)
- Writes results to local _site/data/<group>/dayNN.json
- Hard stop at 06:00, resumes next night from progress file
- Progress tracked in _site/.tagging_progress.json
"""
import os
import sys
import json
import re
import time
import base64
import urllib.request
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

# Config
API_KEY = None  # Set in main()

NAS_HOST = "192.168.2.39"
NAS_USER = "dave"  # from kashilu-nas skill
NAS_PASS = None  # loaded from skill

# Group config: override via argv[2], default Iceland
GROUP = sys.argv[2] if len(sys.argv) > 2 else "2026_Jun_Iceland"
NAS_BASE = f"/Photos/{GROUP}"
LOCAL_SITE = "/home/dave/photo_tagging/_site"  # persistent; NOT Hermes scratch (72h prune)
# Progress file per group (Iceland keeps legacy name; other groups get own file)
PROGRESS_FILE = f"{LOCAL_SITE}/.tagging_progress.json" if GROUP == "2026_Jun_Iceland" else f"{LOCAL_SITE}/.tagging_progress_{GROUP}.json"
API_URL = "http://127.0.0.1:8081/v1/chat/completions"
MODEL = "qwen4-35b-a3b-ud-iq4xs"

PROMPT = """看图，说清楚有什么，色彩，构图，以及你的看法。

同时返回一个 JSON 对象，结构如下：
{
  "zh": {
    "summary": "一行中文摘要(≤15字)",
    "desc": "你的完整中文分析（自然分段，用【画面内容】【色彩】【构图】【我的看法】作为段头）",
    "keywords": ["6个中文关键词"]
  },
  "en": {
    "summary": "one-line English summary (≤10 words)",
    "desc": "Your full analysis in English (natural paragraphs, use [Scene] [Colors] [Composition] [My take] as section headers)",
    "keywords": ["6 English keywords"]
  },
  "tags": ["通用标签，中英文均可"]
}
No markdown, no explanation, just the JSON."""

# Load NAS credentials from skill
def load_nas_creds():
    """Load NAS FTP credentials from ~/.hermes/nas_creds via skill's parse_creds."""
    sys.path.insert(0, os.path.expanduser("~/.hermes/skills/productivity/kashilu-nas/scripts"))
    from _core import parse_creds
    creds = parse_creds()
    return creds["USER"], creds["PASS"]

def list_nas_jpgs():
    """List all JPG and HEIC files in NAS group directory (recursive)."""
    from ftplib import FTP
    user, pwd = load_nas_creds()
    all_files = []
    
    with FTP(NAS_HOST) as ftp:
        ftp.login(user, pwd)
        ftp.encoding = 'utf-8'
        ftp.sendcmd('OPTS UTF8 ON')
        
        def walk_dir(path):
            ftp.cwd(path)
            for entry in ftp.nlst():
                full_path = f"{path}/{entry}" if path != "/" else entry
                try:
                    # Try to list as directory
                    ftp.cwd(full_path)
                    ftp.cwd(path)  # Go back
                    walk_dir(full_path)  # Recursive
                except:
                    # Not a directory, check if JPG or HEIC
                    # Skip AppleDouble metadata files (._name, 4KB stubs with real extensions)
                    if entry.startswith('._') or entry == '.DS_Store':
                        continue
                    if entry.lower().endswith(('.jpg', '.jpeg', '.heic')):
                        all_files.append((path, entry))
        
        walk_dir(NAS_BASE)
    
    return sorted(all_files)

def download_and_resize(remote_path, remote_name, local_path):
    """Download JPG/HEIC from NAS and resize to 1024px."""
    from ftplib import FTP
    from PIL import Image
    user, pwd = load_nas_creds()
    remote = f"{remote_path}/{remote_name}"
    local_tmp = local_path + ".orig"
    
    with FTP(NAS_HOST) as ftp:
        ftp.login(user, pwd)
        ftp.encoding = 'utf-8'
        ftp.sendcmd('OPTS UTF8 ON')
        with open(local_tmp, "wb") as f:
            ftp.retrbinary(f"RETR {remote}", f.write)
    
    try:
        if remote_name.lower().endswith(('.heic', '.hif')):
            import pillow_heif
            pillow_heif.register_heif_opener()
        img = Image.open(local_tmp)
        img.thumbnail((1024, 1024))
        img.save(local_path, "JPEG", quality=85)
        os.remove(local_tmp)
    except ImportError:
        os.rename(local_tmp, local_path)
    return local_path

def parse_json_content(content):
    """Parse model output as JSON, with fallbacks for malformed output."""
    # 1. Direct parse
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass
    # 2. Extract from ```json ... ``` fence
    m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', content, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    # 3. Extract outermost { ... } greedily
    start = content.find('{')
    end = content.rfind('}')
    if start != -1 and end > start:
        try:
            return json.loads(content[start:end+1])
        except json.JSONDecodeError:
            pass
    return None

def tag_one(remote_path, remote_name, max_retries=2):
    """Tag a single photo with retry on JSON parse failure.
    Returns (name, result_dict) or (name, error_str)."""
    local_path = f"/tmp/tag_{os.path.basename(remote_path)}_{os.getpid()}_{id(remote_name)}"
    last_err = None
    for attempt in range(max_retries):
        try:
            download_and_resize(remote_path, remote_name, local_path)
            with open(local_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode()
            
            payload = {
                "model": MODEL,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": PROMPT},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
                    ]
                }],
                "max_tokens": 2000,
                "temperature": 0.3
            }
            
            req = urllib.request.Request(
                API_URL,
                data=json.dumps(payload).encode(),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {API_KEY}"
                }
            )
            
            with urllib.request.urlopen(req, timeout=120) as resp:
                result = json.loads(resp.read())
                content = result["choices"][0]["message"]["content"]
                tagged = parse_json_content(content)
                if tagged is None:
                    last_err = f"JSON parse failed (attempt {attempt+1}): {content[:100]}"
                    continue
                tagged["_file"] = remote_name
                tagged["_path"] = remote_path
                return (remote_name, tagged)
        except Exception as e:
            last_err = str(e)
        finally:
            for p in (local_path, local_path + ".orig"):
                if os.path.exists(p):
                    os.remove(p)
    return (remote_name, f"FAILED after {max_retries} retries: {last_err}")

def load_progress():
    """Load tagging progress from file."""
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE) as f:
            return json.load(f)
    return {"tagged": [], "failed": []}

def save_progress(progress):
    """Save tagging progress to file."""
    with open(PROGRESS_FILE, "w") as f:
        json.dump(progress, f, indent=2)

def should_stop():
    """Hard cutoff at 06:00. Enforced only during the 00:00-06:00 tagging window.
    Manual runs started 06:00-23:59 skip the cutoff so daytime tests are never killed."""
    now = datetime.now()
    hour = now.hour
    # Tagging window: 00:00 <= now <= 06:00 (inclusive of 06:00 = stop)
    if 0 <= hour <= 6:
        # At 06:00 sharp or later within the window: stop
        return hour >= 6
    # Outside window (07:00-23:59): no cutoff, for manual/testing runs
    return False

def parse_day_from_path(remote_path):
    """Extract day number from subdirectory name.
    Iceland: '2026_Jun_24_Iceland_Day05_Drone' -> 'day05'
    Japan:   '2025_Oct_10_天守阁_Z9' -> 'day10' (from date segment)
    """
    # Try Iceland pattern first (DayNN)
    m = re.search(r'Day(\d+)', remote_path)
    if m:
        return f"day{m.group(1)}"
    # Fallback: extract date from YYYY_Mon_DD pattern
    m = re.search(r'\d{4}_\w+_(\d+)', remote_path)
    if m:
        return f"day{int(m.group(1)):02d}"
    return "day00"

def main():
    global API_KEY
    API_KEY = sys.argv[1] if len(sys.argv) > 1 else None
    if not API_KEY:
        print("ERROR: API key required as argv[1]")
        sys.exit(1)
    
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Starting tagging worker for {GROUP}")
    
    # List all JPGs
    all_files = list_nas_jpgs()
    print(f"Found {len(all_files)} JPG files")
    
    # Load progress
    progress = load_progress()
    tagged_set = set(tuple(x) for x in progress["tagged"])
    failed_set = set(tuple(x) for x in progress["failed"])
    
    # Filter untagged files
    todo = [(p, f) for p, f in all_files if (p, f) not in tagged_set and (p, f) not in failed_set]
    print(f"Already tagged: {len(tagged_set)}, failed: {len(failed_set)}, todo: {len(todo)}")
    
    # Optional LIMIT via argv[3] (test runs)
    LIMIT = int(sys.argv[3]) if len(sys.argv) > 3 else None
    if LIMIT:
        todo = todo[:LIMIT]
        print(f"[TEST MODE] Limiting to {LIMIT} files")

    if not todo:
        print("All files already processed. Exiting.")
        return
    
    # Prepare output dir
    output_dir = f"{LOCAL_SITE}/data/{GROUP}"
    os.makedirs(output_dir, exist_ok=True)
    
    # Group todo by day, load existing results per day
    day_results = {}  # day -> list of records
    day_files = {}    # day -> output file path
    for path, fname in todo:
        day = parse_day_from_path(path)
        if day not in day_files:
            out_file = f"{output_dir}/{day}.json"
            day_files[day] = out_file
            day_results[day] = []
            if os.path.exists(out_file):
                with open(out_file) as f:
                    day_results[day] = json.load(f)
    
    # Process files
    start_time = time.time()
    processed = 0
    errors = 0
    
    for i, (path, fname) in enumerate(todo):
        if should_stop():
            print(f"[{datetime.now().strftime('%H:%M:%S')}] 06:00 cutoff reached. Stopping.")
            break
        
        day = parse_day_from_path(path)
        print(f"[{i+1}/{len(todo)}] {day}/{fname}...", end=" ", flush=True)
        name, result = tag_one(path, fname)
        
        if isinstance(result, str):
            print(f"ERROR: {result[:50]}")
            progress["failed"].append([path, name])
            errors += 1
        else:
            print(f"OK ({time.time()-start_time:.1f}s)")
            day_results[day].append(result)
            progress["tagged"].append([path, name])
            processed += 1
        
        # Save progress every 10 files
        if (i + 1) % 10 == 0:
            save_progress(progress)
            for day, results in day_results.items():
                with open(day_files[day], "w") as f:
                    json.dump(results, f, ensure_ascii=False, indent=2)
    
    # Final save
    save_progress(progress)
    for day, results in day_results.items():
        with open(day_files[day], "w") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
    
    elapsed = time.time() - start_time
    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Done: {processed} tagged, {errors} errors in {elapsed:.1f}s")
    print(f"Output files: {list(day_files.values())}")

if __name__ == "__main__":
    main()