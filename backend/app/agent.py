"""Turns a messy donation message (English, Hindi or Hinglish) into structured stock.

Two engines:
  * Amazon Bedrock (when env USE_BEDROCK=1): an LLM reads the message and returns JSON.
  * Local rules (default, and the automatic fallback): a small keyword parser, so the
    app and the tests work with no AWS account.
"""
import json
import os
import re

import boto3

from .store import ITEMS as VALID_ITEMS
from .store import Invalid

NUMS = {
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "chah": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "barah": 12, "bees": 20,
}
ITEM_WORDS = {
    "blanket": "blanket", "blankets": "blanket", "kambal": "blanket", "kambals": "blanket",
    "kambale": "blanket", "kambalein": "blanket", "rajai": "blanket", "rajaai": "blanket",
    "jacket": "jacket", "jackets": "jacket",
    "sweater": "sweater", "sweaters": "sweater", "sweter": "sweater",
    "shawl": "shawl", "shawls": "shawl", "shaal": "shawl",
}
FILLER = {"warm", "purane", "old", "new", "naye", "naya", "pieces", "piece", "pcs", "wale", "wali"}
TIME_WORDS = {
    "baje", "bajey", "after", "before", "shaam", "subah", "raat", "dopahar", "pm", "am",
    "tak", "kal", "aaj", "tonight", "tomorrow", "today", "morning", "evening", "night",
}
LEAD = re.compile(r"^(?:at|from|near|in|me|mein|pe|par)\s+", re.I)

SYSTEM_PROMPT = (
    "You read short donation messages written in English, Hindi or Hinglish. "
    "Reply with JSON only, no other text, in this shape: "
    '{"items":[{"item":"blanket|jacket|sweater|shawl","qty":1}],'
    '"collection_point":"place name or empty","note":"pickup time or empty"}. '
    "kambal and rajai mean blanket. shaal means shawl. Numbers may be words like do, teen, paanch."
)


def _tokens(s):
    return re.findall(r"[a-z]+|\d+", s.lower())


def _num(tok):
    return int(tok) if tok.isdigit() else NUMS.get(tok)


def _segments(text):
    return [s.strip() for s in re.split(r"[,\n;|]+", text) if s.strip()]


def parse_local(text):
    toks = _tokens(text)
    counts = {}
    for i, t in enumerate(toks):
        item = ITEM_WORDS.get(t)
        if not item:
            continue
        qty = None
        for back in (1, 2):
            j = i - back
            if j < 0:
                break
            n = _num(toks[j])
            if n is not None:
                qty = n
                break
            if toks[j] not in FILLER:
                break
        counts[item] = counts.get(item, 0) + (qty or 1)

    point = note = None
    for seg in _segments(text):
        stoks = _tokens(seg)
        has_item = any(t in ITEM_WORDS for t in stoks)
        has_time = any(t in TIME_WORDS for t in stoks)
        if has_time and not has_item and note is None:
            note = seg
        elif not has_item and not has_time and point is None:
            point = LEAD.sub("", seg)
    if point is None:
        m = re.search(
            r"\b(?:at|from|near)\s+([A-Za-z][A-Za-z ]{2,40}?)(?=\s+(?:after|before|by|tonight|tomorrow|shaam|subah)\b|[,.;]|$)",
            text,
            re.I,
        )
        if m:
            point = m.group(1).strip()
    if note is None:
        m = re.search(r"\b(?:after|before|by)\s+\d{1,2}(?::\d\d)?\s*(?:am|pm)?", text, re.I)
        if m:
            note = m.group(0)
    return {
        "items": [{"item": k, "qty": v} for k, v in counts.items()],
        "collection_point": point,
        "note": note,
    }


def _parse_bedrock(text):
    client = boto3.client("bedrock-runtime")
    resp = client.converse(
        modelId=os.environ["BEDROCK_MODEL_ID"],
        system=[{"text": SYSTEM_PROMPT}],
        messages=[{"role": "user", "content": [{"text": text}]}],
        inferenceConfig={"maxTokens": 400, "temperature": 0},
    )
    raw = resp["output"]["message"]["content"][0]["text"]
    m = re.search(r"\{.*\}", raw, re.S)
    data = json.loads(m.group(0))
    items = []
    for row in data.get("items", []):
        item = str(row.get("item", "")).lower()
        qty = row.get("qty")
        if item in VALID_ITEMS and isinstance(qty, int) and not isinstance(qty, bool) and qty > 0:
            items.append({"item": item, "qty": qty})
    if not items:
        raise ValueError("model returned no valid items")
    return {
        "items": items,
        "collection_point": (data.get("collection_point") or "").strip() or None,
        "note": (data.get("note") or "").strip() or None,
    }


def parse_message(text, default_point=None):
    text = (text or "").strip() if isinstance(text, str) else ""
    if not text:
        raise Invalid("Paste a donation message first")
    if len(text) > 600:
        raise Invalid("Message is too long, keep it under 600 characters")

    result, engine = None, "local"
    if os.environ.get("USE_BEDROCK") == "1":
        try:
            result, engine = _parse_bedrock(text), "bedrock"
        except Exception as err:  # any model, network or permission problem
            print(f"bedrock parse failed, using local rules: {err}")
            engine = "local-fallback"
    if result is None:
        result = parse_local(text)
    if not result["items"]:
        raise Invalid("Could not find any blankets, jackets, sweaters or shawls in that message")

    point = result.get("collection_point") or default_point
    if isinstance(point, str):
        point = point.strip()
    return {
        "items": result["items"],
        "collection_point": point or "Pickup (location not given)",
        "note": result.get("note"),
        "engine": engine,
    }
