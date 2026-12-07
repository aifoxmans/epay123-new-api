"""One public generation per target, with per-request gateway and upstream charge checks."""
import argparse
import contextlib
import http.client
import json
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

from provision import Management, TARGETS, TOKEN_NAME, UPSTREAM, load_keys


def request(host, path, key, payload=None, extra=None):
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    headers.update(extra or {})
    conn = http.client.HTTPSConnection(host, timeout=120)
    try:
        conn.request("GET" if payload is None else "POST", path,
                     None if payload is None else json.dumps(payload), headers)
        response = conn.getresponse()
        request_id = response.getheader("X-Oneapi-Request-Id")
        if response.status != 200:
            raise RuntimeError(f"{host}{path}: HTTP {response.status}, request {request_id}")
        return json.load(response, parse_float=Decimal), request_id
    finally:
        conn.close()


def stats(key, model):
    body, _ = request(UPSTREAM, "/v1/usage", key)
    rows = [row for row in body.get("model_stats", []) if row["model"] == model]
    if not rows:
        return 0, Decimal(0)
    if len(rows) != 1 or "actual_cost" not in rows[0]:
        raise RuntimeError("Upstream did not provide a unique actual_cost record for " + model)
    return rows[0]["requests"], Decimal(rows[0]["actual_cost"])


def check(api, model, label, upstream_key, key, unit):
    prompt = "Reply with the word OK."
    before, cost = stats(upstream_key, model)
    extra = {}
    if label == "claude":
        path = "/v1/messages"
        body = {"model": model, "max_tokens": 64, "messages": [{"role": "user", "content": prompt}]}
        extra = {"anthropic-version": "2023-06-01", "x-api-key": key}
    elif label == "gemini":
        path = "/v1beta/models/" + model + ":generateContent"
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"maxOutputTokens": 128}}
        extra = {"x-goog-api-key": key}
    else:
        path = "/v1/responses"
        body = {"model": model, "input": prompt, "max_output_tokens": 128}
    result, rid = request("api.epay123.net", path, key, body, extra)
    if label == "claude":
        parts = result.get("content", [])
    elif label == "gemini":
        parts = [p for c in result.get("candidates", []) for p in c.get("content", {}).get("parts", [])]
    else:
        parts = [p for item in result.get("output", []) for p in item.get("content", [])]
    if not rid or not any(p.get("text", "").strip() for p in parts):
        raise RuntimeError(f"{model} did not return text with a request ID ({rid})")
    usage = result.get("usage", result.get("usageMetadata"))
    if not usage:
        raise RuntimeError(f"Usage missing for {rid}")
    print(f"{model} generated text; request {rid}", flush=True)
    log_query = urlencode({"type": 2, "token_name": TOKEN_NAME, "request_id": rid})
    for _ in range(15):
        page = api.request("GET", "/api/log/?" + log_query)
        rows = [r for r in (page["items"] or []) if r["request_id"] == rid and r["model_name"] == model]
        after, new_cost = stats(upstream_key, model)
        if rows and after > before:
            break
        time.sleep(2)
    if len(rows) != 1 or after != before + 1:
        raise RuntimeError(f"Could not isolate both charges for {rid}: gateway rows={len(rows)}, upstream delta={after-before}")
    charge = Decimal(rows[0]["quota"]) / unit
    delta = new_cost - cost
    print(json.dumps({"model": model, "request_id": rid, "upstream_request_id": rows[0].get("upstream_request_id"),
                      "usage": usage, "gateway_usd": charge, "upstream_usd": delta}, default=str), flush=True)
    if delta <= 0 or charge <= 0 or abs(charge - delta) > Decimal(1)/unit:
        raise RuntimeError(f"Charge differs beyond one gateway quota unit for {rid}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials", required=True, type=Path)
    parser.add_argument("--keys", required=True, type=Path)
    parser.add_argument("--ssh-config", required=True, type=Path)
    args = parser.parse_args()
    creds = json.loads(args.credentials.read_text(encoding="utf8"))
    keys = load_keys(args.keys)
    with contextlib.closing(Management(args.ssh_config)) as api:
        login = api.request("POST", "/api/user/login", {k:creds[k] for k in ("username","password")})
        api.token = login["access_token"]
        unit = Decimal(str(api.request("GET", "/api/status")["quota_per_unit"]))
        failures = []
        for model, label in zip(TARGETS, ("claude", "gemini", "gpt")):
            try:
                check(api, model, label, keys[label], creds["test_key"], unit)
            except (RuntimeError, OSError, ValueError) as err:
                failures.append(str(err))
        if failures:
            raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
