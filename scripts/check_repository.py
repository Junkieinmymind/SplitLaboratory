"""Check the tracked tree, including files outside the Python packages."""

import ast
import csv
import json
import re
import subprocess
import tomllib
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def main():
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")[:-1]
    errors = []
    count = 0
    for name in files:
        path = ROOT / name
        raw = path.read_bytes()
        if b"\0" in raw:
            print(f"Binary asset: {name}")
            continue
        text = raw.decode("utf-8")
        for line, content in enumerate(text.splitlines(), 1):
            count += 1
            if re.match(r"^(<<<<<<< |=======|>>>>>>> )", content) or re.search(
                r"[\x01-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069\ufffd]", content
            ):
                errors.append(f"{name}:{line}: conflict marker or unexpected character")
            if path.suffix == ".md":
                for link in re.findall(r"\]\(([^) ]+)\)", content):
                    url = urlsplit(link)
                    if url.scheme or url.netloc or not url.path or url.path.startswith("/"):
                        continue
                    target = (path.parent / unquote(url.path)).resolve()
                    if not target.is_relative_to(ROOT) or not target.exists():
                        errors.append(f"{name}:{line}: missing {link}")
        if path.suffix == ".py":
            ast.parse(text, filename=name)
        elif path.suffix == ".json":
            json.loads(text)
        elif path.suffix == ".toml" or name == "uv.lock":
            tomllib.loads(text)
        elif path.suffix == ".csv":
            rows = list(csv.reader(text.splitlines()))
            if not rows or any(len(row) != len(rows[0]) for row in rows):
                errors.append(f"{name}: inconsistent CSV width")

    static = ROOT / "src/splitlab/static"
    html = (static / "index.html").read_text(encoding="utf-8")
    js = (static / "app.js").read_text(encoding="utf-8")
    ids = Counter(re.findall(r'\bid="([^"]+)"', html))
    referenced = set(re.findall(r'byId\("([^"]+)"\)', js) + re.findall(r'href="#([^"]+)"', html))
    for key in sorted(set(ids) | referenced):
        if ids[key] != 1:
            errors.append(f"Expected one HTML id {key!r}, found {ids[key]}")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Checked {len(files)} tracked paths, {count} text lines and {len(ids)} HTML IDs")


if __name__ == "__main__":
    main()
