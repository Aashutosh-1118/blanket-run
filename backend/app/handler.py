"""API Gateway (HTTP API, payload v2) entry point for all routes."""
import json
import re

from .agent import parse_message
from .store import Conflict, Invalid, NotFound, Store

_store = None


def store():
    global _store
    if _store is None:
        _store = Store()
    return _store


def _resp(code, body):
    return {
        "statusCode": code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def route(s, method, path, body):
    if method == "GET" and path == "/state":
        return 200, s.state()
    if method == "POST" and path == "/seed":
        return 201, s.seed()
    if method == "POST" and path == "/bundles":
        return 201, s.add_bundle(body.get("collection_point"), body.get("item"), body.get("qty"))
    if method == "POST" and path == "/ingest":
        parsed = parse_message(body.get("message"), body.get("collection_point"))
        created = [
            s.add_bundle(parsed["collection_point"], i["item"], i["qty"], parsed["note"])
            for i in parsed["items"]
        ]
        return 201, {"created": created, "engine": parsed["engine"]}
    if method == "POST" and path == "/needs":
        return 201, s.add_need(body.get("shelter"), body.get("item"), body.get("requested"))

    m = re.fullmatch(r"/needs/([\w-]+)", path)
    if m and method == "PATCH":
        return 200, s.update_need(m.group(1), body.get("requested"))

    m = re.fullmatch(r"/bundles/([\w-]+)/(claim|release|deliver)", path)
    if m and method == "POST":
        bundle_id, action = m.groups()
        if action == "claim":
            return 200, s.claim(bundle_id, body.get("need_id"), body.get("volunteer"))
        if action == "release":
            return 200, s.release(bundle_id, body.get("volunteer"))
        return 200, s.deliver(bundle_id, body.get("volunteer"))

    raise NotFound("No such route")


def lambda_handler(event, context=None, _store_override=None):
    method = event["requestContext"]["http"]["method"]
    path = event["rawPath"]
    try:
        body = json.loads(event.get("body") or "{}")
        if not isinstance(body, dict):
            raise Invalid("Body must be a JSON object")
        code, payload = route(_store_override or store(), method, path, body)
        return _resp(code, payload)
    except json.JSONDecodeError:
        return _resp(400, {"error": "Body is not valid JSON"})
    except Invalid as e:
        return _resp(400, {"error": str(e)})
    except NotFound as e:
        return _resp(404, {"error": str(e)})
    except Conflict as e:
        return _resp(409, {"error": str(e)})
