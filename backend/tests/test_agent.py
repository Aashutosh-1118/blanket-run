import json

import pytest

from app import agent
from app.handler import lambda_handler
from app.store import Invalid
from tests.test_store import store  # noqa: F401  (fixture)


def items(r):
    return {i["item"]: i["qty"] for i in r["items"]}


def test_hinglish_message():
    r = agent.parse_local("5 kambal aur 2 jacket hain, Arera Colony, shaam 5 baje ke baad")
    assert items(r) == {"blanket": 5, "jacket": 2}
    assert r["collection_point"] == "Arera Colony"
    assert "shaam" in r["note"]


def test_number_words_and_english():
    assert items(agent.parse_local("do kambal aur teen sweater")) == {"blanket": 2, "sweater": 3}
    r = agent.parse_local("3 sweaters at College Gate Desk after 5pm")
    assert items(r) == {"sweater": 3}
    assert r["collection_point"] == "College Gate Desk"
    assert r["note"].lower().startswith("after 5")


def test_missing_quantity_defaults_to_one():
    assert items(agent.parse_local("ek shaal aur jacket")) == {"shawl": 1, "jacket": 1}


def test_no_items_is_rejected():
    with pytest.raises(Invalid):
        agent.parse_message("hello, how are you")
    with pytest.raises(Invalid):
        agent.parse_message("   ")


def test_bedrock_result_is_used_and_falls_back(monkeypatch):
    monkeypatch.setenv("USE_BEDROCK", "1")
    monkeypatch.setattr(
        agent, "_parse_bedrock",
        lambda t: {"items": [{"item": "blanket", "qty": 7}], "collection_point": "Hall", "note": None},
    )
    r = agent.parse_message("anything")
    assert r["engine"] == "bedrock" and items(r) == {"blanket": 7}

    def boom(_):
        raise RuntimeError("no access")

    monkeypatch.setattr(agent, "_parse_bedrock", boom)
    r = agent.parse_message("4 kambal, Hall")
    assert r["engine"] == "local-fallback" and items(r) == {"blanket": 4}


def test_ingest_endpoint_creates_bundles(store):  # noqa: F811
    ev = {
        "requestContext": {"http": {"method": "POST"}},
        "rawPath": "/ingest",
        "body": json.dumps({"message": "5 kambal aur 2 jacket, Arera Colony, shaam 5 baje"}),
    }
    r = lambda_handler(ev, None, store)
    body = json.loads(r["body"])
    assert r["statusCode"] == 201 and len(body["created"]) == 2
    assert {b["collection_point"] for b in body["created"]} == {"Arera Colony"}
    assert len(store.state()["bundles"]) == 2
    ev["body"] = json.dumps({"message": "nothing useful"})
    assert lambda_handler(ev, None, store)["statusCode"] == 400
