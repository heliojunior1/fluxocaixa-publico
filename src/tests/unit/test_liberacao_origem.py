"""Unitários — confirmação e expiração da remessa pelas liberações da origem
(extracao R44, desembolso R74–R77; CH-47c).

Ilha: ano 2109 (relógio em 20/03/2109; plano próprio por monkeypatch),
órgãos 975401/975402, rubricas "AL47C …" (2.952.x), fontes "LO-…". Trava
pelo caixa desligada. Dados fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
DIA = date(2109, 3, 10)
ORGAO = 975401
ORGAO2 = 975402
COLUNAS = [{'titulo': 'Doc', 'tipo': 'T', 'conteudo': '{documento}', 'conteudo_agrupado': '{documentos}'},
           {'titulo': 'Valor', 'tipo': 'N', 'conteudo': '{valor}'}]


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, FonteExtracao, FonteRecurso, LayoutRemessa, AutorizacaoDesembolso,
                                   LiberacaoEvento, LiberacaoOrigem, LoteDocumento, LoteDocumentoItem,
                                   NaturezaRubrica, Orgao, ParametroDesembolso, PosicaoDocumento, Qualificador,
                                   RemessaLote, RemessaLoteLinha, RemessaLoteLinhaItem)
    from fluxocaixa.models.extracao import ExecucaoExtracao

    sessao = _db().session
    sessao.rollback()
    orgaos = (ORGAO, ORGAO2)
    LiberacaoOrigem.query.filter(LiberacaoOrigem.cod_orgao.in_(orgaos)).delete(synchronize_session=False)
    libs = [l for (l,) in sessao.query(AutorizacaoDesembolso.seq_liberacao).filter(AutorizacaoDesembolso.cod_orgao.in_(orgaos))]
    if libs:
        LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(libs)).delete(synchronize_session=False)
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(LoteDocumento.num_ano_exercicio == ANO)]
    if lotes:
        linhas = [l for (l,) in sessao.query(RemessaLoteLinha.seq_remessa_lote_linha)
                  .filter(RemessaLoteLinha.seq_lote_documento.in_(lotes))]
        if linhas:
            RemessaLoteLinhaItem.query.filter(RemessaLoteLinhaItem.seq_remessa_lote_linha.in_(linhas)).delete(
                synchronize_session=False)
            RemessaLoteLinha.query.filter(RemessaLoteLinha.seq_remessa_lote_linha.in_(linhas)).delete(
                synchronize_session=False)
        RemessaLote.query.filter(RemessaLote.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    LayoutRemessa.query.filter(LayoutRemessa.nom_layout.like("AL47C%")).delete(synchronize_session=False)
    ParametroDesembolso.query.filter_by(cod_parametro='PRAZO_REMESSA_DIAS').delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.num_exercicio_vigencia == ANO).delete(synchronize_session=False)
    for f in FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("LO-%")):
        ExecucaoExtracao.query.filter_by(seq_fonte_extracao=f.seq_fonte_extracao).delete()
        f.ind_status = "I"
        f.nom_fonte = f"{f.nom_fonte}#{f.seq_fonte_extracao}"
    Orgao.query.filter(Orgao.cod_orgao.in_(orgaos)).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    raizes = {q.cod_rubrica_raiz or q.seq_qualificador for q in quals}
    if raizes:
        NaturezaRubrica.query.filter(NaturezaRubrica.cod_rubrica_raiz.in_(raizes)).delete(synchronize_session=False)
    for q in quals:
        q.cod_qualificador_pai = None
    sessao.flush()
    for q in quals:
        sessao.delete(q)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch, tmp_path):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import LayoutRemessa, Orgao, Qualificador
    from fluxocaixa.services import (classificacao_obrigacao_service, documento_pagar_service, qualificador_service,
                                     trava_lote_service)
    from fluxocaixa.services import natureza_rubrica_service as n

    definir_usuario_corrente(1)
    _limpar()
    outros = [l.seq_layout_remessa for l in LayoutRemessa.query.filter_by(ind_status='A')]
    LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'I'})
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    monkeypatch.setattr(trava_lote_service, 'trava_ligada', lambda: False)
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.952", dsc_qualificador="AL47C despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador="2.952.1", dsc_qualificador="AL47C folha", num_ano_exercicio=ANO,
                                 ind_status='A', cod_qualificador_pai=desp.seq_qualificador),
                    Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Confirmação", ind_status='A'),
                    Orgao(cod_orgao=ORGAO2, nom_orgao="Órgão Confirmação Dois", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.952.1', 'num_ordem_avaliacao': '10'})
    yield {'tmp': tmp_path, 'relogio': relogio_fixo}
    _limpar()
    LayoutRemessa.query.filter(LayoutRemessa.ind_status == 'A').update({'ind_status': 'I'})
    LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'A'})
    _db().session.commit()


def _layout(agrupamento="orgao, fonte"):
    from fluxocaixa.services import remessa_service

    remessa_service.gravar_layout({'nom_layout': "AL47C layout", 'nom_aba': "Remessa", 'agrupamento': agrupamento,
                                   'colunas': json.dumps(COLUNAS)})


def _linha(orgao=ORGAO, documento="NE1", valor="100", fonte="500", natureza="33903900", **extra):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    return LinhaDocumento(cod_orgao=str(orgao), cod_documento=documento, cod_fonte=fonte, cod_natureza=natureza,
                          dat_emissao="2109-03-01", dat_programacao="2109-03-25", val_documento=valor, **extra)


def _posicao(*linhas, dia=DIA):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(dia, list(linhas))


def _lote(*chaves, aprovar=True):
    from fluxocaixa.services import lote_documento_service as s

    lote = s.registrar(json.dumps([{'orgao': o, 'documento': d} for o, d in chaves]), "Confirmação de teste")
    if aprovar:
        s.aprovar(lote.seq_lote_documento)
    return lote.seq_lote_documento


def _origem(registro="R1", documento="NE1", valor="100", orgao=ORGAO, data="2109-03-19", fonte=None, classe=None):
    from fluxocaixa.extracao.conector import LinhaExtraida

    return LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=Decimal(0),
                         cod_documento=documento, documento={'cod_orgao': str(orgao), 'num_registro_liberacao': registro,
                                                             'dat_registro_liberacao': data, 'val_registro_liberacao': valor,
                                                             'cod_fonte_liberacao': fonte,
                                                             'cod_classe_prioridade': classe})


def _carregar(*linhas):
    from types import SimpleNamespace

    from fluxocaixa.services.liberacao_origem_service import importar_liberacoes_origem

    resultado = importar_liberacoes_origem(SimpleNamespace(seq_fonte_extracao=None), list(linhas))
    _db().session.commit()
    return resultado


def _linhas(seq):
    from fluxocaixa.models import RemessaLote

    _db().session.expire_all()
    ativa = RemessaLote.query.filter_by(seq_lote_documento=seq, ind_status='A').one()
    return ativa.linhas


def _situacoes(seq):
    return [(json.loads(l.json_campos)['documentos'], l.cod_situacao, l.cod_registro_origem) for l in _linhas(seq)]


# ------------------------------------------------------------------ carga (R44)


@pytest.mark.parametrize("mudanca, trecho", [
    ({'orgao': "x"}, "órgão inválido: x"),
    ({'orgao': ""}, "órgão inválido: vazio"),
    ({'documento': ""}, "informe o documento"),
    ({'documento': "D" * 61}, "documento com mais de 60 caracteres"),
    ({'registro': ""}, "informe o número do registro"),
    ({'registro': "R" * 61}, "número do registro com mais de 60 caracteres"),
    ({'data': ""}, "informe a data do registro"),
    ({'data': "31/02/2109"}, "data inválida: 31/02/2109"),
    ({'valor': "abc"}, "valor inválido: abc"),
    ({'fonte': "F" * 21}, "fonte ou classe de prioridade com mais de 20 caracteres"),
    ({'classe': "C" * 21}, "fonte ou classe de prioridade com mais de 20 caracteres"),
])
def test_linha_invalida(ilha, mudanca, trecho):
    gravadas, erros, _avisos = _carregar(_origem(**mudanca))
    assert gravadas == 0 and len(erros) == 1 and trecho in erros[0].mensagem


def test_erro_previo_orgao_inexistente_e_repetida(ilha):
    from fluxocaixa.extracao.conector import LinhaExtraida

    previa = LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="",
                           val_saldo=Decimal(0), cod_documento="X", documento={}, erro_previo="campo quebrado")
    gravadas, erros, avisos = _carregar(_origem(), _origem(), _origem(orgao=999999), previa)
    assert gravadas == 1
    assert sorted(e.mensagem for e in erros) == sorted([
        f"registro R1 do documento {ORGAO}/NE1 repetido na carga", "órgão 999999 não cadastrado", "campo quebrado"])
    assert [a.mensagem for a in avisos] == [
        f"registro R1 do documento {ORGAO}/NE1 sem remessa correspondente (valor, fonte ou classe diferentes, ou "
        "liberação feita por fora)"]


def test_recarga_regrava_pela_chave(ilha):
    from fluxocaixa.models import LiberacaoOrigem

    _carregar(_origem(valor="10", fonte="500"))
    _carregar(_origem(valor="12.5", classe="P1"))
    o = LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO).one()
    assert (o.num_ano_exercicio, o.val_registro, o.cod_fonte, o.cod_classe_prioridade) == (2109, Decimal("12.50"),
                                                                                            None, "P1")
    assert o.dat_alteracao is not None and o.seq_remessa_lote_linha is None


# ------------------------------------------------------------------ confirmação (R74)


def test_confirma_linha_individual_por_valor_fonte_e_classe(ilha):
    _layout()
    _posicao(_linha(valor="60", fonte="500", cod_classe_prioridade="P1"), _linha(valor="40", fonte="501",
                                                                                 natureza="33903000"))
    seq = _lote((ORGAO, "NE1"))
    _, _erros, avisos = _carregar(_origem("R1", valor="60", fonte="501"), _origem("R2", valor="40", fonte="501"),
                                  _origem("R3", valor="60", fonte="500", classe="P2"))
    assert _situacoes(seq) == [("NE1", 'G', None), ("NE1", 'C', "R2")]
    assert len(avisos) == 2
    _carregar(_origem("R4", valor="60", fonte="500", classe="P1"))
    linha = _linhas(seq)[0]
    assert (linha.cod_situacao, linha.cod_registro_origem, linha.dat_registro_origem) == ('C', "R4", date(2109, 3, 19))
    assert linha.dat_confirmacao is not None


def test_valor_diferente_nao_fecha(ilha):
    _layout()
    _posicao(_linha(valor="100"))
    seq = _lote((ORGAO, "NE1"))
    _carregar(_origem(valor="99.99"))
    assert _situacoes(seq) == [("NE1", 'G', None)]


def test_agrupado_confirmado_liga_as_duas_linhas_da_origem(ilha):
    from fluxocaixa.models import LiberacaoOrigem
    from fluxocaixa.services import remessa_service

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    remessa_service.baixar(seq, 'A')
    _, _erros, avisos = _carregar(_origem("R5", "NE2", "30"), _origem("R5", "NE1", "30"))
    assert avisos == [] and _situacoes(seq) == [("NE1, NE2", 'C', "R5")]
    linha = _linhas(seq)[0]
    assert {o.seq_remessa_lote_linha for o in LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO)} == {
        linha.seq_remessa_lote_linha}
    # recarga não muda nada
    _, _erros, avisos = _carregar(_origem("R5", "NE2", "30"), _origem("R5", "NE1", "30"))
    assert avisos == [] and _situacoes(seq) == [("NE1, NE2", 'C', "R5")]


def test_registro_nao_fecha_duas_linhas(ilha):
    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="10"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    _, _erros, avisos = _carregar(_origem("R7", "NE1", "10"), _origem("R7", "NE2", "10"))
    assert _situacoes(seq) == [("NE1", 'C', "R7"), ("NE2", 'G', None)] and len(avisos) == 1
    # o mesmo número em outro órgão é outro registro
    _posicao(_linha(orgao=ORGAO2, documento="NE3", valor="10"))
    outro = _lote((ORGAO2, "NE3"))
    _carregar(_origem("R7", "NE3", "10", orgao=ORGAO2))
    assert _situacoes(outro) == [("NE3", 'C', "R7")]


def test_registro_usado_em_carga_anterior_nao_fecha_outra_linha(ilha):
    """R74: o registro que fechou linha numa carga não fecha outra na seguinte."""
    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="10"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    _carregar(_origem("R7", "NE1", "10"))
    _, _erros, avisos = _carregar(_origem("R7", "NE2", "10"))
    assert _situacoes(seq) == [("NE1", 'C', "R7"), ("NE2", 'G', None)] and len(avisos) == 1


def test_documento_anulado_nao_confirma(ilha):
    from fluxocaixa.services import lote_documento_service as s

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    s.anular_documento(seq, ORGAO, "NE2", "Anulação de teste da confirmação")
    _, _erros, avisos = _carregar(_origem("R8", "NE2", "20"))
    assert len(avisos) == 1 and _situacoes(seq)[1] == ("NE2", 'A', None)


# ------------------------------------------------------------------ prazo e expiração (R75)


def test_prazo_padrao_definir_e_recusas(ilha):
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.services import liberacao_origem_service as lo
    from fluxocaixa.services.validacao import RegraNegocioError

    assert lo.prazo_dias() == 3
    assert lo.definir_prazo(" 5 ") == 5 and lo.prazo_dias() == 5
    assert lo.definir_prazo("0") == 0 and lo.prazo_dias() == 0
    assert lo.definir_prazo("60") == 60
    linhas = ParametroDesembolso.query.filter_by(cod_parametro='PRAZO_REMESSA_DIAS').all()
    assert sorted(l.ind_status for l in linhas) == ['A', 'I', 'I']
    for invalido in ("61", "-1", "1.5", "", None, "abc", "1000"):
        with pytest.raises(RegraNegocioError) as exc:
            lo.ler_prazo(invalido)
        assert exc.value.mensagem == "O prazo da remessa deve ser um número inteiro de dias, de 0 a 60 (0 = não expira)."


def test_expira_depois_do_prazo_e_confirmacao_tardia_fecha(ilha):
    """R75: aprovado em 20/03, prazo 3 → expira na carga de 24/03, não na de 23/03."""
    from fluxocaixa.services import remessa_service

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    remessa_service.baixar(seq, 'I')
    _carregar(_origem("R1", "NE1", "10"))
    ilha['relogio'](datetime(2109, 3, 23, 12, tzinfo=timezone.utc))
    _carregar()
    assert [s for _d, s, _r in _situacoes(seq)] == ['C', 'X']
    ilha['relogio'](datetime(2109, 3, 24, 12, tzinfo=timezone.utc))
    _carregar()
    assert [s for _d, s, _r in _situacoes(seq)] == ['C', 'E']
    assert _linhas(seq)[1].dat_expiracao == date(2109, 3, 24)
    _carregar(_origem("R2", "NE2", "20", data="2109-03-24"))
    linha = _linhas(seq)[1]
    assert (linha.cod_situacao, linha.cod_registro_origem, linha.dat_expiracao) == ('C', "R2", date(2109, 3, 24))


def test_prazo_zero_nao_expira_e_lote_anulado_nao_expira(ilha):
    from fluxocaixa.services import liberacao_origem_service as lo
    from fluxocaixa.services import lote_documento_service as s

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20"))
    seq = _lote((ORGAO, "NE1"))
    anulado = _lote((ORGAO, "NE2"))
    s.anular(anulado, "Anulação de teste da expiração")
    lo.definir_prazo("0")
    ilha['relogio'](datetime(2109, 4, 30, 12, tzinfo=timezone.utc))
    _carregar()
    assert _situacoes(seq) == [("NE1", 'G', None)]
    lo.definir_prazo("3")
    _carregar()
    assert _situacoes(seq) == [("NE1", 'E', None)] and _situacoes(anulado) == [("NE2", 'A', None)]


def test_expiracao_so_marca(ilha):
    from fluxocaixa.models import AutorizacaoDesembolso, LoteDocumento, LoteDocumentoItem

    _layout()
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    ilha['relogio'](datetime(2109, 3, 30, 12, tzinfo=timezone.utc))
    _carregar()
    assert _situacoes(seq) == [("NE1", 'E', None)]
    assert _db().session.get(LoteDocumento, seq).cod_situacao == 'L'
    assert LoteDocumentoItem.query.filter_by(seq_lote_documento=seq).one().ind_vivo == 'S'
    assert {l.cod_situacao for l in AutorizacaoDesembolso.query.filter_by(cod_orgao=ORGAO)} == {'C'}


# ------------------------------------------------------------------ aprovação e avisos (R76, R77)


def test_documento_liberado_por_fora_e_recusado_na_aprovacao(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import ConflitoError

    _posicao(_linha(), _linha(documento="NE2"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"), aprovar=False)
    _carregar(_origem("R9", "NE2", "1"), _origem("R8", "NE2", "1", data="2108-12-30"))
    with pytest.raises(ConflitoError) as exc:
        s.aprovar(seq)
    assert exc.value.mensagem == (f"O documento {ORGAO}/NE2 já tem liberação registrada no sistema contábil "
                                  "(registro R9). Retire-o do lote antes de aprovar.")


def test_registro_de_outro_exercicio_nao_recusa(ilha):
    _posicao(_linha())
    _carregar(_origem("R8", "NE1", "1", data="2108-12-30"))
    seq = _lote((ORGAO, "NE1"))
    from fluxocaixa.models import LoteDocumento

    assert _db().session.get(LoteDocumento, seq).cod_situacao == 'L'


def test_avisos_na_fila_e_no_detalhe(ilha, client):
    from fluxocaixa.services.liberacao_origem_service import expirados

    _layout()
    _posicao(_linha(documento="NE1"), _linha(documento="NE2"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    _carregar(_origem("R1", "NE2", "100"))
    ilha['relogio'](datetime(2109, 3, 30, 12, tzinfo=timezone.utc))
    _carregar()
    assert expirados([(ORGAO, "NE1"), (ORGAO, "NE2")]) == {(ORGAO, "NE1"): seq}
    assert expirados([]) == {}
    fila = client.get('/programacao-financeira/fila', params={'posicao': DIA.isoformat()}).text
    assert f"Remessa expirada · lote {seq}" in fila and fila.count('data-testid="remessa-expirada"') == 1
    detalhe = client.get(f'/programacao-financeira/lotes/{seq}').text
    assert 'data-testid="aviso-remessa-expirada"' in detalhe and "Remessa expirada: NE1." in detalhe
    assert "anule o documento no lote para devolvê-lo à fila" in detalhe


def test_prazo_pela_tela(ilha, client):
    tela = client.get('/programacao-financeira/lotes').text
    assert 'data-testid="prazo-remessa-valor">3 dia(s)' in tela
    r = client.post('/programacao-financeira/lotes/prazo-remessa', data={'dias': '0'}, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/lotes')
    assert 'data-testid="prazo-remessa-valor">não expira' in client.get('/programacao-financeira/lotes').text
    r = client.post('/programacao-financeira/lotes/prazo-remessa', data={'dias': '99'},
                    headers={'accept': 'text/html'}, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/lotes')
    assert "O prazo da remessa deve ser um número inteiro de dias" in client.get('/programacao-financeira/lotes').text


# ------------------------------------------------------------------ extração e saúde (R44)


def test_fonte_de_liberacoes_da_origem_pela_extracao(ilha):
    import sqlalchemy as sa

    from fluxocaixa.models import FonteExtracao
    from fluxocaixa.services import saude_cargas_service
    from fluxocaixa.services.extracao_service import criar_fonte, executar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError
    from tests.features.conftest_extracao import garantir_sistema_origem

    _layout()
    _posicao(_linha(valor="100", fonte="500"))
    seq = _lote((ORGAO, "NE1"))
    url = f"sqlite:///{ilha['tmp'] / 'liberacoes_ext.db'}"
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE lib_ext (orgao TEXT, doc TEXT, reg TEXT, data TEXT, valor TEXT, f TEXT)"))
        conn.execute(sa.text(f"INSERT INTO lib_ext VALUES ('{ORGAO}', 'NE1', 'R1', '2109-03-19', '100', '500')"))
    eng.dispose()
    garantir_sistema_origem("SIS_LOX")
    campos = [{"caminho": "orgao", "destino": "cod_orgao"}, {"caminho": "doc", "destino": "cod_documento"},
              {"caminho": "reg", "destino": "num_registro_liberacao"},
              {"caminho": "data", "destino": "dat_registro_liberacao"},
              {"caminho": "valor", "destino": "val_registro_liberacao"}, {"caminho": "f", "destino": "cod_fonte_liberacao"}]
    config = {"url_conexao": url, "query": "SELECT orgao, doc, reg, data, valor, f FROM lib_ext", "cod_banco": "001"}
    with pytest.raises(RegraNegocioError,
                       match="Fonte de liberações da origem exige o layout mapeando número do registro, valor."):
        criar_fonte(nom_fonte="LO-Falta", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_LOX", json_config=config,
                    json_layout={"campos": campos[:2] + campos[3:4]}, cod_destino="LIBERACAO_ORIGEM")
    _db().session.rollback()
    fonte = criar_fonte(nom_fonte="LO-Liberacoes", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_LOX",
                        json_config=config, json_layout={"campos": campos}, cod_destino="LIBERACAO_ORIGEM")
    execucao = executar_fonte(fonte.seq_fonte_extracao, disparo="MANUAL")
    assert execucao.cod_status == 'SUCESSO', execucao.txt_detalhe_erros
    assert _situacoes(seq) == [("NE1", 'C', "R1")]
    assert saude_cargas_service.ultima_data(_db().session.get(FonteExtracao, fonte.seq_fonte_extracao),
                                            date(2109, 3, 20)) == date(2109, 3, 19)


def test_campos_do_destino_no_editor():
    from fluxocaixa.extracao.mapeamento_json import CAMPOS_POR_DESTINO

    assert CAMPOS_POR_DESTINO["LIBERACAO_ORIGEM"] == sorted(
        {"cod_orgao", "cod_documento", "num_registro_liberacao", "dat_registro_liberacao", "val_registro_liberacao",
         "cod_fonte_liberacao", "cod_classe_prioridade"})


def test_dat_registro_dos_lancamentos_continua_simples():
    """Revisão A1: o destino `dat_registro` dos lançamentos não vira cru."""
    from fluxocaixa.extracao.mapeamento_json import mapear_item

    linha = mapear_item({'d': '2026-01-05', 'v': '10', 's': '2026-01-05'},
                        {"campos": [{"caminho": "d", "destino": "dat_registro"},
                                    {"caminho": "v", "destino": "val_saldo"},
                                    {"caminho": "s", "destino": "dat_saldo"}]},
                        cod_banco="001", agencia="1", conta="2")
    assert linha.dat_registro is not None and not linha.documento


def test_campos_opcionais_ausentes_na_resposta_da_api():
    """R44: fonte e classe ausentes na resposta = não informadas."""
    from fluxocaixa.extracao.mapeamento_json import mapear_item

    campos = [{"caminho": "o", "destino": "cod_orgao"}, {"caminho": "d", "destino": "cod_documento"},
              {"caminho": "r", "destino": "num_registro_liberacao"}, {"caminho": "t", "destino": "dat_registro_liberacao"},
              {"caminho": "v", "destino": "val_registro_liberacao"}, {"caminho": "f", "destino": "cod_fonte_liberacao"},
              {"caminho": "c", "destino": "cod_classe_prioridade"}]
    linha = mapear_item({'o': '1', 'd': 'NE1', 'r': 'R1', 't': '2109-03-19', 'v': '10'}, {"campos": campos},
                        cod_banco="001", agencia="1", conta="2")
    assert linha.documento['num_registro_liberacao'] == 'R1'
    assert 'cod_fonte_liberacao' not in linha.documento and 'cod_classe_prioridade' not in linha.documento


def test_falha_do_conector_nao_expira(ilha):
    """Revisão M1: a carga sem expirar deixa a linha baixada."""
    from types import SimpleNamespace

    from fluxocaixa.services.liberacao_origem_service import importar_liberacoes_origem

    _layout()
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    ilha['relogio'](datetime(2109, 3, 30, 12, tzinfo=timezone.utc))
    importar_liberacoes_origem(SimpleNamespace(seq_fonte_extracao=None), [], expirar_vencidas=False)
    _db().session.commit()
    assert _situacoes(seq) == [("NE1", 'G', None)]


def test_registro_alterado_depois_da_confirmacao_avisa(ilha):
    """Revisão M4: a linha confirmada fica; o aviso pede conferência. B3: o
    registro por fora não é reavisado se não mudou."""
    _layout()
    _posicao(_linha(valor="10"))
    seq = _lote((ORGAO, "NE1"))
    _carregar(_origem("R1", valor="10"))
    _, _erros, avisos = _carregar(_origem("R1", valor="7"))
    assert [a.mensagem for a in avisos] == [
        f"registro R1 do documento {ORGAO}/NE1 mudou depois da confirmação da remessa: confira no sistema contábil"]
    assert _situacoes(seq) == [("NE1", 'C', "R1")]
    _, _erros, avisos = _carregar(_origem("R9", "NE9", "1"))
    assert len(avisos) == 1
    _, _erros, avisos = _carregar(_origem("R9", "NE9", "1"))
    assert avisos == []


def test_confirmacao_tardia_no_agrupado(ilha):
    from fluxocaixa.services import remessa_service

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    remessa_service.baixar(seq, 'A')
    ilha['relogio'](datetime(2109, 3, 30, 12, tzinfo=timezone.utc))
    _carregar()
    assert _situacoes(seq) == [("NE1, NE2", 'E', None)]
    _carregar(_origem("R5", "NE1", "30", data="2109-03-29"), _origem("R5", "NE2", "30", data="2109-03-29"))
    assert _situacoes(seq) == [("NE1, NE2", 'C', "R5")]


def test_confirmado_anulado_e_reloteado_pode_ser_aprovado(ilha):
    """Design: o registro fica ligado à linha antiga; a R76 olha só o sem ligação."""
    from fluxocaixa.models import LoteDocumento
    from fluxocaixa.services import lote_documento_service as s

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    _carregar(_origem("R1", "NE2", "20"))
    s.anular_documento(seq, ORGAO, "NE2", "Anulação de teste do reloteamento")
    novo = _lote((ORGAO, "NE2"))
    assert _db().session.get(LoteDocumento, novo).cod_situacao == 'L'


def test_prazo_exige_permissao(ilha, app):
    """R75: 403 sem param_desembolso.manter."""
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL47C_SEM"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL47C", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        p = Permissao.query.filter_by(cod_permissao="lote_documento.consultar").one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        assert tc.post('/programacao-financeira/lotes/prazo-remessa', data={'dias': '1'}).status_code == 403
        assert 'data-testid="definir-prazo-remessa"' not in tc.get('/programacao-financeira/lotes').text
    finally:
        sessao = _db().session
        sessao.rollback()
        perfil = Perfil.query.filter_by(cod_perfil=cod).first()
        if perfil is not None:
            UsuarioPerfil.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
            PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
            sessao.delete(perfil)
        usuario = Usuario.query.filter_by(nom_usuario=f"teste_{cod.lower()}").first()
        if usuario is not None:
            UsuarioPerfil.query.filter_by(seq_usuario=usuario.seq_usuario).delete()
            sessao.delete(usuario)
        sessao.commit()


# ------------------------------------------------------------------ CH-48d: duplicidades e desconsiderar


def test_candidatos_duplicidade_puro():
    """R89: números diferentes, fonte e classe compatíveis (nulo casa com qualquer)."""
    from types import SimpleNamespace as N

    from fluxocaixa.services.liberacao_origem_service import candidatos_duplicidade

    def r(doc, reg, fonte=None, classe=None, orgao=1):
        return N(cod_orgao=orgao, cod_documento=doc, cod_registro=reg, cod_fonte=fonte, cod_classe_prioridade=classe)

    regs = [r("A", "R1", "500"), r("A", "R2", "500"), r("A", "R3", "501"),
            r("B", "R1", "500"), r("B", "R2", "501"),
            r("C", "R1", "500", "P1"), r("C", "R2", None, "P2"),
            r("D", "R1", None), r("D", "R2", "777"),
            r("E", "R1", "500"), r("E", "R1", "500", orgao=2),
            r("F", "R1"), r("F", "R1")]
    saida = {(o, d): [x.cod_registro for x in lista] for o, d, lista in candidatos_duplicidade(regs)}
    assert saida == {(1, "A"): ["R1", "R2"], (1, "D"): ["R1", "R2"]}


def test_lista_de_registros_e_desconsiderar(ilha):
    """R89–R91: duplicidade, sem remessa, desconsiderar destrava a aprovação."""
    from fluxocaixa.models import LoteDocumento
    from fluxocaixa.services import liberacao_origem_service as lo
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import ConflitoError, RegraNegocioError

    _posicao(_linha(), _linha(documento="NE2"))
    _carregar(_origem("R1", "NE2", "1", fonte="500"), _origem("R2", "NE2", "2", fonte="500"))
    r = lo.registros(ANO)
    assert [(d.cod_documento, d.quantidade, d.total, d.mesmo_valor, d.pelo_modulo) for d in r.duplicidades
            if d.cod_orgao == ORGAO] == [("NE2", 2, Decimal("3.00"), False, False)]
    assert lo.contar_duplicidades(ANO) >= 1
    sem = [x for x in r.sem_remessa if x.cod_orgao == ORGAO]
    assert [x.cod_registro for x in sem] == ["R1", "R2"]
    seq = _lote((ORGAO, "NE2"), aprovar=False)
    with pytest.raises(ConflitoError):
        s.aprovar(seq)
    for registro in sem:
        with pytest.raises(RegraNegocioError) as exc:
            lo.desconsiderar(registro.seq_liberacao_origem, "  ")
        assert exc.value.mensagem == "A justificativa é obrigatória."
        with pytest.raises(RegraNegocioError) as exc:
            lo.desconsiderar(registro.seq_liberacao_origem, "x" * 501)
        assert exc.value.mensagem == "A justificativa tem no máximo 500 caracteres."
        feito = lo.desconsiderar(registro.seq_liberacao_origem, "Estornado na origem")
        assert (feito.ind_desconsiderado, feito.dsc_justificativa_desconsiderado, feito.cod_pessoa_desconsiderado) == (
            'S', "Estornado na origem", 1)
    with pytest.raises(RegraNegocioError) as exc:
        lo.desconsiderar(sem[0].seq_liberacao_origem, "de novo")
    assert exc.value.mensagem == "O registro R1 já está desconsiderado."
    r = lo.registros(ANO)
    assert not [d for d in r.duplicidades if d.cod_orgao == ORGAO]
    assert [x.cod_registro for x in r.desconsiderados if x.cod_orgao == ORGAO] == ["R1", "R2"]
    s.aprovar(seq)
    assert _db().session.get(LoteDocumento, seq).cod_situacao == 'L'
    assert lo.msg_desconsiderado("R1", ORGAO, "NE2") == (
        f"Registro R1 desconsiderado: o documento {ORGAO}/NE2 pode voltar a ser aprovado.")
    lo.considerar(sem[0].seq_liberacao_origem)
    with pytest.raises(RegraNegocioError) as exc:
        lo.considerar(sem[0].seq_liberacao_origem)
    assert exc.value.mensagem == "O registro R1 não está desconsiderado."
    for invalido in (0, -1, 999999999, "1", 2 ** 31):
        with pytest.raises(RegraNegocioError) as exc:
            lo.desconsiderar(invalido, "x")
        assert exc.value.mensagem == "Registro não encontrado."


def test_registro_ligado_nao_pode_ser_desconsiderado(ilha):
    from fluxocaixa.models import LiberacaoOrigem
    from fluxocaixa.services import liberacao_origem_service as lo
    from fluxocaixa.services.validacao import RegraNegocioError

    _layout()
    _posicao(_linha(valor="10"))
    seq = _lote((ORGAO, "NE1"))
    _carregar(_origem("R1", "NE1", "10"))
    o = LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO, cod_registro="R1").one()
    with pytest.raises(RegraNegocioError) as exc:
        lo.desconsiderar(o.seq_liberacao_origem, "x")
    assert exc.value.mensagem == f"O registro R1 está ligado à remessa do lote {seq}: para desfazer, anule o documento no lote."
    r = lo.registros(ANO)
    assert all(x.cod_registro != "R1" or x.cod_orgao != ORGAO for x in r.sem_remessa)


def test_carga_mantem_a_marca_avisa_e_nao_confirma(ilha):
    """R91 e extracao R45."""
    from fluxocaixa.models import LiberacaoOrigem
    from fluxocaixa.services import liberacao_origem_service as lo

    _layout()
    _posicao(_linha(valor="10"))
    _carregar(_origem("R1", "NE1", "10"))
    o = LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO, cod_registro="R1").one()
    lo.desconsiderar(o.seq_liberacao_origem, "Estornado")
    seq = _lote((ORGAO, "NE1"))
    _, _erros, avisos = _carregar(_origem("R1", "NE1", "10"))
    assert avisos == [] and _situacoes(seq) == [("NE1", 'G', None)]
    _, _erros, avisos = _carregar(_origem("R1", "NE1", "11"))
    assert [(a.numero, a.mensagem) for a in avisos] == [
        (1, f"registro R1 do documento {ORGAO}/NE1 mudou depois de desconsiderado: confira no sistema contábil")]
    _db().session.expire_all()
    o = LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO, cod_registro="R1").one()
    assert (o.ind_desconsiderado, o.val_registro) == ('S', Decimal("11.00"))
    assert _situacoes(seq) == [("NE1", 'G', None)]


def test_pagina_de_registros_e_rotas(ilha, client):
    from fluxocaixa.models import LiberacaoOrigem

    _posicao(_linha())
    _carregar(_origem("R1", "NE1", "1", fonte="500"), _origem("R2", "NE1", "2", fonte="500"))
    pagina = client.get('/programacao-financeira/analise/registros', params={'ano': str(ANO)}).text
    assert f'data-testid="duplicidade-{ORGAO}-NE1"' in pagina and 'Desconsiderar registro' in pagina
    painel = client.get('/programacao-financeira/analise', params={'mes': '2109-03'}).text
    assert 'data-testid="cartao-duplicidades"' in painel and f'registros?ano={ANO}' in painel
    o = LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO, cod_registro="R1").one()
    r = client.post(f'/programacao-financeira/analise/registros/{o.seq_liberacao_origem}/desconsiderar',
                    data={'justificativa': 'Estornado', 'ano': str(ANO)}, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, f'/programacao-financeira/analise/registros?ano={ANO}')
    pagina = client.get('/programacao-financeira/analise/registros', params={'ano': str(ANO)}).text
    assert f'data-testid="considerar-{o.seq_liberacao_origem}"' in pagina
    r = client.post(f'/programacao-financeira/analise/registros/{o.seq_liberacao_origem}/considerar',
                    data={'ano': str(ANO)}, follow_redirects=False)
    assert r.status_code == 303
    r = client.post('/programacao-financeira/analise/registros/abc/considerar', headers={'accept': 'text/html'},
                    follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/analise/registros')
    r = client.get('/programacao-financeira/analise/registros', params={'ano': '20'}, headers={'accept': 'text/html'},
                   follow_redirects=False)
    assert r.status_code == 303


def test_permissao_de_desconsiderar(ilha, app):
    """controle-acesso R25: 403 sem a permissão; operador não a recebe."""
    from fastapi.testclient import TestClient

    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS
    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    assert "liberacao_origem.desconsiderar" not in MATRIZ_PERFIS["OPERADOR"]
    assert "liberacao_origem.desconsiderar" not in MATRIZ_PERFIS["CONSULTA"]
    assert "liberacao_origem.desconsiderar" in MATRIZ_PERFIS["GESTOR_FINANCEIRO"]
    cod = "AL48D_CONS"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL48D", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        p = Permissao.query.filter_by(cod_permissao="documento_pagar.consultar").one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        assert tc.post('/programacao-financeira/analise/registros/1/desconsiderar').status_code == 403
        assert tc.post('/programacao-financeira/analise/registros/1/considerar').status_code == 403
        assert tc.get('/programacao-financeira/analise/registros').status_code == 200
    finally:
        sessao = _db().session
        sessao.rollback()
        perfil = Perfil.query.filter_by(cod_perfil=cod).first()
        if perfil is not None:
            UsuarioPerfil.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
            PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
            sessao.delete(perfil)
        usuario = Usuario.query.filter_by(nom_usuario=f"teste_{cod.lower()}").first()
        if usuario is not None:
            UsuarioPerfil.query.filter_by(seq_usuario=usuario.seq_usuario).delete()
            sessao.delete(usuario)
        sessao.commit()



def test_registro_inativo_fica_fora_das_listas(ilha):
    """R89: só registro ativo entra nas listas e na contagem."""
    from fluxocaixa.models import LiberacaoOrigem
    from fluxocaixa.services import liberacao_origem_service as lo

    _posicao(_linha())
    _carregar(_origem("R1", "NE1", "1", fonte="500"), _origem("R2", "NE1", "2", fonte="500"))
    LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO, cod_registro="R2").update({'ind_status': 'I'})
    _db().session.commit()
    r = lo.registros(ANO)
    assert not [d for d in r.duplicidades if d.cod_orgao == ORGAO]
    assert [x.cod_registro for x in r.sem_remessa if x.cod_orgao == ORGAO] == ["R1"]
    LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO, cod_registro="R1").update({'ind_desconsiderado': 'S',
                                                                               'ind_status': 'I'})
    _db().session.commit()
    assert [x for x in lo.registros(ANO).desconsiderados if x.cod_orgao == ORGAO] == []


def test_candidatos_transitivos_entram_juntos():
    """Revisão M2 da 48d (decisão registrada no R89): A(500), B(sem fonte), C(501)
    — B casa com A e com C, e os três entram no mesmo candidato."""
    from types import SimpleNamespace as N

    from fluxocaixa.services.liberacao_origem_service import candidatos_duplicidade

    regs = [N(cod_orgao=1, cod_documento="A", cod_registro=r, cod_fonte=f, cod_classe_prioridade=None)
            for r, f in (("R1", "500"), ("R2", None), ("R3", "501"))]
    assert [[x.cod_registro for x in lista] for _o, _d, lista in candidatos_duplicidade(regs)] == [["R1", "R2", "R3"]]


def test_ligado_a_documento_anulado_pode_ser_desconsiderado(ilha):
    """Revisão M1 da 48d: R1 confirmou a linha, o documento foi anulado no lote —
    sem item vivo, o registro pode ser desconsiderado."""
    from fluxocaixa.models import LiberacaoOrigem
    from fluxocaixa.services import liberacao_origem_service as lo
    from fluxocaixa.services import lote_documento_service as s

    _layout()
    _posicao(_linha(valor="10"), _linha(documento="NE2", valor="5"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    _carregar(_origem("R1", "NE1", "10"), _origem("R2", "NE1", "7"))
    s.anular_documento(seq, ORGAO, "NE1", "Estornado no sistema contábil")
    r = lo.registros(ANO)
    candidato = next(d for d in r.duplicidades if (d.cod_orgao, d.cod_documento) == (ORGAO, "NE1"))
    assert (candidato.pelo_modulo, candidato.mesmo_valor) == (True, False)
    assert set(r.lotes.values()) == {seq}
    o = LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO, cod_registro="R1").one()
    lo.desconsiderar(o.seq_liberacao_origem, "Estornado no sistema contábil")
    assert not [d for d in lo.registros(ANO).duplicidades if d.cod_orgao == ORGAO]
    assert lo.contar_duplicidades(ANO) == len(lo.registros(ANO).duplicidades)


def test_mesmo_valor_e_quem_desconsiderou(ilha):
    from fluxocaixa.services import liberacao_origem_service as lo

    _posicao(_linha())
    _carregar(_origem("R1", "NE1", "3"), _origem("R2", "NE1", "3"))
    d = next(x for x in lo.registros(ANO).duplicidades if x.cod_orgao == ORGAO)
    assert (d.mesmo_valor, d.pelo_modulo, d.total) == (True, False, Decimal("6.00"))
    lo.desconsiderar(d.registros[0].seq_liberacao_origem, "Estornado")
    r = lo.registros(ANO)
    assert r.pessoas and all(isinstance(n, str) for n in r.pessoas.values())
