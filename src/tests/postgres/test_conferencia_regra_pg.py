"""Conferência da regra em PostgreSQL real (automacao-lancamentos R31).

Change validar-regra-com-previa-completa. Em PostgreSQL um literal que não
converte (`Valor > 'abc'`) só falha ao ler os dados; a regra de OUTRO item
com esse defeito sai da sobreposição e não acusa o item conferido.
"""
from datetime import date
from decimal import Decimal


def test_regra_de_outro_item_que_falha_nos_dados_nao_acusa_o_conferido(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.regra.conferencia import conferir_regra

    from tests.features.conftest_extracao import (
        criar_fonte_fake,
        fonte_por_nome,
        garantir_conector_fake,
    )
    from tests.features.steps.conftest_regra import garantir_termos_padrao, sistema_por_sigla

    definir_usuario_corrente(1)
    garantir_termos_padrao()
    garantir_conector_fake()
    sistema = sistema_por_sigla("PG16")
    fonte = fonte_por_nome("Fonte PG16") or criar_fonte_fake("Fonte PG16", sigla_sistema="PG16")
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(2207, 7, 10),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(2207, 7, 10), dat_janela_fim=date(2207, 7, 10))
    db.session.add(execucao)
    db.session.flush()
    for natureza, ug, valor in (("11120000", "999001", "100.00"), ("11120001", "999002", "200.00")):
        db.session.add(EtlStaging(
            seq_fonte_extracao=fonte.seq_fonte_extracao,
            seq_execucao_extracao=execucao.seq_execucao_extracao,
            num_ano_exercicio=2207, dat_referencia=date(2207, 7, 10),
            val_referencia=Decimal(valor),
            json_atributos={"natureza": natureza, "ug": ug, "valor": valor},
            ind_status_processamento='0'))
    db.session.commit()

    itens = [{"txt_regra": "Natureza começa com '1112'"},
             {"txt_regra": "Valor > 'abc'"},
             {"txt_regra": "Unidade Gestora = '999001'"}]
    resultado = conferir_regra(itens, 0, sistema.seq_sistema_origem, 2207, "2207-07")

    assert resultado["situacao"] == "VALIDA", resultado
    assert (resultado["quantidade"], resultado["valor_total"]) == (2, "300.00")
    assert [(p["linhas"], p["valor"]) for p in resultado["sobreposicoes"]] == [(1, "100.00")]


def test_operadores_novos_em_postgresql(app):
    """Change ampliar-operadores-da-regra: `é nulo` pega chave ausente, JSON null
    e texto vazio; `contém '%'` é literal (LIKE com ESCAPE) no PostgreSQL real."""
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.regra.conferencia import conferir_regra

    from tests.features.conftest_extracao import (
        criar_fonte_fake,
        fonte_por_nome,
        garantir_conector_fake,
    )
    from tests.features.steps.conftest_regra import (
        criar_termo,
        garantir_termos_padrao,
        sistema_por_sigla,
        termo_por_nome,
    )

    definir_usuario_corrente(1)
    garantir_termos_padrao()
    if termo_por_nome("Código da Emenda") is None:
        criar_termo("Código da Emenda", "ATRIBUTO", "emenda", "TEXTO")
    garantir_conector_fake()
    sistema = sistema_por_sigla("PG16C")
    fonte = fonte_por_nome("Fonte PG16C") or criar_fonte_fake("Fonte PG16C", sigla_sistema="PG16C")
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(2213, 7, 10),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(2213, 7, 10), dat_janela_fim=date(2213, 7, 10))
    db.session.add(execucao)
    db.session.flush()
    for atributos in ({"natureza": "11120001", "emenda": "E1"}, {"natureza": "11120100", "emenda": ""},
                      {"natureza": "2222%9", "emenda": None}, {"natureza": "33330001"}):
        db.session.add(EtlStaging(
            seq_fonte_extracao=fonte.seq_fonte_extracao,
            seq_execucao_extracao=execucao.seq_execucao_extracao,
            num_ano_exercicio=2213, dat_referencia=date(2213, 7, 10),
            val_referencia=Decimal("10.00"), json_atributos=atributos,
            ind_status_processamento='0'))
    db.session.commit()

    def quantidade(regra):
        r = conferir_regra([{"txt_regra": regra}], 0, sistema.seq_sistema_origem, 2213, "2213-07")
        assert r["situacao"] == "VALIDA", r
        return r["quantidade"]

    assert quantidade("Código da Emenda é nulo") == 3
    assert quantidade("não Código da Emenda é nulo") == 1
    assert quantidade("Natureza contém '%'") == 1
    assert quantidade("Natureza termina com '01'") == 2
    assert quantidade("Natureza começa com '1112000_'") == 0   # `_` literal
    assert quantidade("Valor é nulo") == 0                       # coluna NUMERO: só IS NULL
    assert quantidade("Data é nulo") == 0                        # coluna DATA: só IS NULL
