"""Caption check, three-tap questions, typical amounts, step hints, caption corrections."""
import json

from andaaz import api, assist, service
from andaaz.method import build_method

TR = {"segments": [
    {"t": 1, "end": 4, "text": "आज हम बनाएंगे गाजर का हलवा एक किलो गाजर"},
    {"t": 5, "end": 8, "text": "यह खाने में बहुत हल्दी होता है"},
    {"t": 9, "end": 12, "text": "एक छोटी चम्मच इलायची और थोड़ा सा काजू डालें"},
    {"t": 13, "end": 16, "text": "दो कटोरी दूध डालें और धीमी आंच पर 10 मिनट सुनहरा होने तक पकाएं"},
    {"t": 17, "end": 20, "text": "छोटी चम्मच नमक डालें"},
]}


def recipe():
    return service.recipe_from_transcript(TR, {"id": "abcdefghijk", "title": "Gajar ka halwa"})


def test_caption_flags_find_misheard_words():
    flags = assist.caption_flags(TR)
    assert any(f["word"] == "हल्दी" and "हेल्दी" in f["suggestions"] for f in flags)


def test_questions_size_count_and_amount():
    items = {i["key"]: i for i in recipe()["ingredients"]}
    assert items["milk"]["ask"]["type"] == "size" and items["milk"]["ask"]["unit"] == "katori"
    assert items["salt"]["ask"]["type"] == "count" and items["salt"]["confidence"] == "low"
    assert items["cashews"]["ask"]["type"] == "amount"
    assert items["milk"]["unit_ml"] == 150 and items["milk"]["density"] == 1.0


def test_typical_amounts_scale_with_the_main_ingredient():
    r = recipe()
    est = {i["key"]: i.get("estimate") for i in r["ingredients"]}
    assert r["dish"] == "gajar ka halwa"
    assert est["cashews"]["low"] == 15 and est["cashews"]["high"] == 30   # per 1 kg carrot
    assert "published recipes" in est["cashews"]["basis"]
    assert est["milk"] is None                                            # milk has an amount


def test_step_hints():
    steps = build_method(TR, recipe())
    h = next(s["hints"] for s in steps if s["hints"].get("minutes"))
    assert h == {"minutes": 10, "heat": "low", "heat_hi": "धीमी आंच", "look_for": "until golden",
                 "look_for_hi": "सुनहरा होने तक"}


def test_correcting_a_caption_rebuilds_the_recipe(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "STORE", tmp_path)
    r = recipe()
    service._save(r)
    assert "turmeric" in {i["key"] for i in r["ingredients"]}       # "हल्दी" was really "हेल्दी"
    status, fixed = api.handle("POST", "/api/recipes/abcdefghijk/captions",
                               json.dumps({"edits": [{"seg": 1, "text": "यह खाने में बहुत हेल्दी होता है"}]}))
    assert status == 200 and fixed["meta"]["corrected_lines"] == 1
    assert "turmeric" not in {i["key"] for i in fixed["ingredients"]}
    assert service.get_recipe("abcdefghijk")["meta"]["corrected_lines"] == 1
    assert api.handle("POST", "/api/recipes/abcdefghijk/captions", "{}")[0] == 400


def test_accuracy_route():
    status, body = api.handle("GET", "/api/accuracy")
    assert status == 200 and "full" in body["variants"]


def test_generic_dish_word_does_not_pick_another_dish():
    r = {"title": "Til ke laddoo", "ingredients": [
        {"key": "til", "amount": None}, {"key": "jaggery", "amount": None}, {"key": "ghee", "amount": 13.5, "amount_unit": "g"}]}
    assert assist.detect_dish(r) is None
    assist.add_estimates(r)
    assert not any(i.get("estimate") for i in r["ingredients"])


def test_estimates_never_scale_from_a_minor_ingredient():
    r = {"title": "Alsi ke laddoo", "ingredients": [
        {"key": "alsi", "amount": None}, {"key": "jaggery", "amount": None},
        {"key": "ghee", "amount": 14, "amount_unit": "g"}]}
    assist.add_estimates(r)
    assert not any(i.get("estimate") for i in r["ingredients"])
