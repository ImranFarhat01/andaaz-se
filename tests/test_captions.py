from andaaz.captions import parse_captions
from andaaz.fusion import finalize
from andaaz.rules import extract

VTT = """WEBVTT
Kind: captions
Language: hi

00:00:01.000 --> 00:00:04.000 align:start position:0%
नमस्ते<00:00:01.500><c> आज</c><c> हलवा</c>

00:00:03.990 --> 00:00:04.000 align:start position:0%
नमस्ते आज हलवा
 

00:00:04.000 --> 00:00:07.000 align:start position:0%
नमस्ते आज हलवा
एक<00:00:04.400><c> किलो</c><c> गाजर</c>

00:00:07.000 --> 00:00:10.000 align:start position:0%
एक किलो गाजर
चार बड़ा चम्मच घी
"""

SRT = """1
00:00:01,000 --> 00:00:04,000
दो कटोरी आटा

2
00:00:05,000 --> 00:00:08,000
एक चुटकी नमक
"""


def test_youtube_rolling_vtt(tmp_path):
    f = tmp_path / "clip.hi.vtt"
    f.write_text(VTT, encoding="utf-8")
    t = parse_captions(f)
    assert [s["text"] for s in t["segments"]] == ["नमस्ते आज हलवा", "एक किलो गाजर", "चार बड़ा चम्मच घी"]
    assert [s["t"] for s in t["segments"]] == [1.0, 4.0, 7.0]
    r = {i["key"]: i for i in finalize(extract(t), None)["ingredients"]}
    assert r["carrot"]["amount"] == 1000 and r["ghee"]["amount"] == 55


def test_srt(tmp_path):
    f = tmp_path / "clip.srt"
    f.write_text(SRT, encoding="utf-8")
    t = parse_captions(f)
    assert [s["t"] for s in t["segments"]] == [1.0, 5.0]
