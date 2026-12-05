import asyncio

import pytest

from telegram_library.metadata import Metadata, identify

ROW = {"id": 5, "title": "The.Matrix.1999.1080p.mkv", "mime": "video/x-matroska"}


def test_identify_normalizes_release_and_episode():
    assert identify(ROW["title"]) == ("", "The Matrix", "1999", None)
    assert identify("Example.Show.S02E03.1080p.mkv") == ("", "Example Show", "", (2, 3))
    assert identify("Film.tt0133093.mkv")[0] == "tt0133093"


class FakeSession:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def get(self, url, *, params, allow_redirects):
        assert url == "https://www.omdbapi.com/" and not allow_redirects
        self.calls.append(params)
        value = next(self.responses)

        class Response:
            status = 200

            async def __aenter__(self):
                if isinstance(value, Exception):
                    raise value
                return self

            async def __aexit__(self, *args):
                pass

            async def json(self):
                await asyncio.sleep(0)
                return value
        return Response()

    async def close(self):
        pass


def test_lookup_coalesces_and_caches_valid_match_without_exposing_key():
    async def run():
        metadata = Metadata("private-key")
        metadata.session = FakeSession(
            {"Search": [{"Title": "The Matrix", "Year": "1999", "imdbID": "tt0133093"}]},
            {"Response": "True", "Title": "<b>The Matrix</b>", "imdbID": "tt0133093",
             "Poster": "javascript:alert(1)", "Plot": "N/A"},
        )
        first, second = await asyncio.gather(metadata.resolve(ROW), metadata.resolve(ROW))
        assert first == second == {"title": "<b>The Matrix</b>", "imdbId": "tt0133093"}
        assert await metadata.resolve(ROW) == first
        assert len(metadata.session.calls) == 2
        assert metadata.session.calls[0]["y"] == "1999"
        assert "private-key" not in str(first)
        await metadata.close()
    asyncio.run(run())


@pytest.mark.parametrize("failure", [TimeoutError(), {"Response": "False", "Error": "Invalid API key!"}])
def test_provider_failure_does_not_expose_credentials_and_backs_off(failure):
    async def run():
        metadata = Metadata("private-key")
        metadata.session = FakeSession(failure)
        assert await metadata.resolve(ROW) == {}
        assert await metadata.resolve({**ROW, "title": "Different.mkv"}) == {}
        assert len(metadata.session.calls) == 1
        assert await Metadata("").resolve(ROW) == {}
        await metadata.close()
    asyncio.run(run())


def test_ambiguous_lookup_can_be_resolved_with_manual_override():
    async def run():
        metadata = Metadata("key")
        metadata.session = FakeSession({"Search": [
            {"Title": "The Matrix", "Year": "1999", "imdbID": "tt0133093"},
            {"Title": "The Matrix", "Year": "1999", "imdbID": "tt0233093"},
        ]})
        assert await metadata.resolve(ROW) == {}
        metadata.overrides["5"] = "tt0133093"
        metadata.session = FakeSession({"Response": "True", "Title": "The Matrix", "imdbID": "tt0133093"})
        assert (await metadata.resolve(ROW))["imdbId"] == "tt0133093"
        assert metadata.session.calls[0]["i"] == "tt0133093"
        await metadata.close()
    asyncio.run(run())

def test_release_prefix_cleanup():
    assert identify("Movies4u_Dorothy_2026_1080p_NF_WEBDL.mkv")[1:3] == ("Dorothy", "2026")
    assert identify("Thellakaagitham 2026 - 720p - WEB-DL - x264 - Telugu - DDP 5.mkv")[1:3] == ("Thellakaagitham", "2026")

def test_telegram_uploader_prefixes():
    assert identify("@TG_Movies4u_Dorothy_2026_1080p.mkv")[1] == "Dorothy"
    assert identify("@UHD123_Batman_2022_1080p.mkv")[1] == "Batman"


def test_reported_filenames_and_conservative_matching():
    from telegram_library.metadata import choose_match
    assert identify("UHD123.Bahubali.2.2017 .1080p.Telugu.Part1.mkv")[1:3] == ("Bahubali 2", "2017")
    assert identify("TG_Movies4u_Dorothy_2026 _1080p_NF_WEBDL_Telug")[1:3] == ("Dorothy", "2026")
    good = {"title":"Baahubali 2: The Conclusion","release_date":"2017-04-28"}
    bad = {"title":"Baahubali: The Beginning","release_date":"2015-07-10"}
    assert choose_match([bad,good],"Bahubali 2","2017") == good
    assert choose_match([good,dict(good)],"Bahubali 2","2017") is None
    assert choose_match([bad],"Bahubali 2","2017") is None
