"""Camada de acesso ao Supabase (cliente async)."""

import logging
import os
from datetime import datetime, timedelta, timezone

from supabase import AsyncClient, acreate_client

logger = logging.getLogger(__name__)

_client: AsyncClient | None = None


async def get_client() -> AsyncClient:
    """Retorna (criando uma única vez) o cliente async do Supabase."""
    global _client
    if _client is None:
        url = os.environ["SUPABASE_URL"]
        key = os.environ["SUPABASE_KEY"]
        _client = await acreate_client(url, key)
    return _client


# ----------------------------------------------------------------------
# Perfil financeiro
# ----------------------------------------------------------------------

async def get_financial_profile(phone: str) -> dict:
    """Carrega o perfil financeiro completo do usuário."""
    client = await get_client()

    profile = (
        await client.table("financial_profile")
        .select("*")
        .eq("phone", phone)
        .execute()
    )
    salary = float(profile.data[0]["salary"]) if profile.data and profile.data[0]["salary"] is not None else None

    fixed_bills = (
        await client.table("fixed_bills")
        .select("*")
        .eq("phone", phone)
        .eq("active", True)
        .execute()
    ).data

    budgets = (
        await client.table("budgets")
        .select("*")
        .eq("phone", phone)
        .execute()
    ).data

    cards = (
        await client.table("credit_cards")
        .select("*")
        .eq("phone", phone)
        .execute()
    ).data

    expenses_summary = await get_expenses_summary(phone)

    return {
        "salary": salary,
        "fixed_bills": fixed_bills,
        "budgets": budgets,
        "cards": cards,
        "expenses_summary": expenses_summary,
    }


async def upsert_salary(phone: str, amount: float) -> None:
    client = await get_client()
    await (
        client.table("financial_profile")
        .upsert(
            {
                "phone": phone,
                "salary": amount,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        .execute()
    )
    logger.info("Salário atualizado para %s", phone)


async def upsert_fixed_bill(phone: str, name: str, amount: float, due_day: int | None) -> None:
    client = await get_client()
    await (
        client.table("fixed_bills")
        .upsert(
            {
                "phone": phone,
                "name": name,
                "amount": amount,
                "due_day": due_day,
                "active": True,
            },
            on_conflict="phone,name",
        )
        .execute()
    )
    logger.info("Conta fixa '%s' salva para %s", name, phone)


async def upsert_budget(phone: str, category: str, limit: float) -> None:
    client = await get_client()
    await (
        client.table("budgets")
        .upsert(
            {
                "phone": phone,
                "category": category,
                "monthly_limit": limit,
            },
            on_conflict="phone,category",
        )
        .execute()
    )
    logger.info("Orçamento de '%s' salvo para %s", category, phone)


async def upsert_card(phone: str, name: str, credit_limit: float | None, closing_day: int | None) -> None:
    client = await get_client()
    await (
        client.table("credit_cards")
        .upsert(
            {
                "phone": phone,
                "name": name,
                "credit_limit": credit_limit,
                "closing_day": closing_day,
            },
            on_conflict="phone,name",
        )
        .execute()
    )
    logger.info("Cartão '%s' salvo para %s", name, phone)


async def save_expense(
    phone: str,
    amount: float,
    description: str,
    category: str,
    card: str | None = None,
) -> None:
    client = await get_client()
    await (
        client.table("expenses")
        .insert(
            {
                "phone": phone,
                "amount": amount,
                "description": description,
                "category": category,
                "card": card,
            }
        )
        .execute()
    )
    logger.info("Gasto de %.2f (%s) salvo para %s", amount, category, phone)


async def get_expenses_summary(phone: str, days: int = 30) -> dict:
    """Resumo dos gastos dos últimos N dias."""
    client = await get_client()
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    rows = (
        await client.table("expenses")
        .select("*")
        .eq("phone", phone)
        .gte("created_at", since)
        .execute()
    ).data

    total = 0.0
    by_category: dict[str, float] = {}
    by_card: dict[str, float] = {}

    for r in rows:
        amount = float(r["amount"])
        total += amount

        category = r.get("category") or "outros"
        by_category[category] = by_category.get(category, 0.0) + amount

        card = r.get("card")
        if card:
            by_card[card] = by_card.get(card, 0.0) + amount

    return {
        "total": total,
        "count": len(rows),
        "by_category": by_category,
        "by_card": by_card,
    }


async def get_bills_due_soon(phone: str, days_ahead: int = 3) -> list[dict]:
    """Contas fixas cujo dia de vencimento cai nos próximos N dias."""
    client = await get_client()
    bills = (
        await client.table("fixed_bills")
        .select("*")
        .eq("phone", phone)
        .eq("active", True)
        .execute()
    ).data

    today = datetime.now(timezone.utc).date()
    result: list[dict] = []

    for bill in bills:
        due_day = bill.get("due_day")
        if not due_day:
            continue
        for offset in range(days_ahead + 1):
            target = today + timedelta(days=offset)
            if target.day == due_day:
                result.append({**bill, "days_until": offset})
                break

    return result


async def get_all_phones() -> list[str]:
    """Lista todos os telefones conhecidos (para disparo de alertas)."""
    client = await get_client()
    phones: set[str] = set()
    for table in ("financial_profile", "fixed_bills"):
        rows = (await client.table(table).select("phone").execute()).data
        for r in rows:
            if r.get("phone"):
                phones.add(r["phone"])
    return list(phones)
