"""Unitários — lote de documentos a pagar (desembolso R38–R46, controle-acesso
R20–R21; CH-45a/45b).

Ilha: ano 2107 (relógio em 20/03/2107), órgãos 974501 e 974502. Dados
fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

DIA = date(2107, 3, 10)
ORGAO, ORGAO2 = 974501, 974502
_HTML = {'accept': 'text/html'}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import DocumentoPagar, LoteDocumento, LoteDocumentoItem, Orgao, PosicaoDocumento

    sessao = _db().session
    sessao.rollback()
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(
        LoteDocumento.num_ano_exercicio == 2107)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == 2107).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == 2107).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao.in_([ORGAO, ORGAO2])).delete(synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service
    from fluxocaixa.services.documento_pagar_service import _norm_conta

    definir_usuario_corrente(1)
    _limpar()
    _db().session.add_all([Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Lote A", ind_status='A'),
                           Orgao(cod_orgao=ORGAO2, nom_orgao="Órgão Lote B", ind_status='A')])
    _db().session.commit()
    relogio_fixo(datetime(2107, 3, 20, 12, tzinfo=timezone.utc))
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: (_norm_conta('0001'), _norm_conta('99999')))
    # a trava pelo caixa (CH-46a) tem testes próprios; aqui o caixa vazio recusaria tudo
    from fluxocaixa.services import trava_lote_service as _trava
    monkeypatch.setattr(_trava, 'trava_ligada', lambda: False)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    yield
    _limpar()


def _linha(documento, orgao=ORGAO, **kw):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    dados = dict(cod_orgao=str(orgao), cod_documento=documento, cod_fonte="500", cod_natureza="339039",
                 dat_emissao="2107-03-01", dat_programacao="2107-03-12", val_documento="10",
                 num_agencia="0001", num_conta="99999")
    dados.update(kw)
    return LinhaDocumento(**dados)


def _importar(linhas, dia=DIA):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    resultado = importar_posicao(dia, linhas)
    assert resultado.com_erro == 0, resultado.detalhe_erros


def _sel(*chaves):
    return json.dumps([{'orgao': o, 'documento': d} for o, d in chaves])


def _registrar(*documentos, finalidade="Pagamento da semana", orgao=ORGAO):
    from fluxocaixa.services import lote_documento_service as s

    return s.registrar(_sel(*((orgao, d) for d in documentos)), finalidade)


def _itens(lote_seq):
    from fluxocaixa.models import LoteDocumentoItem

    _db().session.expire_all()
    return {i.cod_documento: i for i in LoteDocumentoItem.query.filter_by(seq_lote_documento=lote_seq)}


def _conferir_vivo():
    """ind_vivo bate com a definição (lote P/L, item ativo e não anulado)."""
    from fluxocaixa.models import LoteDocumentoItem

    _db().session.expire_all()
    for item in LoteDocumentoItem.query.all():
        esperado = item.lote.cod_situacao in ('P', 'L') and item.ind_status == 'A' and item.cod_situacao != 'A'
        assert (item.ind_vivo == 'S') is esperado, (item.seq_lote_documento, item.cod_documento)


# ---------------------------------------------------------------- registro

def test_registrar_grava_retrato_e_quem_registrou(ilha):
    _importar([_linha("NE1", cod_fonte="501", val_documento="50", dat_programacao="2107-03-14",
                      cod_natureza="339039"),
               _linha("NE1", cod_fonte="500", val_documento="100", dat_programacao="2107-03-12"),
               _linha("NE2", val_documento="7.5")])
    lote = _registrar("NE1", "NE2")
    assert (lote.cod_situacao, lote.dat_posicao, lote.num_ano_exercicio, lote.cod_pessoa_inclusao) == (
        'P', DIA, 2107, 1)
    itens = _itens(lote.seq_lote_documento)
    ne1 = itens["NE1"]
    assert (ne1.val_documento, ne1.cod_fonte, ne1.dat_programacao, ne1.cod_tipo_obrigacao, ne1.ind_vivo) == (
        Decimal("150.00"), "500", date(2107, 3, 12), 'O', 'S')
    assert ne1.dsc_classe_obrigacao == "NAO_CLASSIFICADA"
    _conferir_vivo()


def test_conferir_agrupa_por_orgao_e_fonte(ilha):
    from fluxocaixa.services import lote_documento_service as s

    _importar([_linha("NE1", val_documento="10"), _linha("NE2", cod_fonte="501", val_documento="5"),
               _linha("NE3", orgao=ORGAO2, val_documento="1")])
    c = s.conferir(_sel((ORGAO2, "NE3"), (ORGAO, "NE2"), (ORGAO, "NE1")))
    assert (c.quantidade, c.total, c.tipo, c.posicao) == (3, Decimal("16"), 'O', DIA)
    assert [(o, n, sub, [(f, sf, [r.cod_documento for r in docs]) for f, sf, docs in fontes])
            for o, n, sub, fontes in c.grupos] == [
        (ORGAO, "Órgão Lote A", Decimal("15"), [("500", Decimal("10"), ["NE1"]), ("501", Decimal("5"), ["NE2"])]),
        (ORGAO2, "Órgão Lote B", Decimal("1"), [("500", Decimal("1"), ["NE3"])])]
    assert json.loads(c.selecao)[0] == {'orgao': ORGAO2, 'documento': 'NE3'}


@pytest.mark.parametrize("tipos, esperado", [(['O'], 'O'), (['D', 'D'], 'D'), (['O', 'D'], 'M'), ([], '')])
def test_tipo_do_lote(tipos, esperado):
    from fluxocaixa.services.lote_documento_service import tipo_do_lote

    assert tipo_do_lote(tipos) == esperado


def test_recusas_do_registro(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import ConflitoError, RegraNegocioError

    _importar([_linha("OK"), _linha("ERR", cod_situacao="E"), _linha("ERR", cod_fonte="501"),
               _linha("OUT", num_conta="123"), _linha("ZERO", val_documento="0"),
               _linha("NEG", val_documento="10"), _linha("NEG", cod_fonte="501", val_documento="-15"),
               _linha("EST", val_documento="10"), _linha("EST", cod_fonte="501", val_documento="-3")])
    casos = [
        (_sel((ORGAO, "OK"), (ORGAO, "OK")), RegraNegocioError, f"Documento repetido no lote: {ORGAO}/OK."),
        (_sel((ORGAO, "NADA")), ConflitoError,
         f"O documento {ORGAO}/NADA não está na fila de 10/03/2107 (já liberado, pago ou cancelado)."),
        (_sel((ORGAO, "ERR")), RegraNegocioError,
         f"O documento {ORGAO}/ERR está com erro de execução no sistema contábil e não pode ser liberado."),
        (_sel((ORGAO, "OUT")), RegraNegocioError, f"O documento {ORGAO}/OUT é pago por outra conta e não entra em lote."),
        (_sel((ORGAO, "ZERO")), RegraNegocioError,
         f"O documento {ORGAO}/ZERO tem valor zero ou negativo e não pode ser liberado."),
        (_sel((ORGAO, "NEG")), RegraNegocioError,
         f"O documento {ORGAO}/NEG tem valor zero ou negativo e não pode ser liberado."),
    ]
    for selecao, erro, mensagem in casos:
        with pytest.raises(erro) as exc:
            s.registrar(selecao, "x")
        assert exc.value.mensagem == mensagem
    # estorno dentro de documento positivo passa (N3 é do total)
    assert _registrar("EST").cod_situacao == 'P'
    with pytest.raises(ConflitoError) as exc:
        _registrar("OK", "EST")
    assert exc.value.mensagem == f"O documento {ORGAO}/EST já está no lote {_lote_do('EST')}."
    from fluxocaixa.models import LoteDocumento

    assert LoteDocumento.query.filter_by(num_ano_exercicio=2107).count() == 1   # nada gravado na recusa


def _lote_do(documento):
    from fluxocaixa.models import LoteDocumentoItem

    return LoteDocumentoItem.query.filter_by(cod_documento=documento, ind_vivo='S').one().seq_lote_documento


@pytest.mark.parametrize("texto, mensagem", [
    (None, "O lote precisa ter ao menos um documento."),
    ("  ", "O lote precisa ter ao menos um documento."),
    ("[]", "O lote precisa ter ao menos um documento."),
    ("{", "Informe o órgão e o número de cada documento do lote."),
    ('{"orgao": 1}', "Informe o órgão e o número de cada documento do lote."),
    ('[1]', "Informe o órgão e o número de cada documento do lote."),
    ('[{"orgao": "x", "documento": "a"}]', "Informe o órgão e o número de cada documento do lote."),
    ('[{"orgao": true, "documento": "a"}]', "Informe o órgão e o número de cada documento do lote."),
    ('[{"orgao": 1234567890, "documento": "a"}]', "Informe o órgão e o número de cada documento do lote."),
    ('[{"orgao": 1, "documento": " "}]', "Informe o órgão e o número de cada documento do lote."),
    ('[{"orgao": 1, "documento": 5}]', "Informe o órgão e o número de cada documento do lote."),
    ('[{"orgao": 1, "documento": "' + "x" * 61 + '"}]', "Informe o órgão e o número de cada documento do lote."),
    (json.dumps([{'orgao': 1, 'documento': str(n)} for n in range(2001)]), "O lote tem no máximo 2000 documentos."),
    ("x" * 240001, "O lote tem no máximo 2000 documentos."),
])
def test_ler_selecao_recusa(texto, mensagem):
    from fluxocaixa.services.lote_documento_service import ler_selecao
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        ler_selecao(texto)
    assert exc.value.mensagem == mensagem


def test_ler_selecao_aceita():
    from fluxocaixa.services.lote_documento_service import ler_selecao

    assert ler_selecao('[{"orgao": "974501", "documento": " NE/1\\u0000 "}, {"orgao": 2, "documento": "x"}]') == [
        (974501, "NE/1"), (2, "x")]
    assert len(ler_selecao(json.dumps([{'orgao': 1, 'documento': str(n)} for n in range(2000)]))) == 2000


@pytest.mark.parametrize("finalidade, mensagem", [
    ("", "A finalidade do lote é obrigatória."), ("  \x00 ", "A finalidade do lote é obrigatória."),
    ("x" * 1001, "A finalidade do lote tem no máximo 1000 caracteres."),
])
def test_finalidade(ilha, finalidade, mensagem):
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([_linha("NE1")])
    with pytest.raises(RegraNegocioError) as exc:
        _registrar("NE1", finalidade=finalidade)
    assert exc.value.mensagem == mensagem
    assert _registrar("NE1", finalidade="x" * 1000).dsc_finalidade == "x" * 1000


def test_sem_posicao(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="Não há posição da fila de documentos importada."):
        s.conferir(_sel((ORGAO, "NE1")))


def test_posicao_vigente_e_a_ultima_ate_hoje(ilha):
    from fluxocaixa.services.validacao import ConflitoError

    _importar([_linha("VELHO")], date(2107, 3, 9))
    _importar([_linha("NOVO")], DIA)
    assert _registrar("NOVO").dat_posicao == DIA
    with pytest.raises(ConflitoError, match="não está na fila de 10/03/2107"):
        _registrar("VELHO")


def test_corrida_no_indice_vira_conflito(ilha, monkeypatch):
    """A validação não viu o lote vivo (corrida): o índice parcial recusa e a
    mensagem sai com o número do lote."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import ConflitoError

    _importar([_linha("NE1"), _linha("NE2")])
    primeiro = _registrar("NE1")
    real = s.lotes_vivos
    chamadas = []

    def cego(chaves):
        chamadas.append(1)
        return {} if len(chamadas) == 1 else real(chaves)

    monkeypatch.setattr(s, 'lotes_vivos', cego)
    with pytest.raises(ConflitoError) as exc:
        _registrar("NE2", "NE1")
    assert exc.value.mensagem == f"O documento {ORGAO}/NE1 já está no lote {primeiro.seq_lote_documento}."
    monkeypatch.setattr(s, 'lotes_vivos', lambda chaves: {})
    with pytest.raises(ConflitoError) as exc:
        _registrar("NE1")
    assert exc.value.mensagem == s.MSG_CORRIDA
    _conferir_vivo()


# ---------------------------------------------------------------- recusa

def test_recusar(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([_linha("NE1")])
    lote = _registrar("NE1")
    for texto, mensagem in (("", "A justificativa é obrigatória."), (" \x00", "A justificativa é obrigatória."),
                            ("x" * 501, "A justificativa tem no máximo 500 caracteres.")):
        with pytest.raises(RegraNegocioError) as exc:
            s.recusar(lote.seq_lote_documento, texto)
        assert exc.value.mensagem == mensagem
    s.recusar(lote.seq_lote_documento, "  sem saldo  ")
    _db().session.expire_all()
    from fluxocaixa.models import LoteDocumento

    recusado = _db().session.get(LoteDocumento, lote.seq_lote_documento)
    assert (recusado.cod_situacao, recusado.dsc_justificativa_encerramento, recusado.cod_pessoa_encerramento) == (
        'R', "sem saldo", 1)
    assert recusado.dat_encerramento.date() == date(2107, 3, 20)
    _conferir_vivo()
    assert _registrar("NE1").cod_situacao == 'P'   # o documento voltou a ser selecionável
    with pytest.raises(RegraNegocioError, match="Só um lote pendente pode ser aprovado ou recusado."):
        s.recusar(lote.seq_lote_documento, "de novo")


@pytest.mark.parametrize("seq", [99999999, 0, -1, 2 ** 31, "1", None])
def test_lote_inexistente(ilha, seq):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    for funcao in (lambda: s.recusar(seq, "x"), lambda: s.retirar(seq, ORGAO, "NE1"),
                   lambda: s.incluir(seq, _sel((ORGAO, "NE1"))), lambda: s.detalhe(seq)):
        with pytest.raises(RegraNegocioError, match="Lote de liberação .* não encontrado."):
            funcao()


# ---------------------------------------------------------------- edição

def test_retirar(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([_linha("NE1"), _linha("NE2")])
    lote = _registrar("NE1", "NE2")
    with pytest.raises(RegraNegocioError, match=f"O documento {ORGAO}/NE9 não está no lote."):
        s.retirar(lote.seq_lote_documento, ORGAO, "NE9")
    s.retirar(lote.seq_lote_documento, ORGAO, "NE1")
    itens = _itens(lote.seq_lote_documento)
    assert (itens["NE1"].ind_status, itens["NE1"].ind_vivo) == ('I', 'N')
    with pytest.raises(RegraNegocioError, match=f"O documento {ORGAO}/NE1 não está no lote."):
        s.retirar(lote.seq_lote_documento, ORGAO, "NE1")   # já retirado
    with pytest.raises(RegraNegocioError, match="O lote não pode ficar vazio"):
        s.retirar(lote.seq_lote_documento, ORGAO, "NE2")
    assert _registrar("NE1").cod_situacao == 'P'   # retirado volta a ser selecionável na hora
    _conferir_vivo()
    s.recusar(lote.seq_lote_documento, "fim")
    with pytest.raises(RegraNegocioError, match="Só um lote pendente pode ser editado."):
        s.retirar(lote.seq_lote_documento, ORGAO, "NE2")


def test_incluir_e_reincluir_refaz_retrato(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import ConflitoError, RegraNegocioError

    _importar([_linha("NE1"), _linha("NE2", val_documento="5"), _linha("NE3")])
    lote = _registrar("NE1", "NE2")
    s.retirar(lote.seq_lote_documento, ORGAO, "NE2")
    # a posição de hoje muda o valor de NE2
    _importar([_linha("NE1"), _linha("NE2", val_documento="8"), _linha("NE3")], date(2107, 3, 20))
    with pytest.raises(RegraNegocioError, match="Informe ao menos um documento para incluir no lote."):
        s.incluir(lote.seq_lote_documento, "[]")
    with pytest.raises(ConflitoError, match=f"já está no lote {lote.seq_lote_documento}"):
        s.incluir(lote.seq_lote_documento, _sel((ORGAO, "NE1")))
    s.incluir(lote.seq_lote_documento, _sel((ORGAO, "NE2"), (ORGAO, "NE3")))
    itens = _itens(lote.seq_lote_documento)
    assert (itens["NE2"].ind_status, itens["NE2"].val_documento, itens["NE2"].dat_posicao) == (
        'A', Decimal("8.00"), date(2107, 3, 20))
    assert itens["NE3"].ind_vivo == 'S' and len(itens) == 3
    _conferir_vivo()
    s.recusar(lote.seq_lote_documento, "fim")
    with pytest.raises(RegraNegocioError, match="Só um lote pendente pode ser editado."):
        s.incluir(lote.seq_lote_documento, _sel((ORGAO, "NE3")))


def test_incluir_respeita_o_maximo(ilha, monkeypatch):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([_linha("NE1"), _linha("NE2")])
    lote = _registrar("NE1")
    monkeypatch.setattr(s, 'MAX_DOCUMENTOS', 1)
    with pytest.raises(RegraNegocioError, match="no máximo"):
        s.incluir(lote.seq_lote_documento, _sel((ORGAO, "NE2")))


# ---------------------------------------------------------------- consulta

def test_listar_e_detalhe(ilha, relogio_fixo):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([_linha("NE1", val_documento="10"), _linha("NE2", orgao=ORGAO2, cod_fonte="501", val_documento="5"),
               _linha("NE3", val_documento="2")])
    a = _registrar("NE1")
    b = s.registrar(_sel((ORGAO, "NE3"), (ORGAO2, "NE2")), "Outro")
    s.recusar(a.seq_lote_documento, "não")
    lista = s.listar("2107-03")
    assert [(l.seq, l.documentos, l.valor, l.orgaos, l.fontes, l.situacao, l.tipo) for l in lista.lotes
            if l.seq in (a.seq_lote_documento, b.seq_lote_documento)] == [
        (b.seq_lote_documento, 2, Decimal("7.00"), 2, 2, 'P', 'O'),
        (a.seq_lote_documento, 1, Decimal("10.00"), 1, 1, 'R', 'O')]
    assert [l.seq for l in s.listar("2107-03", "p").lotes] == [b.seq_lote_documento]
    assert s.listar("2107-03", "x").situacao == ''
    assert s.listar("2107-02").lotes == []
    assert s.listar(None).mes == "2107-03"
    for ruim in ("2107-13", "2107-3", "abc", "1899-01", "2107-00"):
        with pytest.raises(RegraNegocioError, match="Mês inválido"):
            s.listar(ruim)
    d = s.detalhe(b.seq_lote_documento)
    assert (d.quantidade, d.total, d.tipo, d.nome_situacao) == (2, Decimal("7"), 'O', 'Pendente')
    assert [g[0] for g in d.grupos] == [ORGAO, ORGAO2]
    relogio_fixo(datetime(2107, 4, 2, 12, tzinfo=timezone.utc))
    assert s.listar(None).mes == "2107-04"


def test_passagens(ilha):
    from fluxocaixa.services import lote_documento_service as s

    _importar([_linha("NE1"), _linha("NE2")])
    a = _registrar("NE1")
    s.recusar(a.seq_lote_documento, "não")
    b = _registrar("NE1", "NE2")
    s.retirar(b.seq_lote_documento, ORGAO, "NE1")
    assert [(p.lote, p.situacao, p.retirado, p.vivo) for p in s.passagens(ORGAO, "NE1")] == [
        (b.seq_lote_documento, 'Pendente', True, False), (a.seq_lote_documento, 'Recusado', False, False)]
    assert s.passagens(ORGAO, "NADA") == []


# ---------------------------------------------------------------- telas

def test_fluxo_pelas_telas(ilha, client):
    _importar([_linha("NE1", dat_programacao="2107-03-12"), _linha("NE2", dat_programacao="2107-03-12"),
               _linha("ERR", cod_situacao="E")])
    fila = client.get('/programacao-financeira/fila', params={'posicao': '2107-03-10', 'situacao': ''})
    assert fila.status_code == 200 and 'data-testid="barra-selecao"' in fila.text
    assert fila.text.count('data-testid="selecionar-documento"') == 2   # ERR sem caixa
    chaves = client.get('/programacao-financeira/fila/chaves', params={'situacao': ''}).json()
    assert sorted(d['documento'] for d in chaves['documentos']) == ["NE1", "NE2"]
    conferencia = client.post('/programacao-financeira/lotes/conferir', data={'selecao': _sel((ORGAO, "NE1"))})
    assert conferencia.status_code == 200 and 'data-testid="form-registrar-lote"' in conferencia.text
    sem_finalidade = client.post('/programacao-financeira/lotes', data={'selecao': _sel((ORGAO, "NE1"))})
    assert sem_finalidade.status_code == 400 and "A finalidade do lote é obrigatória." in sem_finalidade.text
    r = client.post('/programacao-financeira/lotes', data={'selecao': _sel((ORGAO, "NE1")), 'finalidade': 'F'},
                    follow_redirects=False)
    assert r.status_code == 303
    destino = r.headers['location']
    assert destino.endswith('?registrado=2107-03-10')
    seq = int(destino.split('/')[-1].split('?')[0])
    detalhe = client.get(destino)
    assert 'data-limpar-selecao="2107-03-10"' in detalhe.text and f'Lote {seq} registrado.' in detalhe.text
    fila = client.get('/programacao-financeira/fila', params={'situacao': ''})
    assert f'href="/programacao-financeira/lotes/{seq}" data-testid="lote-do-documento">Lote {seq}</a>' in fila.text
    assert [d['documento'] for d in client.get('/programacao-financeira/fila/chaves',
                                                params={'situacao': ''}).json()['documentos']] == ["NE2"]
    # inclusão pela fila em modo "incluindo no lote N"
    modo = client.get('/programacao-financeira/fila', params={'lote': seq, 'situacao': ''})
    assert 'data-testid="faixa-incluindo"' in modo.text and f'/programacao-financeira/lotes/{seq}/incluir' in modo.text
    r = client.post(f'/programacao-financeira/lotes/{seq}/incluir', data={'selecao': _sel((ORGAO, "NE2"))},
                    follow_redirects=False)
    assert r.status_code == 303
    r = client.post(f'/programacao-financeira/lotes/{seq}/retirar', data={'orgao': ORGAO, 'documento': 'NE1'},
                    follow_redirects=False)
    assert r.status_code == 303
    lista = client.get('/programacao-financeira/lotes', params={'mes': '2107-03'})
    assert f'data-testid="lote-{seq}"' in lista.text
    r = client.post(f'/programacao-financeira/lotes/{seq}/recusar', data={'justificativa': 'J'},
                    follow_redirects=False)
    assert r.status_code == 303
    assert 'Recusado' in client.get(f'/programacao-financeira/lotes/{seq}').text
    passagens = client.get('/programacao-financeira/fila/documento', params={'orgao': ORGAO, 'documento': 'NE1'})
    assert f'data-testid="passagem-{seq}"' in passagens.text


def test_telas_recusas_viram_mensagem(ilha, client):
    _importar([_linha("NE1")])
    casos = [
        ('post', '/programacao-financeira/lotes/conferir', {'selecao': '[]'}, '/programacao-financeira/fila'),
        ('post', '/programacao-financeira/lotes', {'selecao': _sel((ORGAO, "X")), 'finalidade': 'F'},
         '/programacao-financeira/fila'),
        ('get', '/programacao-financeira/lotes/abc', None, '/programacao-financeira/lotes'),
        ('get', '/programacao-financeira/lotes/99999999', None, '/programacao-financeira/lotes'),
        ('get', '/programacao-financeira/lotes?mes=2107-13', None, '/programacao-financeira/lotes'),
        ('post', '/programacao-financeira/lotes/99999999/recusar', {'justificativa': 'x'},
         '/programacao-financeira/lotes/99999999'),
        ('post', '/programacao-financeira/lotes/1/retirar', {'orgao': 'x', 'documento': 'a'},
         '/programacao-financeira/lotes/1'),
        ('get', '/programacao-financeira/fila?lote=abc', None, '/programacao-financeira/fila'),
        ('get', '/programacao-financeira/fila?lote=99999999', None, '/programacao-financeira/fila'),
    ]
    for metodo, url, dados, destino in casos:
        r = getattr(client, metodo)(url, data=dados, headers=_HTML, follow_redirects=False) if dados else \
            client.get(url, headers=_HTML, follow_redirects=False)
        assert (r.status_code, r.headers.get('location')) == (303, destino), url


def test_fila_em_posicao_antiga_sem_caixas(ilha, client):
    _importar([_linha("NE1")], date(2107, 3, 9))
    _importar([_linha("NE1")], DIA)
    antiga = client.get('/programacao-financeira/fila', params={'posicao': '2107-03-09', 'situacao': ''})
    assert 'barra-selecao' not in antiga.text
    assert 'barra-selecao' in client.get('/programacao-financeira/fila', params={'situacao': ''}).text


def test_fila_lote_nao_pendente_nao_edita(ilha, client):
    from fluxocaixa.services import lote_documento_service as s

    _importar([_linha("NE1")])
    lote = _registrar("NE1")
    s.recusar(lote.seq_lote_documento, "x")
    r = client.get('/programacao-financeira/fila', params={'lote': lote.seq_lote_documento}, headers=_HTML,
                   follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, f'/programacao-financeira/lotes/{lote.seq_lote_documento}')


# ---------------------------------------------------------------- permissões

def _remover_perfil(cod):
    from fluxocaixa.models import Perfil, PerfilPermissao, Usuario, UsuarioPerfil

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


def _entrar(app, cod, permissoes):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    perfil = Perfil(cod_perfil=cod, dsc_perfil=f"Perfil {cod}", ind_status="A")
    _db().session.add(perfil)
    _db().session.flush()
    for codigo in ("dashboard.exibir", *permissoes):
        p = Permissao.query.filter_by(cod_permissao=codigo).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    return tc


def test_permissoes_por_rota(ilha, app):
    _importar([_linha("NE1"), _linha("NE2")])
    lote = _registrar("NE1", "NE2")
    seq = lote.seq_lote_documento
    try:
        so_fila = _entrar(app, "AL45A_FILA", ("documento_pagar.consultar",))
        pagina = so_fila.get('/programacao-financeira/fila', params={'situacao': ''}).text
        assert 'barra-selecao' not in pagina and 'aba-lotes' not in pagina   # sem registrar: sem caixas
        assert so_fila.get('/programacao-financeira/lotes').status_code == 403
        assert so_fila.post('/programacao-financeira/lotes/conferir', data={'selecao': '[]'}).status_code == 403
        assert so_fila.post('/programacao-financeira/lotes', data={'selecao': '[]'}).status_code == 403
        consulta = _entrar(app, "AL45A_CONS", ("lote_documento.consultar",))
        detalhe = consulta.get(f'/programacao-financeira/lotes/{seq}')
        assert detalhe.status_code == 200
        assert 'form-recusar-lote' not in detalhe.text and 'retirar-documento' not in detalhe.text
        assert 'menu-lotes-documento' in detalhe.text
        assert consulta.post(f'/programacao-financeira/lotes/{seq}/recusar', data={'justificativa': 'x'}).status_code == 403
        assert consulta.post(f'/programacao-financeira/lotes/{seq}/retirar',
                             data={'orgao': ORGAO, 'documento': 'NE1'}).status_code == 403
        assert consulta.post(f'/programacao-financeira/lotes/{seq}/incluir', data={'selecao': '[]'}).status_code == 403
        editor = _entrar(app, "AL45A_ALT", ("lote_documento.consultar", "documento_pagar.consultar",
                                            "lote_documento.alterar"))
        detalhe = editor.get(f'/programacao-financeira/lotes/{seq}').text
        assert 'retirar-documento' in detalhe and 'incluir-documentos' in detalhe and 'form-recusar-lote' not in detalhe
        modo = editor.get('/programacao-financeira/fila', params={'lote': seq, 'situacao': ''}).text
        assert 'barra-selecao' in modo
        assert editor.get('/programacao-financeira/fila', params={'situacao': ''}).text.count('barra-selecao') == 0
    finally:
        for cod in ("AL45A_FILA", "AL45A_CONS", "AL45A_ALT"):
            _remover_perfil(cod)


def test_matriz_de_perfis():
    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS, PERMISSOES

    codigos = {c for c, _ in PERMISSOES}
    novas = {"lote_documento.consultar", "lote_documento.incluir", "lote_documento.alterar", "lote_documento.aprovar"}
    assert novas <= codigos
    assert {"lote_documento.consultar", "lote_documento.incluir", "lote_documento.alterar"} <= MATRIZ_PERFIS["OPERADOR"]
    assert "lote_documento.aprovar" not in MATRIZ_PERFIS["OPERADOR"]
    assert "lote_documento.aprovar" in MATRIZ_PERFIS["GESTOR_FINANCEIRO"]
    assert MATRIZ_PERFIS["CONSULTA"] & novas == {"lote_documento.consultar"}


def test_lista_de_dezembro_vira_o_ano(ilha, relogio_fixo):
    """O mês de dezembro vai até 31/12 (o fim é 1º de janeiro do ano seguinte)."""
    from fluxocaixa.services import lote_documento_service as s

    relogio_fixo(datetime(2107, 12, 31, 12, tzinfo=timezone.utc))
    _importar([_linha("NE12", dat_emissao="2107-12-01", dat_programacao="2107-12-31")], date(2107, 12, 31))
    lote = _registrar("NE12")
    assert lote.dat_inclusao == date(2107, 12, 31)
    assert [l.seq for l in s.listar("2107-12").lotes] == [lote.seq_lote_documento]
    assert lote.seq_lote_documento not in [l.seq for l in s.listar("2107-11").lotes]


# ---------------------------------------------------------------- revisão (M1–M6, R5, R7)

@pytest.mark.parametrize("texto", ['[' * 100000, '[{"orgao": 974501, "documento": "\\ud800"}]'])
def test_selecao_hostil_e_recusa_nao_500(ilha, client, texto):
    """M1: aninhamento profundo e surrogate isolado viram recusa."""
    from fluxocaixa.services.lote_documento_service import MSG_CHAVE, ler_selecao
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        ler_selecao(texto)
    assert exc.value.mensagem == MSG_CHAVE
    r = client.post('/programacao-financeira/lotes/conferir', data={'selecao': texto}, headers=_HTML,
                    follow_redirects=False)
    assert r.status_code == 303


def test_campo_de_texto_como_arquivo_e_vazio(ilha, client):
    """M2: finalidade/justificativa enviadas como arquivo valem vazio."""
    _importar([_linha("NE1")])
    r = client.post('/programacao-financeira/lotes', data={'selecao': _sel((ORGAO, "NE1"))},
                    files={'finalidade': ('f.txt', b'x')}, headers=_HTML, follow_redirects=False)
    assert r.status_code == 400 and "A finalidade do lote é obrigatória." in r.text
    lote = _registrar("NE1")
    r = client.post(f'/programacao-financeira/lotes/{lote.seq_lote_documento}/recusar',
                    files={'justificativa': ('j.txt', b'x')}, headers=_HTML, follow_redirects=False)
    assert r.status_code == 303
    assert "A justificativa é obrigatória." in client.get(r.headers['location']).text


def test_mes_no_limite_do_calendario(ilha):
    """M3: ano 9999 não estoura o cálculo do fim do mês."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    assert s.listar("9998-12").lotes == []
    with pytest.raises(RegraNegocioError, match="Mês inválido"):
        s.listar("9999-12")


def test_quebra_de_linha_conta_um(ilha):
    """M4: \\r\\n do navegador conta como uma quebra, como o maxlength."""
    _importar([_linha("NE1")])
    texto = "\r\n".join(["x" * 99] * 10) + "x"   # 1000 no navegador, 1009 com \r\n
    lote = _registrar("NE1", finalidade=texto)
    assert len(lote.dsc_finalidade) == 1000 and "\r" not in lote.dsc_finalidade


def test_valor_nao_positivo_fica_fora_da_selecao(ilha, client):
    """M5: sem caixa e fora de "selecionar todas" quem o registro recusaria."""
    _importar([_linha("NE1"), _linha("ZERO", val_documento="0"), _linha("NEG", val_documento="-5")])
    fila = client.get('/programacao-financeira/fila', params={'situacao': ''})
    assert fila.text.count('data-testid="selecionar-documento"') == 1
    assert 'data-orgao="974501" data-documento="ZERO"' in fila.text   # a linha avisa o JS para podar
    chaves = client.get('/programacao-financeira/fila/chaves', params={'situacao': ''}).json()
    assert [d['documento'] for d in chaves['documentos']] == ["NE1"] and chaves['truncado'] is False


def test_chaves_avisa_truncamento(ilha, client, monkeypatch):
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha(f"NE{n}") for n in range(3)])
    monkeypatch.setattr(fila, 'MAX_CHAVES', 2)
    chaves = client.get('/programacao-financeira/fila/chaves', params={'situacao': ''}).json()
    assert len(chaves['documentos']) == 2 and chaves['truncado'] is True


def test_ins_e_alt_sao_permissoes_distintas(ilha, app):
    """M6: quem só registra não edita; quem só edita não registra (R20/R21)."""
    _importar([_linha("NE1"), _linha("NE2"), _linha("NE3")])
    seq = _registrar("NE1", "NE2").seq_lote_documento
    try:
        so_ins = _entrar(app, "AL45A_INS", ("documento_pagar.consultar", "lote_documento.consultar",
                                            "lote_documento.incluir"))
        assert so_ins.post('/programacao-financeira/lotes/conferir',
                           data={'selecao': _sel((ORGAO, "NE3"))}).status_code == 200
        assert so_ins.post(f'/programacao-financeira/lotes/{seq}/retirar',
                           data={'orgao': ORGAO, 'documento': 'NE1'}).status_code == 403
        assert so_ins.post(f'/programacao-financeira/lotes/{seq}/incluir',
                           data={'selecao': _sel((ORGAO, "NE3"))}).status_code == 403
        modo = so_ins.get('/programacao-financeira/fila', params={'lote': seq, 'situacao': ''}).text
        assert 'faixa-incluindo' not in modo and 'barra-selecao' not in modo   # R7
        assert 'barra-selecao' in so_ins.get('/programacao-financeira/fila', params={'situacao': ''}).text
        so_alt = _entrar(app, "AL45A_SOALT", ("documento_pagar.consultar", "lote_documento.consultar",
                                              "lote_documento.alterar"))
        assert so_alt.post('/programacao-financeira/lotes/conferir',
                           data={'selecao': _sel((ORGAO, "NE3"))}).status_code == 403
        assert so_alt.post('/programacao-financeira/lotes',
                           data={'selecao': _sel((ORGAO, "NE3")), 'finalidade': 'F'}).status_code == 403
        assert so_alt.post(f'/programacao-financeira/lotes/{seq}/incluir',
                           data={'selecao': _sel((ORGAO, "NE3"))}).status_code == 303
        assert so_alt.post(f'/programacao-financeira/lotes/{seq}/retirar',
                           data={'orgao': ORGAO, 'documento': 'NE1'}).status_code == 303
    finally:
        for cod in ("AL45A_INS", "AL45A_SOALT"):
            _remover_perfil(cod)


def test_encerramento_guarda_a_hora(ilha):
    """R5: a recusa grava data e hora."""
    from fluxocaixa.models import LoteDocumento
    from fluxocaixa.services import lote_documento_service as s

    _importar([_linha("NE1")])
    lote = _registrar("NE1")
    s.recusar(lote.seq_lote_documento, "x")
    _db().session.expire_all()
    assert _db().session.get(LoteDocumento, lote.seq_lote_documento).dat_encerramento.hour != 0


def test_modo_da_selecao_na_pagina(ilha, client):
    """R2/R3: chave por modo; o registro manda limpar a seleção do modo certo."""
    _importar([_linha("NE1"), _linha("NE2")])
    assert 'data-modo="novo"' in client.get('/programacao-financeira/fila', params={'situacao': ''}).text
    r = client.post('/programacao-financeira/lotes', data={'selecao': _sel((ORGAO, "NE1")), 'finalidade': 'F'},
                    follow_redirects=False)
    seq = int(r.headers['location'].split('/')[-1].split('?')[0])
    assert 'data-modo="novo"' in client.get(r.headers['location']).text
    assert f'data-modo="lote-{seq}"' in client.get('/programacao-financeira/fila',
                                                   params={'lote': seq, 'situacao': ''}).text
    r = client.post(f'/programacao-financeira/lotes/{seq}/incluir', data={'selecao': _sel((ORGAO, "NE2"))},
                    follow_redirects=False)
    assert r.headers['location'].endswith('&modo=lote')
    assert f'data-modo="lote-{seq}"' in client.get(r.headers['location']).text
