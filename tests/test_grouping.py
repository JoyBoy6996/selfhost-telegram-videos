from telegram_library.grouping import group_rows, select_groups

def row(i,title):
    return dict(id=i,title=title,mime="video/mp4",size=100)

def test_group_parts_and_variants():
    groups=group_rows([row(4,"Film.2020.1080p.Part2.mp4"),row(3,"Film.2020.720p.Part1.mp4"),row(2,"Film.2021.mp4")])
    assert len(groups)==2
    assert [f["id"] for f in groups[0]["files"]]==[3,4]
    assert select_groups(groups,saved={3})==groups[:1]
    assert select_groups(groups,before=4)==groups[1:]

def test_series_and_duplicate_uploads():
    groups=group_rows([row(4,"Show.S02E01.mp4"),row(3,"Show.S01E02.mp4"),row(2,"Show.S01E02.mp4")])
    assert len(groups)==1
    assert [f["id"] for f in groups[0]["files"]]==[3,2,4]
