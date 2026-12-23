"""READ-ONLY: print the Dropbox folder structure the collateral hub will pull from.

Lists folder and file names only. Changes nothing, downloads nothing.
Run on the server (same .env as the roster):
    python dropbox_tree.py > dropbox_tree.txt
"""
import json
import re
import sys

try:
    from services.roster_dropbox import _call, _headers, DropboxError
except ImportError:  # in case roster_dropbox.py sits somewhere else
    from roster_dropbox import _call, _headers, DropboxError

API = "https://api.dropboxapi.com/2/files/"
MAX_FILES_SHOWN = 25   # per folder, so the output stays readable
MAX_DEPTH = 5          # levels below "5 - marketing"


def list_folder(path: str) -> list[dict]:
    body = json.dumps({"path": path, "recursive": False, "limit": 2000}).encode()
    raw, _ = _call(API + "list_folder", _headers({"Content-Type": "application/json"}), body)
    data = json.loads(raw)
    entries = data.get("entries", [])
    while data.get("has_more"):
        body = json.dumps({"cursor": data["cursor"]}).encode()
        raw, _ = _call(API + "list_folder/continue", _headers({"Content-Type": "application/json"}), body)
        data = json.loads(raw)
        entries += data.get("entries", [])
    return sorted(entries, key=lambda e: (e[".tag"] != "folder", e["name"].lower()))


def tree(path: str, depth: int, indent: str = "    ") -> None:
    try:
        entries = list_folder(path)
    except DropboxError as e:
        print(f"{indent}!! cannot open: {e}")
        return
    folders = [e for e in entries if e[".tag"] == "folder"]
    files = [e for e in entries if e[".tag"] == "file"]
    for f in folders:
        print(f"{indent}[{f['name']}]")
        if depth > 1:
            tree(f["path_display"], depth - 1, indent + "    ")
    for f in files[:MAX_FILES_SHOWN]:
        print(f"{indent}{f['name']}  ({f.get('server_modified', '')[:10]})")
    if len(files) > MAX_FILES_SHOWN:
        print(f"{indent}... and {len(files) - MAX_FILES_SHOWN} more files")


def main() -> None:
    print("=== Top level of the team Dropbox ===")
    root = list_folder("")
    for e in root:
        if e[".tag"] == "folder":
            print(f"  [{e['name']}]   path: {e['path_display']}")

    hotels = [e for e in root if e[".tag"] == "folder" and re.match(r"^\s*[123]\s*[-.]", e["name"])]
    if not hotels:
        print("\n!! No top-level folders starting with 1, 2 or 3 were found. Send me the list above.")
        return

    for h in hotels:
        print(f"\n=== {h['path_display']} ===")
        inside = list_folder(h["path_display"])
        mk = [e for e in inside if e[".tag"] == "folder" and "marketing" in e["name"].lower()]
        if not mk:
            print("  !! no 'marketing' folder here. Its folders are:")
            for e in inside:
                if e[".tag"] == "folder":
                    print(f"    [{e['name']}]")
            continue
        for m in mk:
            print(f"  [{m['name']}]   path: {m['path_display']}")
            tree(m["path_display"], MAX_DEPTH)


if __name__ == "__main__":
    try:
        main()
    except DropboxError as e:
        sys.exit(f"Dropbox error: {e}")