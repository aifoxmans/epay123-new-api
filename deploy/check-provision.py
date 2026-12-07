"""Exercise deployment provisioning twice on the GitHub runner's isolated gateway."""
import contextlib
import json
import os
import tempfile
from decimal import Decimal
from pathlib import Path

from provision import Management, TARGETS, TOKEN_NAME, price_expression, synchronize

rates = {"input_price": 0.000008, "output_price": 0.00004, "cache_read_price": 2e-7,
         "cache_write_price": 1e-5, "cache_write_1h_price": 1.6e-5, "billing_mode": "token"}
expr = price_expression(rates, Decimal("0.3"))
assert expr == 'tier("upstream", p * 2.4 + c * 12 + cr * 0.06 + cc * 3 + cc1h * 4.8)'
channels = {"claude": [TARGETS[0]], "gemini": [TARGETS[1]], "gpt": [TARGETS[2]]}
vendors = ("Anthropic", "Google", "OpenAI")
protocols = ("anthropic", "gemini", "openai-response")
models = dict(zip(TARGETS, zip(vendors, protocols, [expr] * 3)))
keys = {label: "sk-isolated-ci-fixture" for label in channels}
os.umask(0o077)
with tempfile.TemporaryDirectory() as temp, contextlib.closing(Management(None)) as api:
    credentials = Path(temp) / "credentials.json"
    synchronize(api, credentials, keys, channels, models)
    first = json.loads(credentials.read_text())
    synchronize(api, credentials, keys, channels, models)
    assert json.loads(credentials.read_text()) == first
    assert len(api.items("/api/channel/")) == len(channels)
    assert len([t for t in api.items("/api/token/") if t["name"] == TOKEN_NAME]) == 1
    assert set(v["name"] for v in api.items("/api/vendors/")) >= set(vendors)
    assert {m["model_name"] for m in api.items("/api/models/")} >= set(TARGETS)
print("Verified administrator, model pricing, channels and restricted token across two runs.")
