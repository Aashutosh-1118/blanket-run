"""Run the API locally with no AWS account: python dev_server.py
Uses moto to fake DynamoDB in memory. Data resets when you stop it.
Needs: pip install moto[dynamodb] boto3
"""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")

import boto3
from moto import mock_aws

from app.handler import lambda_handler
from app.store import Store

mock = mock_aws()
mock.start()
_c = boto3.client("dynamodb")
for t in ("bundles", "needs"):
    _c.create_table(
        TableName=t,
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
STORE = Store(_c, "bundles", "needs")
# moto (the fake DynamoDB) is not safe for truly simultaneous requests, so locally we handle
# one request at a time. Real DynamoDB checks claim conditions atomically on its own, so the
# real race test is: python scripts/race.py <your AWS API url>
LOCK = threading.Lock()


class H(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PATCH,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def _run(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode() if n else None
        event = {"requestContext": {"http": {"method": self.command}}, "rawPath": self.path.split("?")[0], "body": body}
        with LOCK:
            r = lambda_handler(event, None, STORE)
        self.send_response(r["statusCode"])
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(r["body"].encode())

    do_GET = do_POST = do_PATCH = _run

    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    request_queue_size = 128  # allow many simultaneous requests (used by scripts/race.py)


if __name__ == "__main__":
    print("API on http://localhost:3000")
    Server(("", 3000), H).serve_forever()