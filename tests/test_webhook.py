"""Testes do webhook de exemplo da WhatsApp Cloud API.

Roda com: pytest
"""

import hashlib
import hmac
import os

import pytest
from fastapi.testclient import TestClient

os.environ["VERIFY_TOKEN"] = "token-de-teste"
os.environ["APP_SECRET"] = "segredo-de-teste"
os.environ["WHATSAPP_TOKEN"] = ""  # sem token: nenhuma chamada real é feita
os.environ["PHONE_NUMBER_ID"] = ""

from app import main as main_module  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def _sign(body: bytes) -> str:
    digest = hmac.new(b"segredo-de-teste", body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _text_payload(text: str = "Olá!") -> bytes:
    import json

    return json.dumps(
        {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": "5517999999999",
                                        "type": "text",
                                        "text": {"body": text},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
    ).encode()


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_verify_ok():
    response = client.get(
        "/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "token-de-teste",
            "hub.challenge": "12345",
        },
    )
    assert response.status_code == 200
    assert response.text == "12345"


def test_verify_wrong_token():
    response = client.get(
        "/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "token-errado",
            "hub.challenge": "12345",
        },
    )
    assert response.status_code == 403


def test_post_valid_signature():
    body = _text_payload()
    response = client.post(
        "/webhook", content=body, headers={"X-Hub-Signature-256": _sign(body)}
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_post_invalid_signature():
    body = _text_payload()
    response = client.post(
        "/webhook", content=body, headers={"X-Hub-Signature-256": "sha256=errado"}
    )
    assert response.status_code == 403


def test_post_missing_signature():
    body = _text_payload()
    response = client.post("/webhook", content=body)
    assert response.status_code == 403


def test_post_status_update_ignored():
    """Eventos de status (entregue/lido) não têm 'messages' e não quebram nada."""
    import json

    body = json.dumps(
        {
            "object": "whatsapp_business_account",
            "entry": [{"changes": [{"value": {"statuses": [{"status": "delivered"}]}}]}],
        }
    ).encode()
    response = client.post(
        "/webhook", content=body, headers={"X-Hub-Signature-256": _sign(body)}
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_post_invalid_json():
    body = b"{json invalido"
    response = client.post(
        "/webhook", content=body, headers={"X-Hub-Signature-256": _sign(body)}
    )
    assert response.status_code == 400


def _post_signed(payload) -> object:
    import json

    body = json.dumps(payload).encode()
    return client.post(
        "/webhook", content=body, headers={"X-Hub-Signature-256": _sign(body)}
    )


def test_post_payload_not_a_dict():
    """JSON válido mas não-objeto não pode virar 500 (a Meta reenviaria)."""
    response = _post_signed(["entry"])
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_post_malformed_nested_structure():
    response = _post_signed(
        {
            "entry": [
                "nao-e-dict",
                {"changes": "nao-e-lista"},
                {"changes": [{"value": {"messages": [{"type": "text", "from": "5517999999999", "text": "oi"}]}}]},
                {"changes": [{"value": {"messages": [{"type": "text", "text": {"body": "sem remetente"}}]}}]},
            ]
        }
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_reply_network_error_does_not_raise(monkeypatch):
    """Falha de rede na Graph API é só log: o webhook segue devolvendo 200."""
    import asyncio

    import httpx

    class FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            raise httpx.ConnectError("sem rede")

    monkeypatch.setattr(main_module, "WHATSAPP_TOKEN", "token-de-teste")
    monkeypatch.setattr(main_module, "PHONE_NUMBER_ID", "123456")
    monkeypatch.setattr(main_module.httpx, "AsyncClient", FailingClient)

    asyncio.run(main_module._reply("5517999999999", "oi"))
