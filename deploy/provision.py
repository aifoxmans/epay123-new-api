"""Synchronize a private AITokenBay export via the new-api management API."""
import argparse
import contextlib
import http.client
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

SITE = "https://ai.epay123.net"
UPSTREAM = "aitokenbay.com"
TARGETS = ("claude-fable-5-2", "gemini-4-argon", "gpt-6.2-sol")
# AITokenBay exposes separate model catalogs for its ordinary and Antigravity routes.
ROUTES = {
    "claude": ("anthropic", "", "Anthropic", "anthropic"),
    "gemini": ("antigravity", "/antigravity", "Google", "gemini"),
    "gpt": ("openai", "", "OpenAI", "openai-response"),
    "grok": ("grok", "", "xAI", "openai"),
    "antigravity": ("antigravity", "/antigravity", "Google", "gemini"),
}
TOKEN_NAME = "epay123-model-verification"

# Only loopback management requests traverse the pinned SSH connection.
LOOPBACK = """
import sys,json,http.client
for line in sys.stdin:
    method,path,body,headers=json.loads(line)
    conn=http.client.HTTPConnection('127.0.0.1',3011,timeout=30)
    try:
        conn.request(method,path,body,headers)
        res=conn.getresponse()
        print(json.dumps([res.status,res.read().decode()]),flush=True)
    finally:
        conn.close()
"""


class Management:
    def __init__(self, ssh_config):
        self.token = ""
        self.ssh = None
        if ssh_config:
            self.ssh = subprocess.Popen(
                ["ssh", "-F", str(ssh_config), "-T", "epay123-origin",
                 "python3 -u -c " + shlex.quote(LOOPBACK)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8",
            )

    def close(self):
        if self.ssh:
            self.ssh.stdin.close()
            if self.ssh.wait(timeout=10):
                raise RuntimeError("Management SSH session closed with an error")

    def request(self, method, path, payload=None):
        body = json.dumps(payload) if payload is not None else None
        headers = {"Content-Type": "application/json", "Origin": SITE}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        if self.ssh:
            self.ssh.stdin.write(json.dumps([method, path, body, headers]) + "\n")
            self.ssh.stdin.flush()
            status, raw = json.loads(self.ssh.stdout.readline())
        else:
            conn = http.client.HTTPConnection("127.0.0.1", 3011, timeout=30)
            try:
                conn.request(method, path, body, headers)
                response = conn.getresponse()
                status, raw = response.status, response.read()
            finally:
                conn.close()
        if status != 200:
            raise RuntimeError(f"{method} {path.split('?')[0]} HTTP {status}")
        result = json.loads(raw)
        if result.get("success") is not True:
            message = re.sub(r"sk-[\w-]+", "[redacted]", str(result.get("message", "")))
            raise RuntimeError(f"{method} {path.split('?')[0]}: {message[:220]}")
        return result.get("data")

    def items(self, path):
        page = 1
        result = []
        while True:
            data = self.request("GET", f"{path}?page_size=100&p={page}")
            rows = data["items"] or []
            result.extend(rows)
            if len(result) >= data["total"] or not rows:
                return result
            page += 1


def load_keys(path):
    sections = {None: {}}
    section = None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        header = re.fullmatch(r"\s*#+\s*(test|prod)\s*#+\s*", line, re.I)
        if header:
            section = header[1].lower()
            if sections[None] or section in sections:
                raise ValueError("Ambiguous upstream credential sections")
            sections[section] = {}
            continue
        groups = sections[section]
        match = re.fullmatch(r"\s*(\w+)\s+key\s*[:：]\s*(sk-[a-zA-Z0-9_-]+)\s*", line, re.I)
        if not match or match[1].lower() not in ROUTES or match[1].lower() in groups:
            raise ValueError("Unexpected or duplicate upstream credential label")
        groups[match[1].lower()] = match[2]
    if section is None:
        return sections[None]
    if not sections.get("prod"):
        raise ValueError("Missing production upstream credentials")
    return sections["prod"]


def model_ids(prefix, key):
    conn = http.client.HTTPSConnection(UPSTREAM, timeout=20)
    try:
        conn.request("GET", prefix + "/v1/models", headers={"Authorization": "Bearer " + key})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Upstream model catalog HTTP {response.status}")
        return {row["id"] for row in json.load(response)["data"]}
    finally:
        conn.close()


def price_expression(price, multiplier):
    if not price or multiplier <= 0 or not multiplier.is_finite():
        raise ValueError("missing effective price or multiplier")
    if price.get("intervals"):
        raise ValueError("interval pricing requires a verified effective tier schedule")
    mode = price["billing_mode"]
    if mode not in ("token", "image"):
        raise ValueError("unsupported billing mode")
    if mode == "image" and price.get("per_request_price") is not None:
        # The export lists both per-image and token costs. It does not identify
        # the resolution/unit selector or their precedence.
        raise ValueError("image rate contains both token and per-request prices")
    inputs = {"p": "input_price", "c": "output_price", "cr": "cache_read_price",
              "cc": "cache_write_price", "cc1h": "cache_write_1h_price",
              "img": "image_input_price"}
    if mode == "image":
        inputs["c"] = "image_output_price"
    if any(price.get(inputs[t]) is None for t in ("p", "c")):
        raise ValueError("missing input or output price")
    terms = []
    for token, field in inputs.items():
        if price.get(field) is None:
            continue
        amount = Decimal(str(price[field])) * multiplier * 1_000_000
        if not amount.is_finite() or amount < 0:
            raise ValueError("invalid token coefficient")
        terms.append(f"{token} * {format(amount.normalize(), 'f')}")
    return 'tier("upstream", ' + " + ".join(terms) + ")"


def catalog(keys, prices):
    channels, models, omitted = {}, {}, {}
    prices_by_platform = {}
    if prices.get("code") != 0:
        raise ValueError("Upstream price export was unsuccessful")
    for section in prices["data"]:
        for platform in section["platforms"]:
            name = platform["platform"]
            if name in prices_by_platform:
                raise ValueError("Ambiguous price export for " + name)
            prices_by_platform[name] = platform
    for label, key in keys.items():
        platform, prefix, vendor, endpoint = ROUTES[label]
        rates = prices_by_platform[platform]
        groups = rates["groups"]
        if len(groups) != 1 or groups[0].get("peak_rate_enabled"):
            raise ValueError("Account or peak-rate selection required for " + label)
        multiplier = Decimal(str(groups[0]["rate_multiplier"]))
        live = model_ids(prefix, key)
        accepted = []
        for model in rates["supported_models"]:
            name = model["name"]
            if name not in live:
                omitted[label, name] = "absent from this channel's model list"
                continue
            try:
                expr = price_expression(model.get("pricing"), multiplier)
            except ValueError as err:
                omitted[label, name] = str(err)
                continue
            protocol = "image-generation" if model["pricing"]["billing_mode"] == "image" else endpoint
            entry = (vendor, protocol, expr)
            if name in models and models[name] != entry:
                raise ValueError("Multiple effective prices or protocols for " + name)
            models[name] = entry
            accepted.append(name)
        for name in sorted(live - {m["name"] for m in rates["supported_models"]}):
            omitted[label, name] = "no matching effective price entry"
        if accepted:
            channels[label] = sorted(accepted)
    missing = set(TARGETS) - models.keys()
    if missing:
        raise ValueError("Unpriced or unreachable target models: " + ", ".join(sorted(missing)))
    return channels, models, omitted


def write_private(path, values):
    temp = path.with_name(path.name + "." + secrets.token_hex(6))
    try:
        with open(temp, "x", encoding="utf8") as fp:
            json.dump(values, fp, indent=2)
            fp.write("\n")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def synchronize(api, creds_file, keys, channels, models):
    setup = api.request("GET", "/api/setup")
    if not creds_file.exists():
        if setup["status"] or setup["root_init"]:
            raise RuntimeError("Existing administrator requires its original credential file")
        write_private(creds_file, {"username": "epayadmin", "password": secrets.token_urlsafe(32)})
    credentials = json.loads(creds_file.read_text(encoding="utf8"))
    auth = {k: credentials[k] for k in ("username", "password")}
    if not setup["status"]:
        api.request("POST", "/api/setup", dict(auth, confirmPassword=auth["password"],
                                              SelfUseModeEnabled=False, DemoSiteEnabled=False))
    login = api.request("POST", "/api/user/login", auth)
    api.token = login["access_token"]
    api.request("PUT", "/api/option/", {"key": "ServerAddress", "value": SITE})

    vendors = {v["name"]: v["id"] for v in api.items("/api/vendors/")}
    existing = {m["model_name"]: m for m in api.items("/api/models/")}
    for name, (vendor, protocol, _) in models.items():
        if vendor not in vendors:
            vendors[vendor] = api.request("POST", "/api/vendors/", {"name": vendor})["id"]
        fields = {"model_name": name, "vendor_id": vendors[vendor], "status": 1,
                  "endpoints": json.dumps([protocol], separators=(",", ":"))}
        old = existing.get(name)
        if old is None:
            api.request("POST", "/api/models/", fields)
        elif any(old.get(k) != v for k, v in fields.items()):
            api.request("PUT", "/api/models/", dict(old, **fields))

    query = urlencode([("model", name) for name in models])
    snapshot = api.request("GET", "/api/option/model_pricing?" + query)
    entries = {entry["model_name"]: entry for entry in snapshot["entries"]}
    changes = []
    for name, (_, _, expr) in models.items():
        entry = entries.get(name, {})
        current = entry.get("configured") or {}
        desired = dict(current, **{"billing_setting.billing_mode": "tiered_expr",
                                   "billing_setting.billing_expr": expr})
        if current != desired:
            changes.append({"model_name": name, "expected_version": entry.get("version", snapshot["empty_version"]),
                            "pricing": desired})
    if changes:
        api.request("PATCH", "/api/option/model_pricing", {"changes": changes})

    configured = {c["name"]: c for c in api.items("/api/channel/")}
    for label, allowed in channels.items():
        name = "AITokenBay / " + label
        channel = {"name": name, "type": 59, "group": "default", "key": keys[label],
                   "models": ",".join(allowed), "base_url": "https://" + UPSTREAM + ROUTES[label][1]}
        if name in configured:
            api.request("PUT", "/api/channel/", dict(channel, id=configured[name]["id"]))
        else:
            api.request("POST", "/api/channel/", {"mode": "single", "channel": dict(channel, status=1)})

    def verification_token():
        matches = [t for t in api.items("/api/token/") if t["name"] == TOKEN_NAME]
        if len(matches) > 1:
            raise RuntimeError("Multiple verification tokens have the same name")
        return matches[0] if matches else None

    token = verification_token()
    if token is None:
        api.request("POST", "/api/token/", {"name": TOKEN_NAME, "expired_time": int(time.time()) + 7*86400,
                    "remain_quota": 500000, "group": "default", "model_limits_enabled": True,
                    "model_limits": ",".join(TARGETS), "unlimited_quota": False})
        token = verification_token()
    if not token or token["unlimited_quota"] or not token["model_limits_enabled"] or set(token["model_limits"].split(",")) != set(TARGETS):
        raise RuntimeError("Verification token restrictions mismatch")
    if token["status"] != 1 or token["remain_quota"] <= 0 or token["expired_time"] <= time.time():
        raise RuntimeError("The existing verification token is disabled, expired, or exhausted")
    raw = api.request("POST", f"/api/token/{token['id']}/key")["key"]
    credentials.update(test_key="sk-" + raw.removeprefix("sk-"), test_key_id=token["id"], console=SITE,
                       api="https://api.epay123.net")
    write_private(creds_file, credentials)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keys", required=True, type=Path)
    parser.add_argument("--prices", required=True, type=Path)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--credentials", type=Path, help="File in an operator-only directory outside the repository")
    parser.add_argument("--ssh-config", type=Path, help="SSH config for the pinned epay123-origin alias")
    args = parser.parse_args()
    keys = load_keys(args.keys)
    channels, models, omitted = catalog(keys, json.loads(args.prices.read_bytes(), parse_float=Decimal))
    print(json.dumps({"channels": channels, "model_count": len(models),
                      "omitted": [{"channel":c,"model":m,"reason":r} for (c,m),r in sorted(omitted.items())]}, indent=2))
    if not args.preview:
        if not args.credentials:
            parser.error("--credentials is required to apply")
        with contextlib.closing(Management(args.ssh_config)) as api:
            synchronize(api, args.credentials, keys, channels, models)
        print("Management configuration synchronized")


if __name__ == "__main__":
    main()
