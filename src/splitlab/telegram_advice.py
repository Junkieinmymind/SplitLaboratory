"""Private, read-only next steps based on the same facts as the Mini App."""

from tortoise.transactions import in_transaction

from splitlab.bnpl import get_wallet, split_amount_into_four
from splitlab.models import DemoProfile, Product
from splitlab.money import format_money, parse_money
from splitlab.payment_summary import payment_totals
from splitlab.risk import calculate_limit_minor
from splitlab.underwriting import get_history_kind


def payment_step(stats, balance):
    due = stats["next_due"]
    shortage = parse_money(stats["next_total"]) - balance
    intro = ("Есть просрочка. Новые покупки временно заблокированы. Старейший срок"
             if stats["overdue"] else "Ближайший срок")
    action = (f"Не хватает {format_money(shortage)} ₽. Пополни учебный кошелёк."
              if shortage > 0 else "На эту дату средств хватает. Оплати взносы вручную.")
    return f"{intro} — {due:%d.%m.%Y}. За эту дату к оплате {stats['next_total']} ₽.\n{action} /payments"


async def next_step(owner):
    """Called after schedule refresh, between two checks of the Telegram link."""
    async with in_transaction():
        stats = await payment_totals(owner)
        if stats["next_due"]:
            wallet = await get_wallet(owner)
            return payment_step(stats, wallet["balance_minor"]), True

        profile = await DemoProfile.filter(user_id=owner).first()
        if not profile:
            return ("Нет сохранённого учебного профиля. Разовый расчёт доступен в Mini App без сохранения. "
                    "Используй только вымышленные данные. Пример без входа — /tour."), False
        history = await get_history_kind(owner)
        decision = calculate_limit_minor(
            income_minor=profile.monthly_income_minor,
            monthly_expenses_minor=profile.monthly_expenses_minor,
            existing_obligations_minor=profile.monthly_obligations_minor,
            history=history,
            requested_amount_minor=1,
        )
        limit = decision.approved_limit_minor
        if not decision.approved:
            return ("Расчётный лимит ниже минимума рассрочки. Проверь расходы и обязательства "
                    "в учебном профиле. Оформление сейчас недоступно."), False
        products = await Product.filter(
            is_active=True, price_minor__gte=4, price_minor__lte=limit,
        ).order_by("price_minor", "product_id").limit(2)

    lines = [f"По сохранённому профилю и истории платежей лимит — {format_money(limit)} ₽."]
    if not products:
        lines.append("Сейчас в каталоге нет товаров в пределах лимита.")
    else:
        lines.append("Варианты по возрастанию цены")
        for product in products:
            first = split_amount_into_four(product.price_minor)[0]
            lines.append(f"• {product.name} — {format_money(product.price_minor)} ₽, первый взнос {format_money(first)} ₽")
        lines.append("Каждый вариант рассчитан отдельно. Решение будет принято при подаче заявки в Mini App.")
    return "\n".join(lines), False
