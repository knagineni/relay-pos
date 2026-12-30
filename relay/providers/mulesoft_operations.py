"""Sandbox operations contract for a MuleSoft-managed provider."""

from urllib.parse import urlsplit

import httpx

from relay.access.service_credentials import service_token
from relay.telemetry import carrier

from .order_operations import parse_response


def invoke(url, op):
    target = urlsplit(url)
    if (target.scheme != "https" or not target.hostname or target.username is not None
            or target.query or target.fragment or target.path in {"", "/"}):
        raise ValueError("Configure the full HTTPS MuleSoft operations URL")
    response = httpx.post(
        url,
        json={"reference": op.reference, "action": op.action, "amount": op.amount, "currency": "USD"},
        headers={
            **carrier(),
            "Authorization": "Bearer " + service_token("RELAY_MULESOFT_TOKEN"),
            "Idempotency-Key": op.reference + ":" + op.action,
            "X-Correlation-ID": op.reference,
        },
        timeout=4,
        trust_env=False,
    )
    return parse_response(response, op.action)
