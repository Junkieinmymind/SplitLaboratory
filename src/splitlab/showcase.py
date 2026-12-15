"""A reproducible, offline walkthrough using the same model as the application."""

from splitlab.risk import calculate_limit_minor
from splitlab.simulator import split_into_four


def walkthrough() -> list[str]:
    def quote(amount, history):
        return calculate_limit_minor(9000000, 3500000, 1000000, history, amount * 100)

    base = quote(8000, "no_history")
    late = quote(8000, "late")
    parts = split_into_four(8000)
    return [
        "Анкета · 90 000 ₽ дохода, 35 000 ₽ расходов и 10 000 ₽ обязательств. "
        f"После расходов осталось {base.disposable_income_minor // 100} ₽.",
        f"Лимит · {base.approved_limit_minor // 100} ₽. На монитор за 18 000 ₽ не хватает, "
        "наушники за 8 000 ₽ доступны.",
        "Заказ · четыре недели. Взносы в рублях: " + " · ".join(map(str, parts)) + ".",
        f"Первый взнос внесён. Из 8 000 ₽ на кошельке осталось {8000 - parts[0]} ₽.",
        "Второй срок пропущен. При активной просрочке следующая покупка временно закрыта.",
        f"Взнос погашен с задержкой. При прежней анкете учебный лимит теперь {late.approved_limit_minor // 100} ₽.",
        f"Заказ закрыт. Внесено {sum(parts)} ₽, остаток 0 ₽. Это пример без изменений твоего счёта.",
    ]


def main():
    steps = walkthrough()
    for i, text in enumerate(steps, 1):
        print(f"{i}/{len(steps)} · {text}")


if __name__ == "__main__":
    main()
