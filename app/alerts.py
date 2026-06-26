"""Envio ativo de mensagens e alertas proativos via Twilio REST API."""

import logging
import os

from twilio.rest import Client

from app import database

logger = logging.getLogger(__name__)

_twilio: Client | None = None


def get_twilio() -> Client:
    global _twilio
    if _twilio is None:
        _twilio = Client(
            os.environ["TWILIO_ACCOUNT_SID"],
            os.environ["TWILIO_AUTH_TOKEN"],
        )
    return _twilio


def fmt_brl(value) -> str:
    """Formata um número como moeda brasileira: R$ 1.234,56."""
    if value is None:
        return "R$ 0,00"
    s = f"{float(value):,.2f}"
    # troca separadores: 1,234.56 -> 1.234,56
    s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def send_whatsapp_message(to_phone: str, message: str) -> str:
    """Envia uma mensagem ativa de WhatsApp (não é resposta a webhook)."""
    client = get_twilio()
    from_ = os.environ["TWILIO_WHATSAPP_FROM"]
    to = to_phone if to_phone.startswith("whatsapp:") else f"whatsapp:{to_phone}"
    msg = client.messages.create(from_=from_, to=to, body=message)
    logger.info("Mensagem ativa enviada para %s (sid=%s)", to, msg.sid)
    return msg.sid


async def check_and_send_alerts(phone: str) -> int:
    """Envia lembretes proativos de contas que vencem nos próximos 3 dias."""
    bills = await database.get_bills_due_soon(phone, days_ahead=3)
    sent = 0
    for bill in bills:
        days = bill.get("days_until", 0)
        quando = "hoje" if days == 0 else f"em {days} dia(s)"
        message = (
            f"⚠️ Lembrete: {bill['name']} vence {quando} — "
            f"{fmt_brl(bill['amount'])}"
        )
        try:
            send_whatsapp_message(phone, message)
            sent += 1
        except Exception:
            logger.exception("Falha ao enviar lembrete de '%s' para %s", bill["name"], phone)
    return sent


def check_budget_alerts(phone: str, category: str, current_total: float, limit: float) -> str:
    """Retorna um aviso (string) quando o orçamento atingiu 80% ou estourou.

    A string deve ser embutida na resposta normal — não é enviada à parte.
    """
    if not limit or current_total < limit * 0.8:
        return ""

    pct = current_total / limit * 100
    if current_total > limit:
        return (
            f"🚨 Orçamento de {category} ESTOURADO: "
            f"{fmt_brl(current_total)} / {fmt_brl(limit)} ({pct:.0f}%)"
        )
    return (
        f"⚠️ Atenção: {category} já em {pct:.0f}% do orçamento "
        f"({fmt_brl(current_total)} / {fmt_brl(limit)})"
    )
