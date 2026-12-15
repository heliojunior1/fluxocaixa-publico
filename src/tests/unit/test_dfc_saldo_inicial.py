"""Motor do saldo inicial bancário do DFC por conta (relatorios R24) — puro."""
from datetime import date
from decimal import Decimal

import pytest

# importar `fluxocaixa` sem a fixture `app` cria o engine no banco de desenvolvimento
pytestmark = pytest.mark.usefixtures("app")

D = Decimal


def _conta(seq, num, banco="001", inativa=None):
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import ContaDfc

    return ContaDfc(seq, banco, f"Banco {banco}", "0001", num, f"Conta {num}", inativa)


def _calc(datas, posicoes, lancamentos=None, contas=None, feriados=frozenset(),
          limite=date(2100, 1, 1), filtro=None):
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import calcular_saldos_por_data

    contas = contas or {1: _conta(1, "A")}
    return calcular_saldos_por_data(datas, posicoes, lancamentos or {}, contas, set(feriados),
                                    limite, filtro)


# 2027-03-05 sexta, 06 sábado, 07 domingo, 08 segunda
SEX, SAB, DOM, SEG = date(2027, 3, 5), date(2027, 3, 6), date(2027, 3, 7), date(2027, 3, 8)


def test_posicao_propria():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import POSICAO_PROPRIA

    [c] = _calc([SEX], {1: [(SEX, D("100"))]})
    assert (c.valor, c.tipo, c.referencia, c.contas_sem_posicao) == (D("100"), POSICAO_PROPRIA, SEX, [])


def test_fim_de_semana_encadeia_com_os_lancamentos_do_intervalo():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import CALCULADO_DIA_NAO_UTIL, DIA_NAO_UTIL

    [c] = _calc([DOM], {1: [(SEX, D("100"))]},
                lancamentos={(1, SEX): D("999"), (1, SAB): D("-30"), (1, DOM): D("5")})
    # o lançamento da sexta já está na posição da sexta (exclusive)
    assert (c.valor, c.tipo, c.referencia) == (D("75"), CALCULADO_DIA_NAO_UTIL, SEX)
    assert [x["situacao"] for x in c.contas_sem_posicao] == [DIA_NAO_UTIL]
    assert c.contas_sem_posicao[0]["data_ultima_posicao"] == SEX


def test_dia_util_sem_posicao_fica_fora_e_a_coluna_e_incompleta():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import POSICAO_INCOMPLETA, SEM_ARQUIVO

    contas = {1: _conta(1, "A"), 2: _conta(2, "B")}
    [c] = _calc([SEG], {1: [(SEG, D("10"))], 2: [(SEX, D("20"))]}, contas=contas)
    assert (c.valor, c.tipo, c.referencia) == (D("10"), POSICAO_INCOMPLETA, SEG)
    assert [(x["num_conta"], x["situacao"]) for x in c.contas_sem_posicao] == [("B", SEM_ARQUIVO)]


def test_feriado_bancario_e_dia_nao_util():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import CALCULADO_DIA_NAO_UTIL

    [c] = _calc([SEG], {1: [(SEX, D("100"))]}, feriados={SEG})
    assert (c.valor, c.tipo) == (D("100"), CALCULADO_DIA_NAO_UTIL)


def test_precedencia_incompleta_vence_calculada():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import POSICAO_INCOMPLETA, SEM_ARQUIVO

    contas = {1: _conta(1, "A"), 2: _conta(2, "B")}
    [c] = _calc([SEG], {1: [(SEX, D("1"))], 2: [(date(2027, 3, 4), D("2"))]},
                contas=contas, feriados={SEG})
    # conta 1 encadeia (sáb, dom, seg feriado); conta 2 parou na quinta (sexta útil)
    assert (c.tipo, c.valor) == (POSICAO_INCOMPLETA, D("1"))
    assert c.contas_sem_posicao[0]["situacao"] == SEM_ARQUIVO  # sem arquivo primeiro
    assert c.referencia == SEX


def test_referencia_e_a_posicao_mais_antiga_usada():
    contas = {1: _conta(1, "A"), 2: _conta(2, "B")}
    [c] = _calc([DOM], {1: [(DOM, D("1"))], 2: [(SEX, D("2"))]}, contas=contas)
    assert c.referencia == SEX and c.valor == D("3")


def test_todas_fora_valor_ausente_e_nao_zero():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import POSICAO_INCOMPLETA

    [c] = _calc([SEG], {1: [(date(2027, 3, 1), D("5"))]})
    assert (c.valor, c.tipo, c.referencia) == (None, POSICAO_INCOMPLETA, None)
    assert len(c.contas_sem_posicao) == 1


def test_zero_registrado_e_zero():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import POSICAO_PROPRIA

    [c] = _calc([SEX], {1: [(SEX, D("0"))]})
    assert (c.valor, c.tipo) == (D("0"), POSICAO_PROPRIA)


def test_sem_universo_e_data_depois_do_limite_sem_posicao():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import POSICAO_PROPRIA, SEM_POSICAO

    a, b, c = _calc([SEX, SAB, DOM], {1: [(SAB, D("1")), (DOM, D("2"))]}, limite=SAB)
    assert (a.valor, a.tipo) == (None, SEM_POSICAO)        # nenhuma posição até a data
    assert (b.valor, b.tipo) == (D("1"), POSICAO_PROPRIA)
    assert (c.valor, c.tipo) == (None, SEM_POSICAO)        # depois do limite, mesmo com dado


def test_conta_inativa_sai_do_universo_na_data_da_inativacao():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import POSICAO_PROPRIA, SEM_POSICAO

    contas = {1: _conta(1, "A", inativa=SAB)}
    a, b = _calc([SEX, SAB], {1: [(SEX, D("1")), (SAB, D("2"))]}, contas=contas)
    assert (a.valor, a.tipo) == (D("1"), POSICAO_PROPRIA)
    assert (b.valor, b.tipo) == (None, SEM_POSICAO)


def test_filtro_de_contas():
    contas = {1: _conta(1, "A"), 2: _conta(2, "B")}
    [c] = _calc([SEX], {1: [(SEX, D("1"))], 2: [(SEX, D("2"))]}, contas=contas, filtro={2})
    assert c.valor == D("2")


def test_lista_ordenada_sem_arquivo_primeiro_depois_banco_e_conta():
    contas = {1: _conta(1, "Z", "104"), 2: _conta(2, "B", "001"), 3: _conta(3, "C", "001")}
    posicoes = {1: [(date(2027, 3, 4), D("1"))], 2: [(SEX, D("1"))], 3: [(date(2027, 3, 4), D("1"))]}
    [c] = _calc([DOM], posicoes, contas=contas)
    assert [x["num_conta"] for x in c.contas_sem_posicao] == ["C", "Z", "B"]


def test_inicio_dos_lancamentos():
    from fluxocaixa.services.relatorio.dfc_saldo_inicial import inicio_dos_lancamentos

    contas = {1: _conta(1, "A"), 2: _conta(2, "B")}
    posicoes = {1: [(SEX, D("1"))], 2: [(date(2027, 3, 1), D("1"))]}
    # conta 2 parou numa segunda: não encadeia — não puxa a janela para trás
    assert inicio_dos_lancamentos([DOM], posicoes, contas, set(), date(2100, 1, 1)) == SAB
    # duas encadeáveis: vale a MENOR última posição
    posicoes = {1: [(SEX, D("1"))], 2: [(SAB, D("1"))]}
    assert inicio_dos_lancamentos([DOM], posicoes, contas, set(), date(2100, 1, 1)) == SAB
    assert inicio_dos_lancamentos([SEX], {1: [(SEX, D("1"))]}, {1: contas[1]}, set(),
                                  date(2100, 1, 1)) is None


def test_ordem_por_banco_com_tres_digitos():
    contas = {1: _conta(1, "A", "104"), 2: _conta(2, "B", "33")}
    posicoes = {1: [(date(2027, 3, 4), D("1"))], 2: [(date(2027, 3, 4), D("1"))]}
    [c] = _calc([DOM], posicoes, contas=contas)
    assert [x["cod_banco"] for x in c.contas_sem_posicao] == ["33", "104"]
