"""Conservative catalogue grouping; never discard original uploads."""
import re
from telegram_library.metadata import identify, normalized

def group_rows(rows):
    groups = {}
    for row in rows:
        imdb, title, year, episode = identify(row["title"])
        video = row["mime"].startswith("video/") or bool(row.get("playback_id"))
        kind = "Series" if video and episode else "Movie" if video else "File"
        # Explicit part markers are grouped, but bare sequel numbers remain distinct.
        title = re.sub(r"\s+part\s*\d+$", "", title, flags=re.I).strip()
        name = normalized(title)
        key = (kind, name, year) if video and name else ("File", row["id"])
        group = groups.setdefault(key, {**row, "group_title": title or row["title"],
                                        "kind": kind, "files": []})
        part = re.search(r"\bpart[ ._-]*(\d+)\b", row["title"], re.I)
        group["files"].append({**row, "season": episode[0] if episode else None,
                               "episode": episode[1] if episode else None,
                               "part": int(part[1]) if part else None})
    for group in groups.values():
        group["files"].sort(key=lambda f: (f["season"] or 0, f["episode"] or 0, f["part"] or 0, -f["id"]))
    return list(groups.values())

def select_groups(groups, query="", before=None, kind="", saved=None, limit=48):
    query = normalized(query)
    return [g for g in groups if (before is None or g["id"] < before)
            and (not kind or g["kind"] == kind)
            and (saved is None or any(f["id"] in saved for f in g["files"]))
            and (not query or query in normalized(g["group_title"]) or
                 any(query in normalized(f["title"]) for f in g["files"]))][:limit]
