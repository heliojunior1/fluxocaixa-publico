"""Os tipos de execução cabem na coluna (o SQLite não confere VARCHAR; o
PostgreSQL recusa — foi assim que 'PROCESSAMENTO' (13) em VARCHAR(12) passou)."""


def test_tipos_de_execucao_cabem_na_coluna(app):
    from fluxocaixa.models.execucao_mapeamento import (
        TIPO_LIMPEZA,
        TIPO_CONFERENCIA,
        TIPO_INCREMENTAL,
        TIPO_RECONSTRUCAO,
        TIPO_RECUPERACAO,
        ClassificacaoRodada,
    )

    tamanho = ClassificacaoRodada.__table__.c.cod_tipo_execucao.type.length
    assert all(len(t) <= tamanho for t in (TIPO_INCREMENTAL, TIPO_LIMPEZA, TIPO_RECONSTRUCAO,
                                           TIPO_RECUPERACAO, TIPO_CONFERENCIA))
