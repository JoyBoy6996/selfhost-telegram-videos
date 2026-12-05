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

def select_groups(groups, query="", before=None, kind="", saved=None, limit=48, *, sort="newest", quality="", language="", year="", offset=0):
    words = normalized(query).split()
    selected = []
    for g in groups:
        if before is not None and g["id"] >= before or kind and g["kind"] != kind:
            continue
        if saved is not None and not any(f["id"] in saved for f in g["files"]):
            continue
        if year and identify(g["title"])[2] != year:
            continue
        def matches(f):
            name = normalized(f["title"])
            searchable = normalized(g["group_title"]) + " " + name
            return (all(w in searchable for w in words)
                    and (not quality or quality in name.split())
                    and (not language or language in name.split()))
        if any(matches(f) for f in g["files"]):
            selected.append(g)
    if sort == "az":
        selected.sort(key=lambda g: (normalized(g["group_title"]), -g["id"]))
    elif sort == "za":
        selected.sort(key=lambda g: (normalized(g["group_title"]), g["id"]), reverse=True)
    elif sort == "oldest":
        selected.sort(key=lambda g: g["id"])
    else:
        selected.sort(key=lambda g: -g["id"])
    return selected[offset:offset+limit]
