"""Webhook de exemplo da WhatsApp Cloud API com FastAPI.

Exemplo educacional e mínimo: verificação do webhook, validação da
assinatura HMAC (X-Hub-Signature-256) e leitura de mensagens de texto.

Nenhum token real está embutido aqui. Configure as variáveis de ambiente
a partir do arquivo `.env.example`.
"""

import hashlib
import hmac
import json
import logging
import os
from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse

logger = logging.getLogger("whatsapp-webhook")
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "meu-token-de-verificacao")
APP_SECRET = os.getenv("APP_SECRET", "")
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID", "")
GRAPH_API_VERSION = os.getenv("GRAPH_API_VERSION", "v21.0")

app = FastAPI(title="WhatsApp Webhook (exemplo)", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Health check simples, útil para Docker e para o uptime do deploy."""
    return {"status": "ok"}


@app.get("/webhook")
def verify_webhook(request: Request) -> Response:
    """Handshake de verificação do webhook (Meta chama com GET).

    A Meta envia `hub.mode=subscribe`, `hub.verify_token` e
    `hub.challenge`. Se o token conferir, devolvemos o challenge
    como texto puro; senão, 403.
    """
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    if (
        mode == "subscribe"
        and token
        and hmac.compare_digest(token, VERIFY_TOKEN)
        and challenge
    ):
        logger.info("Webhook verificado com sucesso.")
        return PlainTextResponse(challenge)

    logger.warning("Tentativa de verificação com token inválido.")
    return PlainTextResponse("Forbidden", status_code=403)


def _signature_is_valid(body: bytes, signature_header: str | None) -> bool:
    """Valida o header X-Hub-Signature-256 contra o APP_SECRET.

    Se APP_SECRET não estiver configurado, a validação é ignorada
    (modo de desenvolvimento local). Em produção, configure-o sempre.
    """
    if not APP_SECRET:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={expected}", signature_header)


async def _reply(to: str, text: str) -> None:
    """Envia uma mensagem de texto pela Graph API (só se houver token).

    Sem WHATSAPP_TOKEN e PHONE_NUMBER_ID configurados, apenas registra
    no log — o webhook continua funcionando e devolvendo 200.
    """
    if not WHATSAPP_TOKEN or not PHONE_NUMBER_ID:
        logger.info("Sem token configurado: resposta não enviada (só log).")
        return
    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{PHONE_NUMBER_ID}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": text},
    }
    headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}"}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        # Falha de rede ao responder não pode virar 500 no webhook:
        # a Meta reenviaria o evento e a mensagem seria processada de novo.
        logger.error("Falha de rede ao enviar resposta: %s", exc)
        return
    if response.status_code >= 400:
        logger.error("Falha ao enviar resposta: %s %s", response.status_code, response.text)
    else:
        logger.info("Resposta enviada para %s.", to)


def _handle_text_message(message: dict[str, Any]) -> tuple[str, str] | None:
    """Extrai remetente e texto de uma mensagem recebida.

    Retorna a tupla (remetente, texto) ou None se não for texto.
    """
    if message.get("type") != "text":
        logger.info("Mensagem não-texto ignorada (tipo: %s).", message.get("type"))
        return None
    sender = message.get("from", "")
    text_obj = message.get("text", {})
    text = text_obj.get("body", "") if isinstance(text_obj, dict) else ""
    if not isinstance(sender, str) or not sender or not isinstance(text, str) or not text:
        logger.info("Mensagem de texto incompleta ignorada.")
        return None
    logger.info("Mensagem de %s: %s", sender, text)
    return sender, text


@app.post("/webhook")
async def receive_webhook(request: Request) -> Response:
    """Recebe eventos da WhatsApp Cloud API (POST).

    1. Valida a assinatura HMAC do corpo (quando APP_SECRET existe).
    2. Percorre entry -> changes -> value.messages.
    3. Para cada mensagem de texto, registra no log e, se houver token,
       responde com um eco simples.
    4. Sempre devolve 200 para payloads válidos — senão a Meta reenvia.
    """
    body = await request.body()
    if not _signature_is_valid(body, request.headers.get("X-Hub-Signature-256")):
        logger.warning("Assinatura inválida no POST /webhook.")
        return JSONResponse({"error": "invalid signature"}, status_code=403)

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return JSONResponse({"error": "invalid json"}, status_code=400)

    # JSON válido com estrutura inesperada não deve virar 500: a Meta
    # reenviaria o evento. Trechos malformados são só ignorados.
    entries = payload.get("entry", []) if isinstance(payload, dict) else []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        changes = entry.get("changes", [])
        for change in changes if isinstance(changes, list) else []:
            if not isinstance(change, dict):
                continue
            value = change.get("value", {})
            messages = value.get("messages", []) if isinstance(value, dict) else []
            for message in messages if isinstance(messages, list) else []:
                if not isinstance(message, dict):
                    continue
                handled = _handle_text_message(message)
                if handled:
                    sender, text = handled
                    await _reply(sender, f"Recebi: {text}")

    return JSONResponse({"status": "ok"})
