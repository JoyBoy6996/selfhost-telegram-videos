from telegram_library.grouping import group_rows, select_groups

def test_filters_and_order():
    rows = [dict(id=3,title="Zebra.2024.1080p.Telugu.mp4",mime="video/mp4",size=1),
            dict(id=2,title="Alpha.2020.720p.Hindi.mp4",mime="video/mp4",size=1),
            dict(id=1,title="Zebra.2024.720p.Hindi.mp4",mime="video/mp4",size=1)]
    groups = group_rows(rows)
    assert [g["id"] for g in select_groups(groups, sort="az")] == [2,3]
    assert [g["id"] for g in select_groups(groups, quality="720p", language="hindi", year="2024")] == [3]
    assert not select_groups(groups, quality="1080p", language="hindi")
    assert [g["id"] for g in select_groups(groups, sort="az", offset=1, limit=1)] == [3]
    assert [g["id"] for g in select_groups(groups, query="zebra telugu")] == [3]
