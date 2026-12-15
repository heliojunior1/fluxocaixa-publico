"""Gerador PURO da planilha do DFC (relatorios R29): lê de volta com openpyxl."""
from decimal import Decimal as D
from io import BytesIO

from openpyxl import load_workbook

from fluxocaixa.services.relatorio.dfc_planilha import (
    FORMATO,
    NOTA_FILTRO,
    Cabecalho,
    gerar,
    nome_do_arquivo,
)

MESES = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]


def _no(number, name, values, children=()):
    return {"id": 1, "number": number, "name": name, "level": 0, "values": values,
            "proj": [False] * len(values), "children": list(children)}


def _dados_realizado_mes():
    """Três dias, sem TOTAIS (realizado)."""
    filho = _no("1.1", "Impostos", [D("10.00"), 0, D("-5.50")])
    return {
        "headers": ["Nome", "01/QUA", "02/QUI", "03/SEX"],
        "dre_data": [_no("1", "Receitas", [D("10.00"), 0, D("-5.50")], [filho])],
        "totals": [D("10.00"), 0, D("-5.50")],
        "saldos_banco_anterior": [D("100.00"), None, D("110.00")],
        "saldos_banco_final": [D("110.00"), None, D("104.50")],
        "saldo_final_bancario": [D("110.00"), None, None],
        "saldo_inicial_tipos": ["POSICAO_PROPRIA", "SEM_POSICAO", "CALCULADO_DIA_NAO_UTIL"],
        "saldo_inicial_referencias": [None, None, "2195-03-01"],
        "saldo_inicial_contas_sem_posicao": [[], [], [
            {"cod_banco": "995", "nome_banco": "Banco Ilha", "num_agencia": "0001", "num_conta": "X-1",
             "dsc_conta": "=HYPERLINK(\"x\")", "data_ultima_posicao": "2195-03-01",
             "situacao": "DIA_NAO_UTIL"}]],
        "projecao_origem": None, "projecao_liquidez": None, "meses_projetados": [],
        "avisos": ["Aviso só da tela."],
    }


def _ler(conteudo):
    return load_workbook(BytesIO(conteudo))["DFC"]


def _linhas(ws):
    return [[c.value for c in linha] for linha in ws.iter_rows()]


def _acha(ws, texto):
    for linha in ws.iter_rows():
        if linha[0].value == texto:
            return linha
    raise AssertionError(f"linha {texto!r} não encontrada")


CAB = Cabecalho(("Período: Mensal — março/2195", "Estratégia: Realizado", NOTA_FILTRO), "mes")


def test_titulo_cabecalho_e_grade_na_ordem():
    ws = _ler(gerar(_dados_realizado_mes(), CAB))
    assert ws.title == "DFC"
    rotulos = [r[0] for r in _linhas(ws)]
    assert rotulos[:5] == ["Demonstrativo do Fluxo de Caixa (DFC)", "Período: Mensal — março/2195",
                           "Estratégia: Realizado", NOTA_FILTRO, None]
    assert _linhas(ws)[5][:4] == ["Qualificador", "01/QUA", "02/QUI", "03/SEX"]
    assert rotulos[6:11] == ["Saldo inicial bancário (D-1)", "1 Receitas", "1.1 Impostos",
                             "Saldo do dia (Receita -Despesa)", "Saldo final calculado"]
    assert rotulos[11] == "Saldo final bancário (extrato)"


def test_valores_numericos_formato_e_ausencia_em_branco():
    ws = _ler(gerar(_dados_realizado_mes(), CAB))
    inicial = _acha(ws, "Saldo inicial bancário (D-1)")
    assert inicial[1].value == 100 and inicial[1].number_format == FORMATO
    assert inicial[2].value is None  # ausência fica em branco
    impostos = _acha(ws, "1.1 Impostos")
    assert impostos[2].value == 0  # zero é zero
    assert impostos[3].value == -5.5 and impostos[3].data_type == "n"
    # realizado: o último dia é um dia, não TOTAIS — tem valor
    assert _acha(ws, "Saldo final calculado")[3].value == 104.5


def test_negrito_recuo_e_agrupamento():
    ws = _ler(gerar(_dados_realizado_mes(), CAB))
    raiz, filho = _acha(ws, "1 Receitas"), _acha(ws, "1.1 Impostos")
    assert raiz[0].font.bold and not filho[0].font.bold
    assert filho[0].alignment.indent == 1
    assert ws.row_dimensions[filho[0].row].outline_level == 1
    assert ws.row_dimensions[raiz[0].row].outline_level == 0
    assert ws.sheet_properties.outlinePr.summaryBelow is False
    assert _acha(ws, "Saldo final calculado")[1].font.bold
    assert ws.freeze_panes == "B7"
    assert ws.column_dimensions["B"].width == 15


def test_notas_e_tabela_de_contas():
    ws = _ler(gerar(_dados_realizado_mes(), CAB))
    textos = [r[0] for r in _linhas(ws)]
    i = textos.index("Notas")
    assert textos[i + 1] == "03/SEX: saldo inicial calculado a partir da posição de 01/03/2195 (dia não útil)."
    assert textos[i + 2] == "Sem posição bancária anterior conhecida: 02/QUI."
    j = textos.index("Contas sem posição própria na véspera")
    assert _linhas(ws)[j + 1][:7] == ["Coluna", "Banco", "Agência", "Conta", "Descrição",
                                      "Última posição", "Situação"]
    conta = _linhas(ws)[j + 2][:7]
    assert conta == ["03/SEX", "Banco Ilha (995)", "0001", "X-1", '=HYPERLINK("x")', "01/03/2195",
                     "Na soma com o saldo final calculado da véspera (dia não útil)"]
    # o aviso da tela não vai para a planilha
    assert "Aviso só da tela." not in textos


def test_texto_de_cadastro_nunca_vira_formula():
    dados = _dados_realizado_mes()
    dados["dre_data"][0]["children"][0]["name"] = "=1+1"
    ws = _ler(gerar(dados, Cabecalho(("@cabecalho", "-x"), "mes")))
    for linha in ws.iter_rows():
        for c in linha:
            assert c.data_type != "f", (c.coordinate, c.value)
    assert _acha(ws, "@cabecalho")[0].quotePrefix
    assert _acha(ws, "-x")[0].quotePrefix
    assert _acha(ws, "1.1 =1+1")[0].data_type == "s"
    assert not _acha(ws, "1 Receitas")[0].quotePrefix


def _dados_projetado_ano(ao_vivo=False):
    n = 12
    finais = [D(1000 - 200 * i) for i in range(n)]
    return {
        "headers": ["Nome"] + MESES + ["TOTAIS"],
        "dre_data": [_no("1", "Receitas", [D("100.00")] * n + [D("1200.00")],
                         [_no("1.1", "Impostos", [D("100.00")] * n + [D("1200.00")])])],
        "totals": [D("-200.00")] * n + [D("-2400.00")],
        "saldos_banco_anterior": [D("1200.00")] + finais[:-1] + [D("1200.00")],
        "saldos_banco_final": finais + [finais[-1]],
        "saldo_final_bancario": [None] * n + [None],
        "saldo_inicial_tipos": ["PROJETADO_ENCADEADO"] * n + [None],
        "saldo_inicial_referencias": ["2194-12-18"] + [None] * n,
        "saldo_inicial_contas_sem_posicao": [[] for _ in range(n + 1)],
        "projecao_origem": {"nom_cenario": "Cenário Ilha", "nom_versao": "v1", "ao_vivo": ao_vivo},
        "meses_projetados": list(range(1, 13)),
        "projecao_liquidez": {"colunas_abaixo_colchao": [10, 11], "colunas_negativas": [11],
                              "colchao_minimo": D("-50.00"), "colchao_data_referencia": "2194-12-10"},
    }


def test_projetado_anual_totais_em_negrito_e_notas():
    ws = _ler(gerar(_dados_projetado_ano(), Cabecalho(("Período: Anual — 2195",), "ano")))
    assert _linhas(ws)[3][13] == "TOTAIS"
    final = _acha(ws, "Saldo final calculado")
    assert final[13].value == -1200 and final[13].font.bold
    assert _acha(ws, "1 Receitas")[13].font.bold
    filho = _acha(ws, "1.1 Impostos")
    assert filho[13].font.bold and not filho[1].font.bold  # TOTAIS em negrito também no filho
    assert _acha(ws, "Saldo do mês (Receita -Despesa)")[13].value == -2400
    assert _acha(ws, "Saldo final bancário (extrato)")[13].value is None
    textos = [r[0] for r in _linhas(ws)]
    i = textos.index("Notas")
    assert textos[i + 1:i + 7] == [
        "JAN: saldo inicial da posição bancária de 18/12/2194 (não há posição real para o início do período).",
        "Saldo inicial projetado, encadeado do saldo final calculado da coluna anterior: "
        "FEV, MAR, ABR, MAI, JUN, JUL, AGO, SET, OUT, NOV, DEZ.",
        "Meses projetados abaixo do colchão mínimo de liquidez: NOV, DEZ.",
        "Meses com saldo projetado negativo: DEZ.",
        "As colunas de JAN a DEZ trazem a previsão pelo cenário Cenário Ilha.",
        'Células projetadas com a versão publicada "v1" do cenário "Cenário Ilha".',
    ]


def test_previsao_de_um_mes_so_e_ao_vivo():
    dados = _dados_projetado_ano(ao_vivo=True)
    dados["meses_projetados"] = [12]
    ws = _ler(gerar(dados, Cabecalho((), "ano")))
    textos = [r[0] for r in _linhas(ws)]
    assert "A coluna DEZ traz a previsão pelo cenário Cenário Ilha." in textos
    assert 'Projeção calculada ao vivo a partir do cenário "Cenário Ilha" — não oficializada.' in textos


def test_mensal_projetado_nota_da_coluna_totais():
    dados = _dados_realizado_mes()
    dados["projecao_origem"] = {"nom_cenario": "C", "nom_versao": "v2", "ao_vivo": False}
    ws = _ler(gerar(dados, CAB))
    assert "A coluna TOTAIS traz a previsão do mês pelo cenário C." in [r[0] for r in _linhas(ws)]


def test_sem_notas_nao_ha_rodape():
    dados = _dados_realizado_mes()
    dados["saldo_inicial_tipos"] = ["POSICAO_PROPRIA"] * 3
    dados["saldo_inicial_contas_sem_posicao"] = [[], [], []]
    ws = _ler(gerar(dados, CAB))
    assert "Notas" not in [r[0] for r in _linhas(ws)]


def test_posicao_incompleta_com_e_sem_referencia_e_dia_nao_util_sem_referencia():
    dados = _dados_realizado_mes()
    dados["saldo_inicial_tipos"] = ["POSICAO_INCOMPLETA", "POSICAO_INCOMPLETA", "CALCULADO_DIA_NAO_UTIL"]
    dados["saldo_inicial_referencias"] = ["2195-02-27", None, None]
    textos = [r[0] for r in _linhas(_ler(gerar(dados, CAB)))]
    assert ("01/QUA: posição incompleta — há contas sem arquivo do banco fora da soma. "
            "Posição mais antiga usada: 27/02/2195.") in textos
    assert "02/QUI: posição incompleta — há contas sem arquivo do banco fora da soma." in textos
    assert "03/SEX: saldo inicial calculado a partir da última posição (dia não útil)." in textos


def test_nome_do_arquivo():
    assert nome_do_arquivo("mes", 2195, 3) == "dfc-mensal-03-2195.xlsx"
    assert nome_do_arquivo("ano", 2195, None) == "dfc-anual-2195.xlsx"


def test_caractere_ilegal_sai_do_texto_em_vez_de_derrubar():
    dados = _dados_realizado_mes()
    dados["dre_data"][0]["name"] = "Rece\x0bitas"
    ws = _ler(gerar(dados, CAB))
    assert _acha(ws, "1 Receitas")


def test_igual_e_mais_tambem_ganham_prefixo():
    dados = _dados_realizado_mes()
    ws = _ler(gerar(dados, Cabecalho(("=SOMA(A1)", "+55 82"), "mes")))
    assert _acha(ws, "=SOMA(A1)")[0].quotePrefix and _acha(ws, "+55 82")[0].quotePrefix
    descricao = [c for linha in ws.iter_rows() for c in linha if c.value == '=HYPERLINK("x")'][0]
    assert descricao.quotePrefix and descricao.data_type == "s"


def test_agrupamento_limitado_a_sete_niveis():
    no = _no("9", "n9", [D(1), D(1), D(1)])
    for nivel in range(8, 0, -1):
        no = _no(str(nivel), f"n{nivel}", [D(1), D(1), D(1)], [no])
    dados = _dados_realizado_mes()
    dados["dre_data"] = [no]
    ws = _ler(gerar(dados, CAB))
    assert ws.row_dimensions[_acha(ws, "9 n9")[0].row].outline_level == 7
    assert ws.row_dimensions[_acha(ws, "8 n8")[0].row].outline_level == 7
    assert ws.row_dimensions[_acha(ws, "7 n7")[0].row].outline_level == 6


def test_ano_fora_do_horizonte_nao_afirma_previsao():
    dados = _dados_projetado_ano()
    dados["avisos"] = ["O cenário projeta 2025; o DFC consultado é de 2195.", "Outro aviso da tela."]
    textos = [r[0] for r in _linhas(_ler(gerar(dados, Cabecalho((), "ano"))))]
    assert "O cenário projeta 2025; o DFC consultado é de 2195." in textos
    assert not [t for t in textos if t and "trazem a previsão" in t]
    assert "Outro aviso da tela." not in textos


def test_sem_arquivo_e_descricao_ausente_na_tabela_de_contas():
    dados = _dados_realizado_mes()
    dados["saldo_inicial_contas_sem_posicao"][2][0].update({"situacao": "SEM_ARQUIVO", "dsc_conta": None})
    linhas = _linhas(_ler(gerar(dados, CAB)))
    conta = [r for r in linhas if r[0] == "03/SEX" and r[3] == "X-1"][0]
    assert conta[4] is None or conta[4] == ""
    assert conta[6] == "Fora da soma (sem arquivo)"



def test_formato_estilos_e_larguras():
    from fluxocaixa.services.relatorio.dfc_planilha import FORMATO

    ws = _ler(gerar(_dados_realizado_mes(), CAB))
    assert "[Red]" in FORMATO
    assert ws["A1"].font.size == 14 and ws["A1"].font.bold
    cab = _acha(ws, "Qualificador")
    assert cab[1].fill.fgColor.rgb.endswith("D9D9D9") and cab[1].alignment.horizontal == "center"
    assert 20 <= ws.column_dimensions["A"].width <= 70


def test_rodape_so_com_a_tabela_de_contas_ainda_tem_o_titulo_notas():
    dados = _dados_realizado_mes()
    dados["saldo_inicial_tipos"] = ["POSICAO_PROPRIA"] * 3  # nenhuma nota, mas há conta na tabela
    textos = [r[0] for r in _linhas(_ler(gerar(dados, CAB)))]
    assert "Notas" in textos and "Contas sem posição própria na véspera" in textos


def test_notas_levam_os_avisos_da_projecao():
    """previsao R38: a ressalva da versão e as rubricas fora do plano também
    saem na planilha (os valores estão lá; o aviso não pode sumir)."""
    from fluxocaixa.services.relatorio.dfc_planilha import _notas

    ressalva = 'Versão "v1" publicada com ressalva: 1 rubrica(s) com lacuna e 0 com distribuição pendente aceitas (1.1). Justificativa: x'
    fora = "1 rubrica(s) da previsão (R$ 10,00) sem correspondente no plano de 2034: fora do DFC."
    dados = {"projecao_origem": {"nom_cenario": "C", "nom_versao": "v1", "ao_vivo": False,
                                 "avisos": [ressalva, fora]},
             "avisos": [ressalva, fora], "meses_projetados": [1], "projecao_liquidez": None}
    notas = _notas(dados, ["Jan"], "ano")
    assert notas.count(ressalva) == 1 and notas.count(fora) == 1
