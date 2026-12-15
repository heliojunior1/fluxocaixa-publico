"""Calendário de conferência das regras (porte da referência).

Diária: o próprio dia. Semanal: o próximo dia da semana pedido (ou o mesmo).
Mensal: o dia D do mês (1–28). Quadrimestral: 1º de janeiro, maio e setembro.
"""
from datetime import date, timedelta

DIAS_DA_SEMANA = ('segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira')
QUADRIMESTRES = (1, 5, 9)


def primeira_a_partir_de(periodicidade: str, dia: int | None, inicio: date) -> date:
    """Primeira data de conferência em `inicio` ou depois."""
    if periodicidade == 'D':
        return inicio
    if periodicidade == 'S':
        # `dia` 1..5 = segunda..sexta (isoweekday)
        return inicio + timedelta(days=(int(dia) - inicio.isoweekday()) % 7)
    if periodicidade == 'M':
        candidata = date(inicio.year, inicio.month, int(dia))
        if candidata < inicio:
            ano, mes = (inicio.year + 1, 1) if inicio.month == 12 else (inicio.year, inicio.month + 1)
            candidata = date(ano, mes, int(dia))
        return candidata
    for ano in (inicio.year, inicio.year + 1):
        for mes in QUADRIMESTRES:
            candidata = date(ano, mes, 1)
            if candidata >= inicio:
                return candidata
    raise ValueError(periodicidade)  # inalcançável


def proxima_depois_de(periodicidade: str, dia: int | None, conferida: date) -> date:
    """Próxima conferência: a primeira a partir do dia seguinte ao conferido."""
    return primeira_a_partir_de(periodicidade, dia, conferida + timedelta(days=1))


def anteriores(periodicidade: str, hoje: date, n: int = 6) -> list[date]:
    """As `n` datas anteriores a hoje pela periodicidade (testar antes de
    salvar): hoje − k dias, semanas, meses ou 4k meses."""
    saida = []
    for k in range(1, n + 1):
        if periodicidade == 'D':
            saida.append(hoje - timedelta(days=k))
        elif periodicidade == 'S':
            saida.append(hoje - timedelta(weeks=k))
        else:
            meses = k if periodicidade == 'M' else 4 * k
            total = hoje.year * 12 + (hoje.month - 1) - meses
            ano, mes = divmod(total, 12)
            ultimo = [31, 29 if (ano % 4 == 0 and (ano % 100 != 0 or ano % 400 == 0)) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mes]
            saida.append(date(ano, mes + 1, min(hoje.day, ultimo)))
    return saida
