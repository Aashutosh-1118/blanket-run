import os

import boto3
import pytest
from moto import mock_aws

from app.handler import lambda_handler
from app.store import Conflict, Invalid, Store


@pytest.fixture
def store():
    os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")
    os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
    os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
    with mock_aws():
        c = boto3.client("dynamodb")
        for t in ("bundles", "needs"):
            c.create_table(
                TableName=t,
                KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
                AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
                BillingMode="PAY_PER_REQUEST",
            )
        yield Store(c, "bundles", "needs")


def test_second_volunteer_cannot_claim_same_bundle(store):
    b = store.add_bundle("Hall", "blanket", 5)
    n = store.add_need("Shelter", "blanket", 20)
    store.claim(b["id"], n["id"], "Asha")
    with pytest.raises(Conflict, match="Asha"):
        store.claim(b["id"], n["id"], "Ravi")
    assert store.get_need(n["id"])["reserved"] == 5  # reserved once, not twice


def test_cannot_claim_more_than_shelter_still_needs(store):
    b = store.add_bundle("Hall", "blanket", 10)
    n = store.add_need("Shelter", "blanket", 4)
    with pytest.raises(Conflict, match="only needs 4"):
        store.claim(b["id"], n["id"], "Asha")
    assert store.get_bundle(b["id"])["status"] == "available"


def test_shelter_cuts_request_after_claim(store):
    b = store.add_bundle("Hall", "blanket", 6)
    n = store.add_need("Shelter", "blanket", 10)
    store.claim(b["id"], n["id"], "Asha")
    with pytest.raises(Conflict, match="already reserved"):
        store.update_need(n["id"], 3)
    assert store.update_need(n["id"], 6)["requested"] == 6


def test_release_gives_stock_back(store):
    b = store.add_bundle("Hall", "jacket", 3)
    n = store.add_need("Shelter", "jacket", 3)
    store.claim(b["id"], n["id"], "Asha")
    with pytest.raises(Conflict):
        store.release(b["id"], "Ravi")
    store.release(b["id"], "Asha")
    assert store.get_need(n["id"])["reserved"] == 0
    store.claim(b["id"], n["id"], "Ravi")  # now free for someone else


def test_item_mismatch_and_bad_input(store):
    b = store.add_bundle("Hall", "jacket", 3)
    n = store.add_need("Shelter", "blanket", 3)
    with pytest.raises(Invalid):
        store.claim(b["id"], n["id"], "Asha")
    with pytest.raises(Invalid):
        store.add_bundle("Hall", "blanket", 0)
    with pytest.raises(Invalid):
        store.add_need("Shelter", "tv", 2)


def test_deliver_only_by_claimer(store):
    b = store.add_bundle("Hall", "blanket", 2)
    n = store.add_need("Shelter", "blanket", 2)
    store.claim(b["id"], n["id"], "Asha")
    with pytest.raises(Conflict):
        store.deliver(b["id"], "Ravi")
    assert store.deliver(b["id"], "Asha")["status"] == "delivered"


def test_http_layer_codes(store):
    def call(method, path, body=None):
        ev = {"requestContext": {"http": {"method": method}}, "rawPath": path,
              "body": None if body is None else __import__("json").dumps(body)}
        r = lambda_handler(ev, None, store)
        return r["statusCode"], __import__("json").loads(r["body"])

    code, b = call("POST", "/bundles", {"collection_point": "Hall", "item": "blanket", "qty": 4})
    assert code == 201
    code, n = call("POST", "/needs", {"shelter": "S", "item": "blanket", "requested": 4})
    assert code == 201
    assert call("POST", f"/bundles/{b['id']}/claim", {"need_id": n["id"], "volunteer": "A"})[0] == 200
    assert call("POST", f"/bundles/{b['id']}/claim", {"need_id": n["id"], "volunteer": "B"})[0] == 409
    assert call("POST", "/bundles", {"item": "blanket"})[0] == 400
    assert call("GET", "/nope")[0] == 404
    code, st = call("GET", "/state")
    assert code == 200 and st["needs"][0]["remaining"] == 0
