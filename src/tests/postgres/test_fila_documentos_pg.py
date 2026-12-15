"""Fila de documentos a pagar em PostgreSQL real (desembolso R32–R36, CH-44c).

A consulta escolhe os documentos por (órgão, documento) com `IN` de tupla e
agrega os itens; o filtro de documento usa LIKE com ESCAPE. Ano 2208, órgão
974471 — dados fictícios.
"""
from datetime import date, datetime, timezone
from decimal import Decimal


def test_fila_agrega_documento_inteiro_e_filtra_literal(app, monkeypatch, relogio_fixo):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao
    from fluxocaixa.models.base import db
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service
    from fluxocaixa.services import fila_documentos_service as fila
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, _norm_conta, importar_posicao

    definir_usuario_corrente(1)
    relogio_fixo(datetime(2208, 3, 20, 12, tzinfo=timezone.utc))
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: (_norm_conta('1'), _norm_conta('2')))
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    if db.session.get(Orgao, 974471) is None:
        db.session.add(Orgao(cod_orgao=974471, nom_orgao="Órgão PG fila", ind_status='A'))
        db.session.commit()
    dia = date(2208, 3, 10)

    def item(doc, fonte, valor, conta="2", **kw):
        return LinhaDocumento(cod_orgao="974471", cod_documento=doc, cod_fonte=fonte, cod_natureza="339039",
                              dat_emissao="2208-03-01", dat_programacao="2208-03-12", val_documento=valor,
                              val_retencao="1", num_agencia="1", num_conta=conta, **kw)

    importar_posicao(dia, [item("NE_1", "500", "10"), item("NE_1", "501", "2.5"), item("NEX1", "501", "4"),
                           item("NE9", "500", "3", conta="77")])
    pagina = fila.consultar(fila.Filtro(fontes=["500"]), dia)
    assert [(d.cod_documento, d.valor, d.retencao, d.itens) for d in pagina.documentos] == [
        ("NE_1", Decimal("12.50"), Decimal("1.00"), 2)]
    assert [d.cod_documento for d in fila.consultar(fila.Filtro(documento="e_"), dia).documentos] == ["NE_1"]
    assert fila.consultar(fila.Filtro(), dia).total == Decimal("16.50")
    assert [(o, n, q, v) for o, _b, _a, n, q, v in fila.outra_conta(dia)[1]] == [(974471, "77", 1, Decimal("3.00"))]
    assert fila.opcoes(dia)['orgaos'] == [(974471, "974471 - Órgão PG fila")]
