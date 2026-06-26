"""FastAPI: webhook do Twilio, disparo de alertas e healthcheck."""

import logging

from dotenv import load_dotenv

load_dotenv()

from fastapi import BackgroundTasks, FastAPI, Form

from app import database
from app.agent import process_message
from app.alerts import check_and_send_alerts, send_whatsapp_message

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Finance Agent")


@app.get("/health")
async def health():
    return {"status": "ok"}


async def process_and_reply(phone: str, body: str) -> None:
    """Processa a mensagem e envia a resposta de forma ativa (REST do Twilio).

    Executado em background para que o webhook responda ao Twilio na hora,
    evitando o timeout de 15 segundos.
    """
    try:
        reply = await process_message(phone, body)
    except Exception:
        logger.exception("Erro ao processar mensagem de %s", phone)
        reply = (
            "Desculpe, tive um problema ao processar sua mensagem. "
            "Tente novamente em instantes."
        )

    try:
        send_whatsapp_message(phone, reply)
    except Exception:
        logger.exception("Falha ao enviar resposta para %s", phone)


@app.post("/webhook")
async def webhook(
    background_tasks: BackgroundTasks,
    From: str = Form(...),
    Body: str = Form(...),
):
    """Responde ao Twilio imediatamente e processa em background."""
    phone = From.replace("whatsapp:", "")
    logger.info("Mensagem recebida de %s", phone)

    background_tasks.add_task(process_and_reply, phone, Body)
    return ""


@app.post("/run-alerts")
async def run_alerts():
    """Dispara alertas proativos para todos os usuários (chamado via cron)."""
    phones = await database.get_all_phones()
    total_sent = 0
    for phone in phones:
        try:
            total_sent += await check_and_send_alerts(phone)
        except Exception:
            logger.exception("Falha ao processar alertas de %s", phone)
    logger.info("Alertas processados: %d usuários, %d mensagens", len(phones), total_sent)
    return {"users": len(phones), "messages_sent": total_sent}
