"""Written method: Hindi steps from the cook's words, rule-based English, timestamps."""
from andaaz.method import build_method

SEGS = [
    (19, "तो इसे बनाने के लिए हम एक पैन में चार चम्मच घी गरम करेंगे"),
    (28, "घिसा हुआ गाजर डाल दें"),
    (50, "10 मिनट के लिए मीडियम फ्लेम पे भून लेना है"),
    (62, "मलाई वाली या बिना मलाई वाली कोई भी दूध आप इसमें ऐड कर सकते हैं"),
    (71, "दूध डालने के बाद हम इसे अच्छे से मिक्स करेंगे"),
    (74, "और इसके बाद हम इसे ढक के धीमी आंच प 15 मिनट तक पकाए"),
    (100, "चीनी जो है वो अच्छे से मिक्स हो गया है"),
    (120, "आधा कप हम इसमें चीनी डाल देंगे"),
    (150, "पिस्ता इसमें नहीं डाले"),
    (160, "अगर आपके पास खोया नहीं है"),
    (162, "तो दूध की मलाई ऐड कर दें"),
    (215, "गैस को बंद कर देते हैं"),
]
TRANSCRIPT = {"segments": [{"t": t, "end": t + 3, "text": s} for t, s in SEGS]}
RECIPE = {"ingredients": [
    {"key": "ghee", "amount": 55.0, "amount_unit": "g", "phrase": "चार चम्मच", "t": 20},
    {"key": "sugar", "amount": 102.0, "amount_unit": "g", "phrase": "आधा कप", "t": 120},
    {"key": "carrot", "amount": None, "amount_unit": "g", "phrase": "", "t": 28}]}


def method():
    return build_method(TRANSCRIPT, RECIPE)


def test_steps_keep_order_time_and_both_languages():
    m = method()
    assert [s["n"] for s in m] == list(range(1, len(m) + 1))
    assert all(s["hi"].endswith("।") and s["en"] and s["en_source"] == "rules" for s in m)
    assert [s["t"] for s in m] == sorted(s["t"] for s in m)
    assert m[0]["t"] == 19


def test_english_has_actions_amounts_heat_and_time():
    en = " ".join(s["en"] for s in method())
    assert "Heat ghee (55 g) in a pan." in en
    assert "grated carrot" in en
    assert "on medium heat for 10 minutes" in en
    assert "Cover and cook on low heat for 15 minutes." in en
    assert "Add sugar (100 g)." in en
    assert "Turn off the heat." in en


def test_tips_options_negations_and_observations_are_not_steps():
    hi = " ".join(s["hi"] for s in method())
    for not_a_step in ("सकते", "पिस्ता", "मलाई", "हो गया", "खोया"):
        assert not_a_step not in hi, not_a_step


def test_fillers_removed_from_hindi():
    first = method()[0]["hi"]
    assert not first.startswith("तो") and " हम " not in first


def test_empty_transcript():
    assert build_method({"segments": []}) == []


def test_readable_hindi_step_has_amount_heat_and_time():
    from andaaz.method import build_method
    tr = {"segments": [{"t": 0, "end": 4, "text": "तो अब कढ़ाई में दो चम्मच घी डाल दीजिए।"},
                       {"t": 30, "end": 36, "text": "अब इसको धीमी आंच पर 10 मिनट तक सुनहरा होने तक भून लीजिए।"}]}
    recipe = {"ingredients": [{"key": "ghee", "name": "ghee", "phrase": "दो चम्मच", "amount": 27, "amount_unit": "g", "t": 0}]}
    steps = build_method(tr, recipe)
    assert "घी (27 g) डालें।" in steps[0]["plain_hi"]
    assert steps[-1]["plain_hi"] == "इसे धीमी आंच पर 10 मिनट सुनहरा होने तक भूनें।"


def test_repeats_merge_dish_named_and_oil_check():
    from andaaz.method import build_method
    tr = {"segments": [{"t": 0, "end": 4, "text": "ठेकुआ को फ्राई करने के लिए मैंने तेल गर्म करके रखा है"},
                       {"t": 10, "end": 14, "text": "थोड़ा सा डो तेल में डाल के देख लें"},
                       {"t": 30, "end": 34, "text": "इसे हल्के गर्म तेल में डाल देंगे इसके बाद इसे फ्राई होने देंगे"},
                       {"t": 50, "end": 54, "text": "सेम तरीके से सारे ठेकुआ को फ्राई कर लेंगे"}]}
    steps = build_method(tr, {"ingredients": [], "title": "ठेकुआ कैसे बनाते है"})
    texts = [s["plain_hi"] for s in steps]
    assert any("जांचने" in t for t in texts)
    assert "ठेकुआ को तलें।" in " ".join(texts)
    assert sum(t == "ठेकुआ को तलें।" for t in texts) <= 1


def test_spoken_at_a_desk_familiar_commands():
    """'डालो / गूंध लो' (familiar commands), 'उबले हुए आलू' (a description, not a step),
    'फिर ...' opens a new step, and 'घी लगाकर सेंको' spreads the ghee and roasts the dish."""
    from andaaz.service import recipe_from_transcript
    lines = ["आज मैं आलू पराठा बनाऊंगा।", "दो कटोरी आटा लो, उसमें एक चुटकी नमक और थोड़ा सा घी डालो, और आटा गूंध लो।",
             "फिर तीन उबले हुए आलू मैश करो, एक छोटी चम्मच लाल मिर्च पाउडर और थोड़ा हरा धनिया मिलाओ।",
             "अब पराठा बेलो और तवे पर घी लगाकर सेंक लो।"]
    segs = [{"t": i * 8.0, "end": i * 8 + 6, "text": t} for i, t in enumerate(lines)]
    r = recipe_from_transcript({"segments": segs}, {"id": "x", "title": "आलू पराठा"}, speech="whisper")
    got = {i["key"]: i for i in r["ingredients"]}
    assert got["potato"]["quantity"] == 3 and got["atta"]["unit"] == "katori" and got["salt"]["unit"] == "chutki"
    assert got["ghee"]["ask"] and got["coriander_leaves"]["ask"]          # vague amounts become questions
    steps = r["method"]
    assert len(steps) == 3
    assert not any("boil" in s["en"] for s in steps)
    assert "Mash potato" in steps[1]["en"] and "Knead" in steps[0]["en"]
    assert steps[2]["en"] == "Roll it out. Spread ghee on it. Roast it."
