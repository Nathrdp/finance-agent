"""Lógica principal do agente: interpreta a mensagem com o Groq (Llama) e age."""

import json
import logging
import os
from datetime import datetime

from groq import AsyncGroq

from app import database
from app.alerts import check_budget_alerts, fmt_brl

logger = logging.getLogger(__name__)

MODEL = "llama-3.3-70b-versatile"

def get_groq() -> AsyncGroq:
    return AsyncGroq(api_key=os.environ["GROQ_API_KEY"])


# ----------------------------------------------------------------------
# System prompt
# ----------------------------------------------------------------------

INSTRUCTIONS = """
Analise a mensagem do usuário e retorne SOMENTE um JSON válido — sem texto
fora do JSON, sem blocos de markdown — com esta estrutura:

{
  "intent": "register_expense" | "register_salary" | "register_bill" | "register_budget" | "register_card" | "query_summary" | "query_balance" | "query_card" | "unknown",
  "data": { ... campos relevantes para a intent ... },
  "reply": "resposta em português, amigável, com números e porcentagens"
}

Campos de "data" por intent:
- register_expense: {"amount": number, "description": string, "category": string, "card": string|null}
    categorias válidas: alimentação, transporte, saúde, lazer, moradia, educação, compras, outros
    "card" é o nome do cartão SE o usuário mencionar, senão null.
- register_salary: {"amount": number}
- register_bill: {"name": string, "amount": number, "due_day": int|null}
- register_budget: {"category": string, "limit": number}
- register_card: {"name": string, "credit_limit": number|null, "closing_day": int|null}
- query_summary: {}  (resuma os gastos do mês com base nos dados acima)
- query_balance: {}  (calcule: salário - soma(contas fixas) - total de gastos)
- query_card: {"card_name": string}  (gastos no cartão + % do limite usado)
- unknown: {}  (quando não entender a mensagem)

Regras para a "reply":
- Sempre em português (pt-BR), valores no formato R$ 1.234,56.
- Use os dados do perfil acima para calcular números reais e porcentagens.
- Para query_summary, query_balance e query_card, calcule e já escreva a resposta final.
- Você se chama Cláudio, é amigável e usa emojis quando faz sentido.

Exemplos de formato esperado:

Gasto registrado:
✅ R$ 35,00 em alimentação
📊 Alimentação este mês: R$ 320,00 / R$ 600,00 (53%)

Resumo mensal:
📊 Resumo do mês
💰 Gastos: R$ 1.840,00
📝 Lançamentos: 23
Por categoria:
• Alimentação: R$ 620,00 (34%)
• Transporte: R$ 380,00 (21%)

Saldo disponível:
💵 Salário: R$ 4.500,00
➖ Contas fixas: R$ 1.290,00
➖ Gastos do mês: R$ 1.840,00
✅ Saldo disponível: R$ 1.370,00 (30% do salário)
"""


def build_system_prompt(profile: dict) -> str:
    salary = profile.get("salary")
    bills = profile.get("fixed_bills") or []
    budgets = profile.get("budgets") or []
    cards = profile.get("cards") or []
    summary = profile.get("expenses_summary") or {}

    salary_str = fmt_brl(salary) if salary else "não informado"

    bills_str = (
        ", ".join(
            f"{b['name']} {fmt_brl(b['amount'])}"
            + (f" (vence dia {b['due_day']})" if b.get("due_day") else "")
            for b in bills
        )
        or "nenhuma cadastrada"
    )

    budgets_str = (
        ", ".join(
            f"{b['category']}: limite {fmt_brl(b['monthly_limit'])}" for b in budgets
        )
        or "nenhum cadastrado"
    )

    cards_str = (
        ", ".join(
            f"{c['name']} (limite {fmt_brl(c['credit_limit'])}"
            + (f", fecha dia {c['closing_day']}" if c.get("closing_day") else "")
            + ")"
            for c in cards
        )
        or "nenhum cadastrado"
    )

    by_category = summary.get("by_category") or {}
    by_card = summary.get("by_card") or {}
    by_category_str = (
        ", ".join(f"{k}: {fmt_brl(v)}" for k, v in by_category.items())
        or "nenhum gasto"
    )
    by_card_str = (
        ", ".join(f"{k}: {fmt_brl(v)}" for k, v in by_card.items())
        or "nenhum gasto no crédito"
    )
    total = summary.get("total", 0.0)
    count = summary.get("count", 0)
    hoje = datetime.now().strftime("%d/%m/%Y")

    header = f"""Você é o assistente financeiro pessoal do usuário, no WhatsApp.
Aqui está o perfil financeiro atual:

SALÁRIO: {salary_str}
CONTAS FIXAS: {bills_str}
ORÇAMENTOS: {budgets_str}
CARTÕES: {cards_str}
GASTOS DO MÊS (últimos 30 dias): total {fmt_brl(total)}, {count} lançamentos
  - por categoria: {by_category_str}
  - por cartão: {by_card_str}

Hoje é {hoje}.
"""

    return header + INSTRUCTIONS


# ----------------------------------------------------------------------
# Parse + execução
# ----------------------------------------------------------------------

def _parse_json(raw: str) -> dict:
    """Extrai o JSON da resposta do modelo de forma tolerante."""
    raw = raw.strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise json.JSONDecodeError("Nenhum objeto JSON encontrado", raw, 0)
    return json.loads(raw[start : end + 1])


async def _post_expense_warnings(phone: str, category: str, card: str | None) -> str:
    """Reavalia orçamento e limite de cartão após salvar um gasto."""
    profile = await database.get_financial_profile(phone)
    summary = profile["expenses_summary"]
    warnings: list[str] = []

    # Alerta de orçamento por categoria
    for b in profile["budgets"]:
        if b["category"] == category:
            current = summary["by_category"].get(category, 0.0)
            warning = check_budget_alerts(phone, category, current, float(b["monthly_limit"]))
            if warning:
                warnings.append(warning)

    # Alerta de 80% do limite do cartão
    if card:
        for c in profile["cards"]:
            if c["name"] == card and c.get("credit_limit"):
                used = summary["by_card"].get(card, 0.0)
                limit = float(c["credit_limit"])
                if used > limit * 0.8:
                    pct = used / limit * 100
                    warnings.append(
                        f"💳 Atenção: cartão {card} já usou {pct:.0f}% do limite "
                        f"({fmt_brl(used)} / {fmt_brl(limit)})"
                    )

    return "\n".join(warnings)


async def _execute_intent(
    phone: str, intent: str, data: dict, reply: str
) -> str:
    if intent == "register_expense":
        amount = float(data["amount"])
        description = data.get("description") or ""
        category = data.get("category") or "outros"
        card = data.get("card")
        await database.save_expense(phone, amount, description, category, card)
        warning = await _post_expense_warnings(phone, category, card)
        if warning:
            reply = f"{reply}\n\n{warning}"

    elif intent == "register_salary":
        await database.upsert_salary(phone, float(data["amount"]))

    elif intent == "register_bill":
        await database.upsert_fixed_bill(
            phone, data["name"], float(data["amount"]), data.get("due_day")
        )

    elif intent == "register_budget":
        await database.upsert_budget(phone, data["category"], float(data["limit"]))

    elif intent == "register_card":
        credit_limit = data.get("credit_limit")
        await database.upsert_card(
            phone,
            data["name"],
            float(credit_limit) if credit_limit is not None else None,
            data.get("closing_day"),
        )

    # Intents de consulta (query_*) e unknown já têm a reply pronta,
    # calculada pelo modelo com base no perfil injetado no system prompt.
    return reply


async def process_message(phone: str, body: str) -> str:
    """Processa uma mensagem recebida e devolve o texto de resposta."""
    profile = await database.get_financial_profile(phone)
    system_prompt = build_system_prompt(profile)

    client = get_groq()
    try:
        response = await client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": body},
            ],
            response_format={"type": "json_object"},
        )
        raw = response.choices[0].message.content
        parsed = _parse_json(raw)
    except json.JSONDecodeError:
        logger.exception("Falha ao parsear JSON do modelo")
        return (
            "Não consegui entender direito sua mensagem. 🤔 "
            "Tente reformular — por exemplo: \"gastei 35 no almoço\"."
        )
    except Exception:
        logger.exception("Erro ao chamar o Groq")
        return (
            "Desculpe, tive um problema ao processar sua mensagem. "
            "Tente novamente em instantes."
        )

    intent = parsed.get("intent", "unknown")
    data = parsed.get("data") or {}
    reply = parsed.get("reply") or "Ok!"

    try:
        return await _execute_intent(phone, intent, data, reply)
    except Exception:
        logger.exception("Erro ao executar a intent '%s'", intent)
        return (
            "Entendi sua mensagem, mas tive um problema ao salvar. "
            "Pode tentar de novo?"
        )
