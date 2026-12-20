from andaaz.fusion import finalize
from andaaz.rekognition_vision import events_from
from andaaz.rules import extract

TRANSCRIPT = {"segments": [
    {"t": 0.0, "end": 8.0, "text": "नमस्ते, आज हम गाजर का हलवा बनाएंगे। एक किलो गाजर ले लीजिए।"},
    {"t": 20.0, "end": 28.0, "text": "कढ़ाई में चार बड़ा चम्मच घी डालिए"},
    {"t": 95.0, "end": 103.0, "text": "अब आधा लीटर दूध डालें और पकने दें"},
    {"t": 300.0, "end": 306.0, "text": "चीनी एक कटोरी, और थोड़ी सी इलायची पाउडर"},
    {"t": 320.0, "end": 326.0, "text": "नमक स्वादानुसार, aur do chammach ghee phir se"},
]}


def _by_key(recipe):
    return {i["key"]: i for i in recipe["ingredients"]}


def test_extracts_amounts_before_and_after_names():
    raw = extract(TRANSCRIPT)
    r = _by_key(finalize(raw, None))
    assert r["carrot"]["amount"] == 1000
    assert r["ghee"]["amount"] == 55            # 4 tbsp x 15 ml x 0.91, first mention kept
    assert r["milk"]["amount"] == 500 and r["milk"]["amount_unit"] == "ml"
    assert r["sugar"]["amount"] == 128          # "चीनी एक कटोरी": amount after the name
    assert r["cardamom_powder"]["amount"] is None and r["cardamom_powder"]["confidence"] == "low"
    assert r["salt"]["amount"] is None
    assert r["carrot"]["t"] < 8 and 300 <= r["sugar"]["t"] <= 306


def test_video_confirms_speech():
    labels = [{"Timestamp": 4000, "Label": {"Name": "Carrot", "Confidence": 97.0}},
              {"Timestamp": 4000, "Label": {"Name": "Bowl", "Confidence": 90.0}},
              {"Timestamp": 98000, "Label": {"Name": "Milk", "Confidence": 80.0}},
              {"Timestamp": 150000, "Label": {"Name": "Almond", "Confidence": 92.0}},
              {"Timestamp": 160000, "Label": {"Name": "Person", "Confidence": 99.0}}]
    texts = [{"Timestamp": 99000, "TextDetection": {"DetectedText": "500 ml", "Type": "LINE"}}]
    ev = events_from(labels, texts)
    assert [e["ingredient"] for e in ev if e["ingredient"]] == ["carrot", "milk", "almonds"]
    assert any(e["on_screen_text"] == "500 ml" for e in ev)
    r = _by_key(finalize(extract(TRANSCRIPT, ev), ev))
    assert r["carrot"]["source"] == "both" and r["carrot"]["confidence"] == "high"
    assert r["ghee"]["confidence"] == "medium"
    assert r["almonds"]["source"] == "video" and r["almonds"]["confidence"] == "low"


def test_hinglish_transcript():
    t = {"segments": [{"t": 0, "end": 5, "text": "do katori atta aur ek chutki hing"}]}
    r = _by_key(finalize(extract(t), None))
    assert r["atta"]["amount"] == 159
    assert r["hing"]["amount"] == 0.24


def test_amount_split_across_caption_lines():
    t = {"segments": [{"t": 0, "end": 3, "text": "सबसे पहले लीजिए दो"},
                      {"t": 3, "end": 6, "text": "किलो गाजर"},
                      {"t": 30, "end": 33, "text": "गाजर को कद्दूकस कर लीजिए"}]}
    r = {i["key"]: i for i in finalize(extract(t), None)["ingredients"]}
    assert r["carrot"]["amount"] == 2000 and r["carrot"]["t"] >= 3


def test_later_mention_with_unit_beats_bare_number():
    t = {"segments": [{"t": 0, "end": 3, "text": "दो गाजर"}, {"t": 10, "end": 13, "text": "एक किलो गाजर लीजिए"}]}
    r = {i["key"]: i for i in finalize(extract(t), None)["ingredients"]}
    assert r["carrot"]["amount"] == 1000 and r["carrot"]["t"] < 3


def test_alternatives_and_negations_are_skipped():
    t = {"segments": [{"t": 0, "end": 5, "text": "मलाई वाली या बिना मलाई वाली कोई भी दूध"},
                      {"t": 6, "end": 9, "text": "अब दो कप दूध डालें"},
                      {"t": 10, "end": 15, "text": "आप इसमें पिस्ता नहीं डाले, आधी छोटी चम्मच इलायची का पाउडर डाल दें"}]}
    r = {i["key"]: i for i in finalize(extract(t), None)["ingredients"]}
    assert "cream" not in r and "milk" in r
    assert r["cardamom_powder"]["amount"] == 1.12    # 0.5 tsp x 5 ml x 0.45


def test_english_units_in_devanagari_across_lines():
    t = {"segments": [{"t": 0, "end": 3, "text": "हम इसमें सिर्फ टू टेबल"},
                      {"t": 3, "end": 6, "text": "स्पून शुद्ध घी डालेंगे और हाफ केजी गुड़"}]}
    r = {i["key"]: i for i in finalize(extract(t), None)["ingredients"]}
    assert r["ghee"]["amount"] == 27         # 2 tbsp = 27.3 g
    assert r["jaggery"]["amount"] == 500


def _seg(text):
    return {"segments": [{"t": 0.0, "end": 10.0, "text": text}]}


def test_stated_weight_beats_cup_measure():
    from andaaz.fusion import finalize
    r = finalize(extract(_seg("और अब इसमें भून रहे तिल आधा कप तिल है वजन में 80 ग्राम")), None)
    til = next(i for i in r["ingredients"] if i["key"] == "til")
    assert til["amount"] == 80
    r = finalize(extract(_seg("और इसमें डाल दीजिए 1/4 कप की लगभग 50 ग्राम घी")), None)
    assert next(i for i in r["ingredients"] if i["key"] == "ghee")["amount"] == 50


def test_weight_of_next_ingredient_is_not_borrowed():
    from andaaz.fusion import finalize
    r = finalize(extract(_seg("आधा कप तिल डालिए फिर 300 ग्राम गुड़")), None)
    til = next(i for i in r["ingredients"] if i["key"] == "til")
    assert til["amount"] != 300


def test_flour_caption_slip_and_bare_atta_after_ragi():
    from andaaz.fusion import finalize
    r = finalize(extract(_seg("सबसे पहले हम रागी का आता भूनेंगे यह डेढ़ कप का आता वजन में 250 ग्राम")), None)
    keys = {i["key"]: i["amount"] for i in r["ingredients"]}
    assert keys.get("ragi_atta") == 250 and "atta" not in keys
    # "आता" as the verb stays a verb
    assert not extract(_seg("मज़ा आता है"))["ingredients"]


def _amounts(text):
    from andaaz.fusion import finalize
    return {i["key"]: i["amount"] for i in finalize(extract(_seg(text)), None)["ingredients"]}


def test_spelling_variants_of_spoons_and_sizes():
    a = _amounts("2 बड़े चमच्च तेल और 1 छोटा चमच जीरा")
    assert a["oil"] == 30          # ml: oil is reported by volume
    assert abs(a["cumin"] - 2.0) < 0.1


def test_adjective_between_amount_and_name():
    assert _amounts("एक कप सफेद उरद दाल भिगो दीजिए")["urad_dal"] == 192


def test_amount_added_in_parts_is_summed():
    a = _amounts("पहले आधा कप दूध डालेंगे फिर मिक्स करेंगे बाकी का दूध 1/4 कप बाद में डालेंगे")
    assert a["milk"] == round(0.75 * 240 * 1.0)
    # the same amount said twice is not doubled
    a = _amounts("आधा कप दूध डालेंगे और यह आधा कप दूध अच्छे से मिला लीजिए")
    assert a["milk"] == 120


def test_one_amount_for_a_group():
    a = _amounts("इसमें अंजीर खुबानी और किशमिश डाली है ये सारी चीजें 1/4 कप ली हैं")
    assert a["dried_figs"] and a["dried_apricots"] and a["raisins"]
    a = _amounts("काजू और बादाम दोनों आधा आधा कप")
    assert a["cashews"] == a["almonds"] or (a["cashews"] and a["almonds"])


def test_group_amount_does_not_steal_a_named_amount():
    a = _amounts("काजू बादाम डालिए सब मिलाइए 2 चम्मच घी")
    assert a.get("cashews") is None and a["ghee"]


def test_doubled_number_counts_once():
    from andaaz import units
    assert units.parse_quantity("आधा आधा कप") == (0.5, "cup")


def test_optional_extras_are_not_listed():
    keys = set(_amounts("आप चाहें तो इसमें काजू भी मिला सकते हैं, अब दो कप दूध डालिए"))
    assert "cashews" not in keys and "milk" in keys


def test_group_word_dropped_when_members_named():
    keys = set(_amounts("ड्राई फ्रूट्स में काजू और बादाम डालेंगे"))
    assert "mixed_nuts" not in keys and {"cashews", "almonds"} <= keys


def _phrases(*lines):
    from andaaz.rules import extract
    tr = {"segments": [{"t": i * 3, "end": i * 3 + 3, "text": t} for i, t in enumerate(lines)]}
    return {i["name"]: i["phrase"] for i in extract(tr)["ingredients"]}


def test_pronoun_and_hedges_between_amount_and_name():
    p = _phrases("तेल डालने के बाद 1/4 कटोरी मैंने मूंगफली डाला है",
                 "एक टेबल स्पून भर के बल्कि उससे भी थोड़ा ज्यादा मैंने सांभर मसाला डाला है")
    assert p["peanuts"] == "1/4 कटोरी"
    assert p["sambar_powder"].startswith("एक टेबल स्पून")


def test_inch_piece_and_bare_gram():
    from andaaz.units import convert_measure, parse_quantity
    assert convert_measure("1 इंच का टुकड़ा", "ginger").grams == 10
    assert parse_quantity("ग्राम") == (None, "g")


def test_bare_dhaniya_in_spoons_is_powder():
    assert "coriander_powder" in _phrases("एक छोटा चम्मच धनिया डालेंगे")
    assert "coriander_leaves" in _phrases("थोड़ा सा हरा धनिया")


def test_do_after_a_verb_is_not_two():
    p = _phrases("धनिया पाउडर डाल दो", "आधा छोटी चम्मच जीरा")
    assert p["coriander_powder"] == "" and p["cumin"] == "आधा छोटी चम्मच"
    assert _phrases("डाल दो चम्मच घी")["ghee"] == "दो चम्मच"


def test_amount_between_two_names_goes_by_the_cooks_habit():
    # this cook says "name, amount" elsewhere, so the shared amount belongs to the earlier name
    p = _phrases("जीरा आधा छोटी चम्मच डालेंगे", "फिर हल्दी आधा छोटी चम्मच डालेंगे",
                 "चाट मसाला 1 छोटा चम्मच हरा धनिया")
    assert p["chaat_masala"] == "1 छोटा चम्मच" and p["coriander_leaves"] == ""


def test_to_before_a_unit_is_two():
    assert _phrases("तो कप आटा")["atta"] == "दो कप"


def test_misheard_number_words_before_a_unit():
    p = _phrases("आदा कप दूध", "ये तो घी है")
    assert p["milk"] == "आधा कप" and p["ghee"] == ""
