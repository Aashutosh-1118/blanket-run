"""DynamoDB access for Blanket Run.

The hard part of this project is keeping stock accurate when two volunteers
claim the same bundle, or a shelter changes its request mid-route.
Every claim is one DynamoDB transaction that checks both sides together:

  * the bundle must still be "available"
  * the shelter need must not have changed since we read it (version check)

If either check fails, nothing is written and we re-read and try again.
"""
import os
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

_ser = TypeSerializer()
_de = TypeDeserializer()

ITEMS = {"blanket", "jacket", "sweater", "shawl"}
MAX_TRIES = 4


class Invalid(Exception):
    pass


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def _to_db(d):
    return {k: _ser.serialize(v) for k, v in d.items()}


def _plain(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def _from_db(item):
    return _plain({k: _de.deserialize(v) for k, v in item.items()})


def _positive_int(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise Invalid(f"{name} must be a whole number above zero")
    return value


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise Invalid(f"{name} is required")
    return value.strip()[:80]


def _item(value):
    item = _text(value, "item").lower()
    if item not in ITEMS:
        raise Invalid(f"item must be one of: {', '.join(sorted(ITEMS))}")
    return item


def _cancelled(err):
    return err.response["Error"]["Code"] in (
        "TransactionCanceledException",
        "ConditionalCheckFailedException",
    )


class Store:
    def __init__(self, client=None, bundles_table=None, needs_table=None):
        self.c = client or boto3.client("dynamodb")
        self.bundles = bundles_table or os.environ["BUNDLES_TABLE"]
        self.needs = needs_table or os.environ["NEEDS_TABLE"]

    # ---------- reads ----------
    def state(self):
        bundles = [_from_db(i) for i in self.c.scan(TableName=self.bundles)["Items"]]
        needs = [_from_db(i) for i in self.c.scan(TableName=self.needs)["Items"]]
        for n in needs:
            n["remaining"] = n["requested"] - n["reserved"]
        bundles.sort(key=lambda b: (b["collection_point"], b["item"], b["id"]))
        needs.sort(key=lambda n: (n["shelter"], n["item"], n["id"]))
        return {"bundles": bundles, "needs": needs}

    def _get(self, table, key_name, key):
        res = self.c.get_item(TableName=table, Key=_to_db({key_name: key}), ConsistentRead=True)
        if "Item" not in res:
            raise NotFound(f"{key_name} {key} not found")
        return _from_db(res["Item"])

    def get_bundle(self, bundle_id):
        return self._get(self.bundles, "id", bundle_id)

    def get_need(self, need_id):
        return self._get(self.needs, "id", need_id)

    # ---------- writes ----------
    def add_bundle(self, collection_point, item, qty, note=None):
        row = {
            "id": "b-" + uuid.uuid4().hex[:8],
            "collection_point": _text(collection_point, "collection_point"),
            "item": _item(item),
            "qty": _positive_int(qty, "qty"),
            "status": "available",
        }
        if note:
            row["note"] = str(note).strip()[:80]
        self.c.put_item(TableName=self.bundles, Item=_to_db(row))
        return row

    def add_need(self, shelter, item, requested):
        row = {
            "id": "n-" + uuid.uuid4().hex[:8],
            "shelter": _text(shelter, "shelter"),
            "item": _item(item),
            "requested": _positive_int(requested, "requested"),
            "reserved": 0,
            "version": 0,
        }
        self.c.put_item(TableName=self.needs, Item=_to_db(row))
        return row

    def update_need(self, need_id, requested):
        """A shelter changes what it needs. Never drop below what is already reserved."""
        requested = _positive_int(requested, "requested")
        for _ in range(MAX_TRIES):
            need = self.get_need(need_id)
            if requested < need["reserved"]:
                raise Conflict(
                    f"{need['reserved']} already reserved for this shelter, "
                    f"so the request cannot go below {need['reserved']}"
                )
            try:
                self.c.update_item(
                    TableName=self.needs,
                    Key=_to_db({"id": need_id}),
                    UpdateExpression="SET requested = :r, version = :nv",
                    ConditionExpression="version = :v",
                    ExpressionAttributeValues=_to_db(
                        {":r": requested, ":v": need["version"], ":nv": need["version"] + 1}
                    ),
                )
                return self.get_need(need_id)
            except ClientError as err:
                if not _cancelled(err):
                    raise
        raise Conflict("Busy, please try again")

    def claim(self, bundle_id, need_id, volunteer):
        volunteer = _text(volunteer, "volunteer")
        for _ in range(MAX_TRIES):
            bundle = self.get_bundle(bundle_id)
            need = self.get_need(need_id)
            if bundle["status"] != "available":
                who = bundle.get("claimed_by", "someone")
                raise Conflict(f"Already {bundle['status']} by {who}")
            if bundle["item"] != need["item"]:
                raise Invalid(f"This shelter asked for {need['item']}s, not {bundle['item']}s")
            left = need["requested"] - need["reserved"]
            if bundle["qty"] > left:
                raise Conflict(f"Shelter only needs {left} more {need['item']}s")
            try:
                self.c.transact_write_items(
                    TransactItems=[
                        {
                            "Update": {
                                "TableName": self.bundles,
                                "Key": _to_db({"id": bundle_id}),
                                "UpdateExpression": "SET #s = :claimed, claimed_by = :vol, need_id = :nid",
                                "ConditionExpression": "#s = :available",
                                "ExpressionAttributeNames": {"#s": "status"},
                                "ExpressionAttributeValues": _to_db(
                                    {
                                        ":claimed": "claimed",
                                        ":available": "available",
                                        ":vol": volunteer,
                                        ":nid": need_id,
                                    }
                                ),
                            }
                        },
                        {
                            "Update": {
                                "TableName": self.needs,
                                "Key": _to_db({"id": need_id}),
                                "UpdateExpression": "SET reserved = :res, version = :nv",
                                "ConditionExpression": "version = :v",
                                "ExpressionAttributeValues": _to_db(
                                    {
                                        ":res": need["reserved"] + bundle["qty"],
                                        ":v": need["version"],
                                        ":nv": need["version"] + 1,
                                    }
                                ),
                            }
                        },
                    ]
                )
                return self.get_bundle(bundle_id)
            except ClientError as err:
                if not _cancelled(err):
                    raise
                # Someone else got there first. Loop: re-read and report the real reason.
        raise Conflict("Busy, please try again")

    def release(self, bundle_id, volunteer):
        volunteer = _text(volunteer, "volunteer")
        for _ in range(MAX_TRIES):
            bundle = self.get_bundle(bundle_id)
            if bundle["status"] != "claimed" or bundle.get("claimed_by") != volunteer:
                raise Conflict("Only the volunteer who claimed a pending bundle can release it")
            need = self.get_need(bundle["need_id"])
            try:
                self.c.transact_write_items(
                    TransactItems=[
                        {
                            "Update": {
                                "TableName": self.bundles,
                                "Key": _to_db({"id": bundle_id}),
                                "UpdateExpression": "SET #s = :available REMOVE claimed_by, need_id",
                                "ConditionExpression": "#s = :claimed AND claimed_by = :vol",
                                "ExpressionAttributeNames": {"#s": "status"},
                                "ExpressionAttributeValues": _to_db(
                                    {":available": "available", ":claimed": "claimed", ":vol": volunteer}
                                ),
                            }
                        },
                        {
                            "Update": {
                                "TableName": self.needs,
                                "Key": _to_db({"id": need["id"]}),
                                "UpdateExpression": "SET reserved = :res, version = :nv",
                                "ConditionExpression": "version = :v",
                                "ExpressionAttributeValues": _to_db(
                                    {
                                        ":res": need["reserved"] - bundle["qty"],
                                        ":v": need["version"],
                                        ":nv": need["version"] + 1,
                                    }
                                ),
                            }
                        },
                    ]
                )
                return self.get_bundle(bundle_id)
            except ClientError as err:
                if not _cancelled(err):
                    raise
        raise Conflict("Busy, please try again")

    def deliver(self, bundle_id, volunteer):
        volunteer = _text(volunteer, "volunteer")
        try:
            self.c.update_item(
                TableName=self.bundles,
                Key=_to_db({"id": bundle_id}),
                UpdateExpression="SET #s = :delivered",
                ConditionExpression="#s = :claimed AND claimed_by = :vol",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues=_to_db(
                    {":delivered": "delivered", ":claimed": "claimed", ":vol": volunteer}
                ),
            )
        except ClientError as err:
            if _cancelled(err):
                self.get_bundle(bundle_id)  # raises NotFound if it does not exist
                raise Conflict("Only the volunteer who claimed this bundle can mark it delivered")
            raise
        return self.get_bundle(bundle_id)

    def seed(self):
        """Sample data so the demo is not an empty screen. Replace with real data for the video."""
        if self.state()["bundles"] or self.state()["needs"]:
            raise Conflict("Already has data")
        for point, item, qty in [
            ("Arera Colony Community Hall", "blanket", 12),
            ("Arera Colony Community Hall", "jacket", 6),
            ("College Gate Desk", "blanket", 8),
            ("College Gate Desk", "sweater", 10),
            ("Market Collection Table", "blanket", 5),
        ]:
            self.add_bundle(point, item, qty)
        for shelter, item, requested in [
            ("Habibganj Night Shelter (sample)", "blanket", 15),
            ("Station Road Shelter (sample)", "jacket", 6),
            ("Station Road Shelter (sample)", "blanket", 10),
        ]:
            self.add_need(shelter, item, requested)
        return self.state()
