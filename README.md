# WhatsApp Webhook — FastAPI

Exemplo mínimo de webhook da **WhatsApp Cloud API** com **FastAPI**: verificação do webhook, validação da assinatura HMAC e leitura de mensagens de texto — sem token real, sem segredo commitado.

> Projeto de estudo/exemplo. Não é um produto em produção e não contém código, dados ou clientes de nenhum empregador.

## O que faz

- `GET /webhook` — handshake de verificação que a Meta exige ao cadastrar o webhook (`hub.mode`, `hub.verify_token`, `hub.challenge`).
- `POST /webhook` — recebe os eventos da WhatsApp Cloud API:
  - valida o header `X-Hub-Signature-256` (HMAC-SHA256 com o App Secret) quando `APP_SECRET` está configurado;
  - lê mensagens de texto e registra no log;
  - se `WHATSAPP_TOKEN` e `PHONE_NUMBER_ID` estiverem configurados, responde com um eco simples pela Graph API; senão, só registra no log.
- `GET /health` — health check para Docker/deploy.

## Stack

Python 3.12 · FastAPI · Uvicorn · httpx · pytest · Docker

## Como rodar

```bash
cp .env.example .env   # edite com os valores do seu app na Meta (ou deixe vazio para testar local)
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### Com Docker

```bash
docker build -t whatsapp-webhook .
docker run -p 8000:8000 --env-file .env whatsapp-webhook
```

### Testes

```bash
pip install -r requirements-dev.txt
pytest
```

## Testando o webhook na mão

Verificação (handshake):

```bash
curl "http://localhost:8000/webhook?hub.mode=subscribe&hub.verify_token=meu-token-de-verificacao&hub.challenge=12345"
# devolve: 12345
```

Mensagem com assinatura válida (troque `APP_SECRET` pelo seu):

```bash
BODY='{"object":"whatsapp_business_account","entry":[{"changes":[{"value":{"messages":[{"from":"5517999999999","type":"text","text":{"body":"Olá!"}}]}}]}]}'
SIG="sha256=$(echo -n "$BODY" | openssl dgst -sha256 -hmac "$APP_SECRET" | cut -d' ' -f2)"
curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -H "X-Hub-Signature-256: $SIG" \
  -d "$BODY"
# devolve: {"status": "ok"}
```

## Configuração

| Variável | Obrigatória | Para que serve |
|---|---|---|
| `VERIFY_TOKEN` | sim | Token que a Meta envia no handshake de verificação |
| `APP_SECRET` | em produção | App Secret da Meta, para validar a assinatura HMAC |
| `WHATSAPP_TOKEN` | não | Token da WhatsApp Cloud API (sem ele, só registra no log) |
| `PHONE_NUMBER_ID` | não | ID do número de telefone no WhatsApp Business |
| `GRAPH_API_VERSION` | não | Versão da Graph API (padrão: `v21.0`) |

## O que eu aprendi fazendo isso

- O handshake de verificação da Meta é só um GET que devolve o `hub.challenge` — simples, mas se o token não conferir, o webhook nem é cadastrado.
- Validar a assinatura HMAC não é opcional em produção: sem ela, qualquer um pode postar eventos falsos no seu endpoint. Usei `hmac.compare_digest` para não vazar informação por timing.
- O webhook precisa devolver 200 rápido para payloads válidos; se demorar ou falhar, a Meta reenvia o evento.
- Separar "receber e registrar" de "responder pela Graph API" deixa o exemplo testável sem token real — os testes cobrem os dois caminhos sem nenhuma chamada externa.

## Limites

- Exemplo educacional: responde só mensagens de texto, com um eco simples. Não trata mídia, templates, botões nem filas.
- Sem token configurado, nada é enviado de volta — o comportamento é só log.
- Não use em produção sem HTTPS, sem `APP_SECRET` e sem tratar reenvios/idempotência.

## Licença

MIT — veja [LICENSE](LICENSE).

---

Luis Gustavo da Silva Prado — [LinkedIn](https://www.linkedin.com/in/luisprado-)
