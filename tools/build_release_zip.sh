#!/usr/bin/env bash
# Build download/seven-seconds.zip for the Claude app (Settings > Capabilities > Skills).
# Top folder is exactly seven-seconds/ with SKILL.md, LICENSE, scripts/ and samples/.
# No tests, examples, media or caches. Fixed timestamps, so the zip is reproducible.
# Usage: bash tools/build_release_zip.sh
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p download
python3 - <<'PY'
import zipfile
from pathlib import Path

NAME = "seven-seconds"
STAMP = (2026, 12, 20, 8, 0, 0)
files = ["SKILL.md", "LICENSE"]
files += sorted(str(p) for p in Path("scripts").glob("*.py"))
files += [f"samples/{n}" for n in ("after.txt", "before.txt", "before.pdf",
                                    "before-fixed.txt", "job.txt", "linkedin.txt")]
missing = [f for f in files if not Path(f).is_file()]
if missing:
    raise SystemExit(f"error: missing files: {missing}")

out = Path("download") / f"{NAME}.zip"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    def add_dir(d):
        info = zipfile.ZipInfo(f"{NAME}/{d}/" if d else f"{NAME}/", STAMP)
        info.external_attr = 0o40755 << 16
        z.writestr(info, b"")
    add_dir("")
    done = set()
    for f in files:
        parent = str(Path(f).parent)
        if parent != "." and parent not in done:
            add_dir(parent)
            done.add(parent)
        info = zipfile.ZipInfo(f"{NAME}/{f}", STAMP)
        info.external_attr = (0o755 if f.endswith(".py") else 0o644) << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, Path(f).read_bytes())
print(f"Built {out} ({len(files)} files)")
PY
