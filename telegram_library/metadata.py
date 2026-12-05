"""Optional, bounded server-side OMDb lookup."""

import asyncio
from collections import OrderedDict
from pathlib import Path
from difflib import SequenceMatcher
import json
import sqlite3
import re
import os
import time
from urllib.parse import urlsplit

import aiohttp

IMDB = re.compile(r"tt[0-9]{7,10}", re.I)
YEAR = re.compile(r"(?<![0-9])(?:19|20)[0-9]{2}(?![0-9])")
RELEASE = re.compile(r"\b(?:[48]k|[0-9]{3,4}p|web[ ._-]?dl|webrip|bluray|x26[45]|h26[45]|hevc|hdr|aac)\b", re.I)
EPISODE = re.compile(r"\bs([0-9]{1,3})[ ._-]*e([0-9]{1,4})\b", re.I)
FIELDS = dict(Title="title", Year="year", Genre="genre", Runtime="runtime", imdbRating="rating",
              Plot="description", Actors="cast", Poster="poster", imdbID="imdbId")


def normalized(value):
    return " ".join(re.findall(r"[^\W_]+", value.casefold()))


def identify(filename, override=None):
    name = re.sub(r"\.(?:mkv|mp4|avi|mov|webm|m4v|ts)$", "", filename, flags=re.I).replace("_", " ").replace(".", " ")
    name = re.sub(r"^\s*(?:(?:@\s*)?(?:tg\b|telegram\b|movies4u\b|movierulz\b|ibomma\b|moviezwap\b|uhd\d+\b|www\b)[\s@\-\[\]]*)+", "", name, flags=re.I)
    explicit = IMDB.search(name)
    episode = EPISODE.search(name)
    name = name[:episode.start()] if episode else name
    name = RELEASE.split(name, maxsplit=1)[0]
    name = IMDB.sub('', name)
    years = list(YEAR.finditer(name))
    year = years[-1] if years and years[-1].start() > 0 else None
    release_year = year.group() if year else ""
    name = (name[:year.start()] if year else name).strip(" -[]()")
    name = re.sub(r"\s+(?:part\s*\d+|telugu|tamil|hindi|malayalam|kannada|dual audio)$", "", name, flags=re.I).strip()
    return (override or (explicit.group().lower() if explicit else ""), name, release_year,
            (int(episode[1]), int(episode[2])) if episode else None)


def title_score(query, candidate):
    a, b = normalized(query), normalized(candidate)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    # Preserve sequel numbers; compare the main title before a subtitle.
    head = normalized(re.split(r"[:–—]", candidate, maxsplit=1)[0])
    def compact(value):
        return re.sub(r"(.)\1+", r"\1", value.replace(" ", ""))
    if re.findall(r"\d+", a) != re.findall(r"\d+", head):
        return 0.0
    if a == head or compact(a) == compact(head):
        return 0.96
    if len(a) < 7:
        return 0.0
    return 0.94 * SequenceMatcher(None, a, head).ratio()


def choose_match(items, name, year, tv=False):
    date = "first_air_date" if tv else "release_date"
    fields = ("name", "original_name") if tv else ("title", "original_title")
    ranked = []
    for item in items:
        actual = str(item.get(date) or "")[:4]
        score = max(title_score(name, str(item.get(f) or "")) for f in fields)
        if year:
            if not actual.isdigit() or abs(int(actual)-int(year)) > 1:
                continue
            if actual != year:
                if score != 1.0:
                    continue
                score -= 0.07
        if score >= (0.90 if year else 0.96):
            ranked.append((score, item))
    ranked.sort(key=lambda x:x[0], reverse=True)
    if not ranked or (len(ranked)>1 and ranked[0][0]-ranked[1][0]<0.045):
        return None
    return ranked[0][1]


class ProviderUnavailable(Exception):
    pass


class Metadata:
    def __init__(self, key, overrides=None):
        self.key = key
        self.tmdb_token = os.getenv('TMDB_ACCESS_TOKEN', '').strip()
        self.overrides = overrides or {}
        self.cache = OrderedDict()
        self.pending = {}
        self.slots = asyncio.Semaphore(3)
        self.retry_at = 0
        self.session = None
        self.manual = {}
        self.disk = None

    def enable_cache(self, directory):
        self.disk = sqlite3.connect(Path(directory) / "metadata-cache.db")
        self.disk.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, expires REAL, data TEXT)")
        self.disk.commit()

    async def request(self, **params):
        if time.monotonic() < self.retry_at:
            raise ProviderUnavailable
        if self.session is None:
            self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4))
        try:
            async with self.session.get("https://www.omdbapi.com/", params={**params, "apikey": self.key},
                                        allow_redirects=False) as response:
                if response.status == 429:
                    self.retry_at = time.monotonic() + 3600
                if response.status != 200:
                    raise ProviderUnavailable
                data = await response.json()
            if not isinstance(data, dict):
                raise ProviderUnavailable
            if data.get("Response") == "False" and any(word in str(data.get("Error", "")).lower()
                                                       for word in ("key", "limit", "quota")):
                raise ProviderUnavailable
            return data
        except (aiohttp.ClientError, TimeoutError, ValueError, ProviderUnavailable):
            self.retry_at = max(self.retry_at, time.monotonic() + 60)
            raise ProviderUnavailable from None

    async def omdb_lookup(self, key):
        async with self.slots:
            imdb_id, name, year, episode = key
            try:
                if not imdb_id:
                    if not name:
                        return {}
                    params = {"s": name, "type": "series" if episode else "movie"}
                    if year:
                        params["y"] = year
                    results = await self.request(**params)
                    # A truncated result set cannot establish a unique match.
                    candidates = results.get("Search", [])
                    if not isinstance(candidates, list) or not str(results.get("totalResults", len(candidates))).isdigit():
                        return {}
                    if int(results.get("totalResults", len(candidates))) > len(candidates):
                        return {}
                    matches = {x.get("imdbID") for x in candidates if isinstance(x, dict)
                               and normalized(str(x.get("Title", ""))) == normalized(name)
                               and (not year or str(x.get("Year", "")).startswith(year))
                               and IMDB.fullmatch(str(x.get("imdbID", "")))}
                    if len(matches) != 1:
                        return {}
                    imdb_id = matches.pop()
                params = {"i": imdb_id, "plot": "full"}
                if episode and not key[0]:
                    params.update(Season=episode[0], Episode=episode[1])
                data = await self.request(**params)
            except ProviderUnavailable:
                return {}
            if data.get("Response") != "True" or not IMDB.fullmatch(str(data.get("imdbID", ""))):
                return {}
            values = {field: data[source][:4000] for source, field in FIELDS.items()
                      if isinstance(data.get(source), str) and data[source] not in {"", "N/A"}}
            if "poster" in values:
                try:
                    url = urlsplit(values["poster"])
                    valid = url.scheme == "https" and url.hostname and not url.username and not url.password
                except ValueError:
                    valid = False
                if not valid:
                    values.pop("poster")
            return values

    async def diagnostics(self):
        status = {"tmdb": "not configured", "omdb": "not configured"}
        if self.tmdb_token:
            try:
                data = await self.tmdb_request("configuration")
                status["tmdb"] = "connected" if data.get("images") else "request rejected"
            except (aiohttp.ClientError, TimeoutError, ValueError):
                status["tmdb"] = "network or response error"
        if self.key:
            try:
                data = await self.request(i="tt0133093")
                status["omdb"] = "connected" if data.get("Response") == "True" else "request rejected"
            except ProviderUnavailable:
                status["omdb"] = "unavailable, invalid key, quota or cooldown"
        return status

    async def tmdb_request(self, path, **params):
        if self.session is None:
            self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4))
        async with self.session.get("https://api.themoviedb.org/3/" + path,
                                    params=params, headers={"Authorization": "Bearer " + self.tmdb_token},
                                    allow_redirects=False) as response:
            if response.status != 200:
                return {}
            return await response.json()

    async def tmdb_lookup(self, key):
        imdb_id, name, year, episode = key
        if not imdb_id and not name:
            return {}
        try:
            async with self.slots:
                tv = bool(episode)
                if imdb_id:
                    found = await self.tmdb_request("find/" + imdb_id, external_source="imdb_id")
                    candidates = [(False,x) for x in found.get("movie_results", [])] + [(True,x) for x in found.get("tv_results", [])]
                    if len(candidates) != 1:
                        return {}
                    tv, item = candidates[0]
                else:
                    kind = "tv" if tv else "movie"
                    params = {"query": name, "include_adult": "false"}
                    if year:
                        params["first_air_date_year" if tv else "year"] = year
                    result = await self.tmdb_request("search/" + kind, **params)
                    item = choose_match(result.get("results", []), name, year, tv)
                    if item is None:
                        params.pop("year", None)
                        params.pop("first_air_date_year", None)
                        # Search shorter variants only with a year to constrain matches.
                        queries = [name]
                        if year and len(name.split()) > 1:
                            queries.append(name.split()[0])
                        candidates = {}
                        for query in queries:
                            result = await self.tmdb_request("search/" + kind, **{**params,"query":query})
                            for candidate in result.get("results", []):
                                candidates[candidate["id"]] = candidate
                        item = choose_match(candidates.values(), name, year, tv)
                    if item is None:
                        return {}
                details = await self.tmdb_request(("tv/" if tv else "movie/") + str(int(item["id"])), append_to_response="credits,external_ids")
                item = {**item, **details}
                values = {"title": item.get("title") or item.get("name"), "year": (item.get("release_date") or item.get("first_air_date") or "")[:4],
                          "description": item.get("overview"),
                          "genre": ", ".join(x["name"] for x in item.get("genres", [])),
                          "runtime": str(item["runtime"]) + " min" if item.get("runtime") else "",
                          "cast": ", ".join(x["name"] for x in item.get("credits", {}).get("cast", [])[:5]),
                          "imdbId": item.get("imdb_id") or item.get("external_ids", {}).get("imdb_id")}
                for source, target, size in [("poster_path", "poster", "w500"), ("backdrop_path", "backdrop", "w1280")]:
                    path = item.get(source)
                    if isinstance(path, str) and re.fullmatch(r"/[A-Za-z0-9_.-]+", path):
                        values[target] = "https://image.tmdb.org/t/p/" + size + path
                return {k: v for k, v in values.items() if isinstance(v, str) and v}
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError, KeyError):
            return {}

    async def lookup(self, key):
        result = await self.tmdb_lookup(key) if self.tmdb_token else {}
        if self.key and (not result.get("poster") or not result.get("description")):
            imdb = result.get("imdbId")
            other = await self.omdb_lookup((imdb, *key[1:]) if imdb else key)
            return {**other, **result}
        return result

    async def resolve(self, row):
        override = self.manual.get(str(row["id"])) or self.overrides.get(str(row["id"]))
        if not (self.key or self.tmdb_token) or (not override and not row["mime"].startswith("video/") and not row.get("playback_id")):
            return {}
        key = identify(row["title"], override)
        cached = self.cache.get(key)
        if cached and cached[0] > time.monotonic():
            self.cache.move_to_end(key)
            return cached[1]
        if self.disk is not None:
            row = self.disk.execute("SELECT data FROM metadata WHERE key=? AND expires>?", (json.dumps(key), time.time())).fetchone()
            if row:
                return json.loads(row[0])
        if key not in self.pending:
            if len(self.pending) >= 256 or (not self.tmdb_token and time.monotonic() < self.retry_at):
                return {}
            self.pending[key] = asyncio.create_task(self.fill(key))
        return await asyncio.shield(self.pending[key])

    async def fill(self, key):
        try:
            data = await self.lookup(key)
            if self.disk is not None and data.get("poster"):
                with self.disk:
                    self.disk.execute("DELETE FROM metadata WHERE expires<=?", (time.time(),))
                    self.disk.execute("INSERT OR REPLACE INTO metadata VALUES (?,?,?)", (json.dumps(key), time.time()+86400, json.dumps(data)))
            self.cache[key] = (time.monotonic() + (3600 if data else 60), data)
            self.cache.move_to_end(key)
            if len(self.cache) > 512:
                self.cache.popitem(last=False)
            return data
        finally:
            self.pending.pop(key, None)

    async def close(self):
        tasks = list(self.pending.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.session:
            await self.session.close()
        if self.disk is not None:
            self.disk.close()
            self.disk = None
