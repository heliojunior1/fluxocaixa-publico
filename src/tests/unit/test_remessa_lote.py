"""Unitários — arquivo de remessa do lote liberado (desembolso R69–R73,
controle-acesso R24; CH-47b).

Ilha: ano 2109 (relógio em 20/03/2109; plano próprio por monkeypatch),
órgãos 975301/975302, rubricas "AL47R …" (2.954.x). Trava pelo caixa
desligada. Dados fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook

ANO = 2109
DIA = date(2109, 3, 10)
ORGAO = 975301
ORGAO2 = 975302
_HTML = {'accept': 'text/html'}

COLUNAS = [
    {'titulo': 'Lote', 'tipo': 'T', 'conteudo': '{lote}'},
    {'titulo': 'Doc', 'tipo': 'T', 'conteudo': 'Doc {documento}', 'conteudo_agrupado': 'Docs {documentos}',
     'tamanho': 30},
    {'titulo': 'Fonte', 'tipo': 'T', 'conteudo': '{fonte}'},
    {'titulo': 'Valor', 'tipo': 'N', 'conteudo': '{valor}'},
    {'titulo': 'Obs', 'tipo': 'T', 'conteudo': 'Item {descricao_item} do lote {lote}', 'conteudo_agrupado': 'Lote {lote}',
     'tamanho': 25},
    {'titulo': 'Credor', 'tipo': 'T', 'conteudo': '{nome_credor}', 'conteudo_agrupado': '{quantidade} doc(s)'},
]


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, FonteRecurso, LayoutRemessa, AutorizacaoDesembolso, LiberacaoEvento,
                                   LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento,
                                   PagamentoLiberacao, PosicaoDocumento, Qualificador, RemessaLote, RemessaLoteLinha,
                                   RemessaLoteLinhaItem)

    sessao = _db().session
    sessao.rollback()
    orgaos = (ORGAO, ORGAO2)
    libs = [l for (l,) in sessao.query(AutorizacaoDesembolso.seq_liberacao).filter(AutorizacaoDesembolso.cod_orgao.in_(orgaos))]
    if libs:
        PagamentoLiberacao.query.filter(PagamentoLiberacao.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(libs)).delete(synchronize_session=False)
    Pagamento.query.filter(Pagamento.cod_orgao.in_(orgaos)).delete(synchronize_session=False)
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
    LayoutRemessa.query.filter(LayoutRemessa.nom_layout.like("AL47R%")).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.num_exercicio_vigencia == ANO).delete(synchronize_session=False)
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
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import LayoutRemessa, Orgao, Qualificador
    from fluxocaixa.services import (classificacao_obrigacao_service, documento_pagar_service, qualificador_service,
                                     trava_lote_service)
    from fluxocaixa.services import natureza_rubrica_service as n

    definir_usuario_corrente(1)
    _limpar()
    # layout ativo de outra origem (seed) não pode interferir: é inativado e devolvido no fim
    outros = [l.seq_layout_remessa for l in LayoutRemessa.query.filter_by(ind_status='A')]
    LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'I'})
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    monkeypatch.setattr(trava_lote_service, 'trava_ligada', lambda: False)
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.954", dsc_qualificador="AL47R despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador="2.954.1", dsc_qualificador="AL47R folha", num_ano_exercicio=ANO,
                                 ind_status='A', cod_qualificador_pai=desp.seq_qualificador),
                    Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Remessa", ind_status='A'),
                    Orgao(cod_orgao=ORGAO2, nom_orgao="Órgão Remessa Dois", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.954.1', 'num_ordem_avaliacao': '10'})
    yield
    _limpar()
    LayoutRemessa.query.filter(LayoutRemessa.ind_status == 'A').update({'ind_status': 'I'})
    LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'A'})
    _db().session.commit()


def _layout(colunas=None, agrupamento="orgao, fonte", cabecalho='S', modo='I', aba="Remessa"):
    from fluxocaixa.services import remessa_service

    return remessa_service.gravar_layout({'nom_layout': "AL47R layout", 'nom_aba': aba, 'ind_cabecalho': cabecalho,
                                          'cod_modo_padrao': modo, 'agrupamento': agrupamento,
                                          'colunas': json.dumps(colunas or COLUNAS)})


def _linha(orgao=ORGAO, documento="NE1", valor="100", fonte="500", natureza="33903900", **extra):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    return LinhaDocumento(cod_orgao=str(orgao), cod_documento=documento, cod_fonte=fonte, cod_natureza=natureza,
                          dat_emissao="2109-03-01", dat_programacao="2109-03-25", val_documento=valor, **extra)


def _posicao(*linhas, dia=DIA):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(dia, list(linhas))


def _lote(*chaves, aprovar=True):
    from fluxocaixa.services import lote_documento_service as s

    lote = s.registrar(json.dumps([{'orgao': o, 'documento': d} for o, d in chaves]), "Remessa de teste")
    if aprovar:
        s.aprovar(lote.seq_lote_documento)
    return lote.seq_lote_documento


def _linhas(seq, ativa=True):
    from fluxocaixa.models import RemessaLote

    _db().session.expire_all()
    consulta = RemessaLote.query.filter_by(seq_lote_documento=seq)
    if ativa:
        consulta = consulta.filter_by(ind_status='A')
    return [l for r in consulta.order_by(RemessaLote.num_versao) for l in r.linhas]


def _baixar(seq, modo='I'):
    from fluxocaixa.services import remessa_service

    arquivo = remessa_service.baixar(seq, modo)
    assert arquivo.nome == f"lote-{seq}-remessa.xlsx"
    return arquivo, load_workbook(BytesIO(arquivo.conteudo)).active


def _tabela(ws):
    return [["" if c.value is None else c.value for c in linha] for linha in ws.iter_rows()]


# ------------------------------------------------------------------ layout (puro)


def _validar(**mudancas):
    from fluxocaixa.services import remessa_layout as rl

    dados = {'nom_layout': "L", 'nom_aba': "Remessa", 'cod_modo_padrao': 'I', 'agrupamento': "orgao",
             'colunas': _coluna()}
    dados.update(mudancas)
    return rl.validar(dados)


def _coluna(**c):
    return json.dumps([dict({'titulo': 'Doc', 'tipo': 'T', 'conteudo': '{documento}',
                             'conteudo_agrupado': '{documentos}'}, **c)])


@pytest.mark.parametrize("mudancas, mensagem", [
    ({'nom_layout': ""}, "Informe o nome do layout (até 100 caracteres)."),
    ({'nom_layout': "x" * 101}, "Informe o nome do layout (até 100 caracteres)."),
    ({'nom_aba': "a" * 32}, "O nome da aba deve ter de 1 a 31 caracteres, sem [ ] : * ? / \\."),
    ({'nom_aba': "a/b"}, "O nome da aba deve ter de 1 a 31 caracteres, sem [ ] : * ? / \\."),
    ({'nom_aba': "'a"}, "O nome da aba deve ter de 1 a 31 caracteres, sem [ ] : * ? / \\."),
    ({'nom_aba': "a'"}, "O nome da aba deve ter de 1 a 31 caracteres, sem [ ] : * ? / \\."),
    ({'cod_modo_padrao': "X"}, "O modo da remessa deve ser I (individual) ou A (agrupado)."),
    ({'agrupamento': ""}, "Informe ao menos um campo no critério de agrupamento."),
    ({'agrupamento': " , "}, "Informe ao menos um campo no critério de agrupamento."),
    ({'agrupamento': "valor"}, "Campo de agrupamento desconhecido: valor."),
    ({'agrupamento': None}, "Informe ao menos um campo no critério de agrupamento."),
    ({'colunas': "[]"}, "Informe ao menos uma coluna no layout da remessa."),
    ({'colunas': ""}, "Informe ao menos uma coluna no layout da remessa."),
    ({'colunas': "{"}, "As colunas do layout devem ser uma lista JSON de objetos."),
    ({'colunas': "{}"}, "As colunas do layout devem ser uma lista JSON de objetos."),
    ({'colunas': "[1]"}, "As colunas do layout devem ser uma lista JSON de objetos."),
    ({'colunas': json.dumps([{'titulo': 'a', 'conteudo': 'x'}] * 51)}, "O layout aceita no máximo 50 colunas."),
    ({'colunas': _coluna(titulo="")}, "O título da coluna 1 deve ter de 1 a 60 caracteres."),
    ({'colunas': _coluna(titulo="t" * 61)}, "O título da coluna 1 deve ter de 1 a 60 caracteres."),
    ({'colunas': _coluna(tipo="X")}, 'O tipo da coluna "Doc" deve ser T (texto) ou N (número).'),
    ({'colunas': _coluna(conteudo="")}, 'Informe o conteúdo da coluna "Doc" (até 2000 caracteres).'),
    ({'colunas': _coluna(conteudo="x" * 2001)}, 'Informe o conteúdo da coluna "Doc" (até 2000 caracteres).'),
    ({'colunas': _coluna(conteudo=5)}, 'Informe o conteúdo da coluna "Doc" (até 2000 caracteres).'),
    ({'colunas': _coluna(conteudo="{nada}")}, "Campo desconhecido no layout: nada."),
    ({'colunas': _coluna(conteudo="{documento.__class__}")},
     'O conteúdo da coluna "Doc" só pode usar campos simples, como {documento}.'),
    ({'colunas': _coluna(conteudo="{documento[0]}")},
     'O conteúdo da coluna "Doc" só pode usar campos simples, como {documento}.'),
    ({'colunas': _coluna(conteudo="{documento!r}")},
     'O conteúdo da coluna "Doc" só pode usar campos simples, como {documento}.'),
    ({'colunas': _coluna(conteudo="{documento:>9}")},
     'O conteúdo da coluna "Doc" só pode usar campos simples, como {documento}.'),
    ({'colunas': _coluna(conteudo="{}")}, 'O conteúdo da coluna "Doc" só pode usar campos simples, como {documento}.'),
    ({'colunas': _coluna(conteudo="{0}")}, 'O conteúdo da coluna "Doc" só pode usar campos simples, como {documento}.'),
    ({'colunas': _coluna(conteudo="a { b")},
     'O conteúdo da coluna "Doc" tem chave sem par: use {{ e }} para chave literal.'),
    ({'colunas': _coluna(conteudo="a } b")},
     'O conteúdo da coluna "Doc" tem chave sem par: use {{ e }} para chave literal.'),
    ({'colunas': _coluna(tipo='N', conteudo="{documento}")},
     'A coluna numérica "Doc" deve conter só o campo {valor} ou {quantidade}.'),
    ({'colunas': _coluna(tipo='N', conteudo="R$ {valor}")},
     'A coluna numérica "Doc" deve conter só o campo {valor} ou {quantidade}.'),
    ({'colunas': _coluna(tipo='N', conteudo="{valor}{valor}")},
     'A coluna numérica "Doc" deve conter só o campo {valor} ou {quantidade}.'),
    ({'colunas': _coluna(tipo='N', conteudo="{valor}", conteudo_agrupado="{documentos}")},
     'A coluna numérica "Doc" deve conter só o campo {valor} ou {quantidade}.'),
    ({'colunas': _coluna(conteudo_agrupado="{credor}")},
     'No modo agrupado, a coluna "Doc" usa o campo credor, que não faz parte do critério de agrupamento.'),
    ({'colunas': _coluna(conteudo_agrupado="")},
     'No modo agrupado, a coluna "Doc" usa o campo documento, que não faz parte do critério de agrupamento.'),
    ({'colunas': _coluna(tamanho="0")},
     'O tamanho máximo da coluna "Doc" deve ser um número inteiro de 1 a 5000.'),
    ({'colunas': _coluna(tamanho="5001")},
     'O tamanho máximo da coluna "Doc" deve ser um número inteiro de 1 a 5000.'),
    ({'colunas': _coluna(tamanho="1.5")},
     'O tamanho máximo da coluna "Doc" deve ser um número inteiro de 1 a 5000.'),
    ({'colunas': _coluna(tamanho=True)},
     'O tamanho máximo da coluna "Doc" deve ser um número inteiro de 1 a 5000.'),
])
def test_layout_recusa(mudancas, mensagem):
    """R69: cada recusa com a mensagem."""
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        _validar(**mudancas)
    assert exc.value.mensagem == mensagem


def test_layout_normalizado():
    """R69: padrões e normalização."""
    layout = _validar(nom_layout="  Meu  ", nom_aba="", cod_modo_padrao="", agrupamento="orgao, fonte, orgao",
                      colunas=[{'titulo': ' Doc ', 'conteudo': '{orgao}{{x}}', 'conteudo_agrupado': '',
                                'tamanho': ' 12 '},
                               {'titulo': 'V', 'tipo': 'N', 'conteudo': '{valor}', 'conteudo_agrupado': '{quantidade}'}])
    assert layout == {'nom_layout': "Meu", 'nom_aba': "Remessa", 'ind_cabecalho': 'S', 'cod_modo_padrao': 'I',
                      'agrupamento': ['orgao', 'fonte'],
                      'colunas': [{'titulo': 'Doc', 'tipo': 'T', 'conteudo': '{orgao}{{x}}', 'conteudo_agrupado': None,
                                   'tamanho': 12},
                                  {'titulo': 'V', 'tipo': 'N', 'conteudo': '{valor}',
                                   'conteudo_agrupado': '{quantidade}', 'tamanho': None}]}
    assert _validar(ind_cabecalho='N')['ind_cabecalho'] == 'N'
    assert _validar(ind_cabecalho=False)['ind_cabecalho'] == 'N'
    assert _validar(ind_cabecalho='S')['ind_cabecalho'] == 'S'
    assert _validar(cod_modo_padrao='A', agrupamento=['orgao', ' '])['agrupamento'] == ['orgao']


def test_renderizar_e_limite():
    from fluxocaixa.services import remessa_layout as rl

    valores = {'lote': '7', 'documento': 'NE1', 'descricao_item': 'Material de consumo', 'nome_credor': 'Fulano',
               'finalidade': 'Pagar'}
    assert rl.renderizar("L{lote}-{documento}{{x}}{credor}", valores) == "L7-NE1{x}"
    assert rl.renderizar_limitado("{documento}", valores, None) == ("NE1", False)
    assert rl.renderizar_limitado("{documento}", valores, 3) == ("NE1", False)
    # passa do tamanho: o descritivo é encurtado primeiro
    assert rl.renderizar_limitado("{documento} {descricao_item}", valores, 10) == ("NE1 Materi", False)
    assert rl.renderizar_limitado("{descricao_item}/{nome_credor}", valores, 5) == ("/Fula", False)
    assert rl.renderizar_limitado("{nome_credor}{finalidade}", valores, 3) == ("Pag", False)
    # sem descritivo que baste: corta e marca
    assert rl.renderizar_limitado("Documento {documento}", valores, 5) == ("Docum", True)
    assert rl.renderizar_limitado("{documento}{descricao_item}", valores, 2) == ("NE", True)
    assert rl.campos("a{lote}b{documento}") == ['lote', 'documento']


# ------------------------------------------------------------------ aprovação


def test_aprovacao_sem_layout_nao_gera_remessa(ilha):
    """R70: sem layout ativo, aprova sem remessa."""
    from fluxocaixa.models import LoteDocumento
    from fluxocaixa.services import remessa_service
    from fluxocaixa.services.validacao import RegraNegocioError

    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    assert _linhas(seq) == []
    assert remessa_service.do_lote(_db().session.get(LoteDocumento, seq)) is None
    with pytest.raises(RegraNegocioError) as exc:
        remessa_service.baixar(seq, 'I')
    assert exc.value.mensagem == "Este lote foi aprovado sem layout de remessa ativo e não tem arquivo de remessa."


def test_aprovacao_grava_linha_por_documento_fonte_e_classe(ilha):
    """R70: documento × (fonte, classe de prioridade); negativo abatido; soma = documento."""
    _layout()
    _posicao(_linha(documento="NE1", valor="60", fonte="500", dsc_item="primeiro", nom_credor="Credor A"),
             _linha(documento="NE1", valor="15", fonte="500", natureza="33903000", dsc_item="segundo"),
             _linha(documento="NE1", valor="40", fonte="501"),
             _linha(documento="NE1", valor="5", fonte="500", natureza="33903600", cod_classe_prioridade="P2"),
             _linha(documento="NE1", valor="-15", fonte="502"))
    seq = _lote((ORGAO, "NE1"))
    linhas = _linhas(seq)
    assert [(json.loads(l.json_campos)['fonte'], json.loads(l.json_campos)['classe_prioridade'], l.val_linha,
             l.cod_situacao, l.num_ordem) for l in linhas] == [
        ("500", "", Decimal("60.00"), 'G', 1), ("500", "P2", Decimal("5.00"), 'G', 2),
        ("501", "", Decimal("40.00"), 'G', 3)]
    assert sum(l.val_linha for l in linhas) == Decimal("105.00")
    primeira = json.loads(linhas[0].json_campos)
    # primeiro item do grupo na ordem da fila (fonte, natureza…): 3.3.90.30 antes de 3.3.90.39;
    # 75,00 da fonte 500 menos os 15,00 negativos da fonte 502 (abatidos do maior)
    assert (primeira['descricao_item'], primeira['nome_credor'], primeira['valor']) == ("segundo", "", "60.00")
    assert json.loads(linhas[0].json_celulas)[3] == ['N', '60.00']
    assert len(linhas[0].remessa.txt_hash) == 64
    assert [p.val_parte for p in linhas[0].itens] == [Decimal("60.00")]


def test_download_reproduz_o_gravado_e_marca_baixado(ilha, relogio_fixo):
    """R71: o arquivo vem do gravado (a fila mudou depois) e as linhas ficam baixadas."""
    _layout()
    _posicao(_linha(documento="NE1", valor="100", dsc_item="papel", nom_credor="=1+1"))
    seq = _lote((ORGAO, "NE1"))
    relogio_fixo(datetime(2109, 3, 26, 12, tzinfo=timezone.utc))
    _posicao(_linha(documento="NE1", valor="999", dsc_item="outro"), dia=date(2109, 3, 26))
    arquivo, ws = _baixar(seq)
    assert arquivo.aviso is None and ws.title == "Remessa"
    assert _tabela(ws) == [["Lote", "Doc", "Fonte", "Valor", "Obs", "Credor"],
                           [str(seq), "Doc NE1", "500", 100, f"Item papel do lote {seq}", "=1+1"]]
    assert ws.cell(2, 6).quotePrefix and ws.cell(2, 6).data_type == "s" and ws.cell(2, 1).number_format == "@"
    assert ws.cell(2, 4).number_format == "0.00" and ws.cell(1, 1).font.bold
    linhas = _linhas(seq)
    assert [l.cod_situacao for l in linhas] == ['X'] and linhas[0].dat_exportacao is not None
    assert linhas[0].cod_pessoa_exportacao == 1
    _, ws = _baixar(seq)
    assert _tabela(ws)[1][3] == 100 and [l.cod_situacao for l in _linhas(seq)] == ['X']


def test_layout_sem_cabecalho_e_alteracao_nao_muda_lote_aprovado(ilha):
    """R69/R70: o retrato é o da aprovação; mudar o layout não altera o lote."""
    _layout(cabecalho='N', aba="Minha aba")
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    _layout(colunas=[{'titulo': 'Outro', 'tipo': 'T', 'conteudo': 'X {documento}', 'conteudo_agrupado': '{documentos}'}])
    _, ws = _baixar(seq)
    assert ws.title == "Minha aba" and _tabela(ws)[0][:2] == [str(seq), "Doc NE1"]


def test_hash_que_nao_confere_recusa_sem_mudar_nada(ilha):
    """R71: conteúdo adulterado → recusa; nada fica baixado."""
    from fluxocaixa.services.validacao import RegraNegocioError

    _layout()
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    linha = _linhas(seq)[0]
    linha.json_celulas = linha.json_celulas.replace("NE1", "NE9")
    _db().session.commit()
    with pytest.raises(RegraNegocioError) as exc:
        _baixar(seq)
    assert exc.value.mensagem == (f"O conteúdo gravado da remessa do lote {seq} não confere com o registro da "
                                  f"geração. O arquivo não foi gerado.")
    assert [l.cod_situacao for l in _linhas(seq)] == ['G']


def test_recusas_do_download(ilha):
    """R71: modo inválido; lote não liberado; lote inexistente."""
    from fluxocaixa.services.validacao import RegraNegocioError

    _layout()
    _posicao(_linha(), _linha(documento="NE2"))
    pendente = _lote((ORGAO, "NE2"), aprovar=False)
    for seq, modo, mensagem in ((pendente, 'X', "O modo da remessa deve ser I (individual) ou A (agrupado)."),
                                (pendente, None, "O modo da remessa deve ser I (individual) ou A (agrupado)."),
                                (pendente, 'I', "O arquivo de remessa só existe para lotes liberados."),
                                (999999999, 'I', "Lote de liberação 999999999 não encontrado.")):
        with pytest.raises(RegraNegocioError) as exc:
            _baixar(seq, modo)
        assert exc.value.mensagem == mensagem


# ------------------------------------------------------------------ agrupado e troca


def test_agrupado_soma_e_lista_documentos_e_herda_baixado(ilha):
    """R72: um grupo por órgão e fonte; nova versão herda "arquivo baixado" e avisa."""
    from fluxocaixa.models import LoteDocumento
    from fluxocaixa.services import remessa_service

    _layout()
    _posicao(_linha(documento="NE2", valor="20"), _linha(documento="NE1", valor="10"),
             _linha(documento="NE3", valor="5", fonte="501"), _linha(orgao=ORGAO2, documento="NE1", valor="7"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"), (ORGAO, "NE3"), (ORGAO2, "NE1"))
    _baixar(seq)
    arquivo, ws = _baixar(seq, 'A')
    assert arquivo.aviso == ("O arquivo deste lote já foi baixado no modo individual. Carregue no sistema contábil só "
                             "o arquivo novo: os dois juntos liberariam os documentos duas vezes.")
    assert _tabela(ws)[1:] == [[str(seq), "Docs NE1, NE2", "500", 30, f"Lote {seq}", "2 doc(s)"],
                               [str(seq), "Docs NE3", "501", 5, f"Lote {seq}", "1 doc(s)"],
                               [str(seq), "Docs NE1", "500", 7, f"Lote {seq}", "1 doc(s)"]]
    linhas = _linhas(seq)
    assert [l.num_ordem for l in linhas] == [5, 6, 7] and {l.cod_situacao for l in linhas} == {'X'}
    assert [len(l.itens) for l in linhas] == [2, 1, 1]
    detalhe = remessa_service.do_lote(_db().session.get(LoteDocumento, seq))
    assert (detalhe.versao, detalhe.modo, detalhe.nome_modo, detalhe.baixado) == (2, 'A', 'agrupado', True)
    assert detalhe.aviso.startswith("O arquivo deste lote já foi baixado no modo individual.")
    assert [l.documentos for l in detalhe.linhas] == ["NE1, NE2", "NE3", "NE1"]
    # volta ao individual: cópia da aprovação, ordens novas, sem aviso de outra coisa que o agrupado
    arquivo, ws = _baixar(seq, 'I')
    assert arquivo.aviso.endswith("liberariam os documentos duas vezes.") and "agrupado" in arquivo.aviso
    assert [l.num_ordem for l in _linhas(seq)] == [8, 9, 10, 11] and len(_tabela(ws)) == 5


def test_agrupado_sem_baixar_antes_nao_avisa(ilha):
    _layout()
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    arquivo, _ws = _baixar(seq, 'A')
    assert arquivo.aviso is None
    from fluxocaixa.models import RemessaLote

    versoes = RemessaLote.query.filter_by(seq_lote_documento=seq).order_by(RemessaLote.num_versao).all()
    assert [(v.num_versao, v.ind_status, v.cod_modo) for v in versoes] == [(1, 'I', 'I'), (2, 'A', 'A')]
    assert [l.cod_situacao for l in versoes[0].linhas] == ['G']


def test_lista_de_documentos_que_estoura_divide_o_grupo(ilha):
    """R72: a coluna com {documentos} de tamanho 30 divide o grupo sem cortar."""
    _layout()
    docs = [f"DOCUMENTO{n:02d}" for n in range(1, 6)]
    _posicao(*[_linha(documento=d, valor="1") for d in docs])
    seq = _lote(*[(ORGAO, d) for d in docs])
    _, ws = _baixar(seq, 'A')
    assert [l[1] for l in _tabela(ws)[1:]] == ["Docs DOCUMENTO01, DOCUMENTO02", "Docs DOCUMENTO03, DOCUMENTO04",
                                               "Docs DOCUMENTO05"]
    assert [l[3] for l in _tabela(ws)[1:]] == [2, 2, 1]
    assert {l.ind_truncada for l in _linhas(seq)} == {'N'}


def test_truncamento_marca_a_linha(ilha):
    """R70: descritivo encurtado sem marcar; texto fixo longo corta e marca."""
    from fluxocaixa.models import LoteDocumento
    from fluxocaixa.services import remessa_service

    _layout()
    _posicao(_linha(documento="NE1", dsc_item="material de escritorio"),
             _linha(documento="NUMERO-MUITO-LONGO-DO-DOCUMENTO", valor="3"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NUMERO-MUITO-LONGO-DO-DOCUMENTO"))
    linhas = _linhas(seq)
    obs = json.loads(linhas[0].json_celulas)[4][1]
    assert len(obs) == 25 and obs.startswith("Item material") and obs.endswith(f" do lote {seq}")
    assert [l.ind_truncada for l in linhas] == ['N', 'S']
    assert json.loads(linhas[1].json_celulas)[1][1] == "Doc NUMERO-MUITO-LONGO-DO-DOCU"
    assert remessa_service.do_lote(_db().session.get(LoteDocumento, seq)).truncadas == 1


def test_troca_recusada_com_confirmada_ou_expirada(ilha):
    """R72: C e E bloqueiam a troca de modo (estados da 47c)."""
    from fluxocaixa.services.validacao import ConflitoError

    _layout()
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    linha = _linhas(seq)[0]
    for situacao, mensagem in (('C', "A remessa deste lote já foi confirmada no sistema contábil no modo individual; "
                                     "gerar no outro modo liberaria os documentos duas vezes."),
                               ('E', "Este lote tem remessa expirada (os documentos voltaram à fila com aviso); o "
                                     "modo da remessa não pode ser trocado.")):
        linha.cod_situacao = situacao
        _db().session.commit()
        with pytest.raises(ConflitoError) as exc:
            _baixar(seq, 'A')
        assert exc.value.mensagem == mensagem
        linha = _linhas(seq)[0]
    _baixar(seq, 'I')   # no mesmo modo, baixa


# ------------------------------------------------------------------ anulação


def test_anular_documento_refaz_agrupado_e_marca_individual(ilha):
    """R73: NE2 anulado sai do agrupado; a linha individual dele fica anulada."""
    from fluxocaixa.models import RemessaLote
    from fluxocaixa.services import lote_documento_service as s

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    _baixar(seq, 'A')
    s.anular_documento(seq, ORGAO, "NE2", "Anulação de teste da remessa")
    _, ws = _baixar(seq, 'A')
    assert [(l[1], l[3]) for l in _tabela(ws)[1:]] == [("Docs NE1", 10)]
    versoes = RemessaLote.query.filter_by(seq_lote_documento=seq).order_by(RemessaLote.num_versao).all()
    assert [(v.num_versao, v.cod_modo, v.ind_status) for v in versoes] == [(1, 'I', 'I'), (2, 'A', 'I'), (3, 'A', 'A')]
    assert [l.cod_situacao for l in versoes[0].linhas] == ['G', 'A']
    assert [l.cod_situacao for l in versoes[2].linhas] == ['X']
    _, ws = _baixar(seq, 'I')
    assert [l[1] for l in _tabela(ws)[1:]] == ["Doc NE1", "Doc NE2"]
    assert [l.cod_situacao for l in _linhas(seq)] == ['X', 'A']


def test_anular_no_individual_nao_cria_versao(ilha):
    from fluxocaixa.models import RemessaLote
    from fluxocaixa.services import lote_documento_service as s

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    s.anular_documento(seq, ORGAO, "NE1", "Anulação de teste da remessa")
    assert RemessaLote.query.filter_by(seq_lote_documento=seq).count() == 1
    assert [l.cod_situacao for l in _linhas(seq)] == ['A', 'G']


def test_anular_lote_inteiro_anula_todas_as_linhas(ilha):
    """R73: lote anulado → linhas anuladas e download recusado."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    _baixar(seq, 'A')
    s.anular(seq, "Anulação do lote de teste da remessa")
    assert {l.cod_situacao for l in _linhas(seq, ativa=False)} == {'A'}
    with pytest.raises(RegraNegocioError) as exc:
        _baixar(seq)
    assert exc.value.mensagem == "O arquivo de remessa só existe para lotes liberados."


def test_ao_anular_sem_remessa_e_situacao_derivada(ilha):
    from types import SimpleNamespace

    from fluxocaixa.services import remessa_service

    remessa_service.ao_anular(SimpleNamespace(seq_lote_documento=-1))
    linha = lambda situacao, *itens: SimpleNamespace(cod_situacao=situacao, itens=[  # noqa: E731
        SimpleNamespace(seq_lote_documento_item=i) for i in itens])
    assert remessa_service.situacao_por_documento([
        linha('E', 1), linha('X', 1), linha('A', 2), linha('C', 3), linha('A', 3), linha('X', 4), linha('C', 4),
        linha('G', 5), linha('X', 5), linha('A', 6), linha('G', 6)]) == {1: 'E', 2: 'A', 3: 'C', 4: 'X', 5: 'G',
                                                                       6: 'G'}


def test_documento_sozinho_no_grupo_anulado_sai_do_agrupado(ilha):
    """R73 (revisão A1): NE2 sozinho na fonte 501, anulado → o agrupado é refeito sem ele e avisa."""
    from fluxocaixa.models import LoteDocumento
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import remessa_service

    _layout()
    _posicao(_linha(documento="NE1", valor="10"), _linha(documento="NE2", valor="20", fonte="501"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    _baixar(seq, 'A')
    s.anular_documento(seq, ORGAO, "NE2", "Anulação de teste da remessa")
    detalhe = remessa_service.do_lote(_db().session.get(LoteDocumento, seq))
    assert detalhe.versao == 3 and detalhe.aviso == remessa_service.MSG_REFEITA
    _, ws = _baixar(seq, 'A')
    assert [(l[1], l[3]) for l in _tabela(ws)[1:]] == [("Docs NE1", 10)]


def test_linhas_da_remessa_batem_com_as_liberacoes_por_fonte(ilha):
    """R70 (revisão M1): com negativo, a remessa de cada fonte é o que a fonte liberou."""
    from fluxocaixa.models import AutorizacaoDesembolso

    _layout()
    _posicao(_linha(valor="50", fonte="500", natureza="33903000", cod_classe_prioridade="P1"),
             _linha(valor="50", fonte="500", natureza="33903600", cod_classe_prioridade="P2"),
             _linha(valor="60", fonte="501"),
             _linha(valor="-20", fonte="502"))
    seq = _lote((ORGAO, "NE1"))
    remessa: dict = {}
    for l in _linhas(seq):
        fonte = json.loads(l.json_campos)['fonte']
        remessa[fonte] = remessa.get(fonte, Decimal(0)) + l.val_linha
    liberado: dict = {}
    for lib in AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.cod_orgao == ORGAO, AutorizacaoDesembolso.cod_situacao == 'C'):
        from fluxocaixa.models import FonteRecurso

        codigo = _db().session.get(FonteRecurso, lib.seq_fonte_recurso)
        liberado[codigo] = liberado.get(codigo, Decimal(0)) + lib.val_liberacao
    assert sorted(remessa.values()) == sorted(liberado.values())
    assert sum(remessa.values()) == Decimal("140.00")


def test_fonte_que_liberou_mais_que_as_classes(ilha):
    """R70 (revisão M1): o negativo de rubrica da fonte 500 é abatido da 501
    (maior); a diferença da fonte 500 vai para a maior classe dela."""
    from fluxocaixa.services.remessa_service import _por_fonte_e_classe
    from types import SimpleNamespace as N

    linhas = [N(cod_fonte="500", cod_classe_prioridade="P1", val_documento="50"),
              N(cod_fonte="500", cod_classe_prioridade="P1", val_documento="-20"),
              N(cod_fonte="501", cod_classe_prioridade=None, val_documento="100")]
    grupos = {("500", 1): Decimal("50"), ("501", 1): Decimal("80")}
    assert _por_fonte_e_classe(grupos, linhas) == {("500", "P1"): Decimal("50"), ("501", ""): Decimal("80")}
    linhas = [N(cod_fonte="500", cod_classe_prioridade="P1", val_documento="-5")]
    assert _por_fonte_e_classe({("500", 1): Decimal("7")}, linhas) == {("500", "P1"): Decimal("7")}
    assert _por_fonte_e_classe({("500", 1): Decimal("7")}, []) == {("500", ""): Decimal("7")}
    linhas = [N(cod_fonte="500", cod_classe_prioridade="P1", val_documento="30"),
              N(cod_fonte="500", cod_classe_prioridade="P2", val_documento="20")]
    assert _por_fonte_e_classe({("500", 1): Decimal("40")}, linhas) == {("500", "P1"): Decimal("20"),
                                                                         ("500", "P2"): Decimal("20")}


def test_agrupado_sem_orgao_no_criterio_distingue_os_orgaos(ilha):
    """R72 (revisão M2): mesmo número em órgãos diferentes são dois documentos."""
    _layout(agrupamento="fonte")
    _posicao(_linha(documento="NE1", valor="10"), _linha(orgao=ORGAO2, documento="NE1", valor="7"))
    seq = _lote((ORGAO, "NE1"), (ORGAO2, "NE1"))
    _, ws = _baixar(seq, 'A')
    assert _tabela(ws)[1][1] == f"Docs {ORGAO}/NE1, {ORGAO2}/NE1" and _tabela(ws)[1][5] == "2 doc(s)"


def test_lista_sem_tamanho_respeita_o_limite_da_celula(ilha, monkeypatch):
    """R72 (revisão M4): sem tamanho, o teto é o da célula do XLSX."""
    from fluxocaixa.services import remessa_layout

    monkeypatch.setattr(remessa_layout, 'LIMITE_CELULA', 20)
    _layout(colunas=[{'titulo': 'Docs', 'tipo': 'T', 'conteudo': '{documento}', 'conteudo_agrupado': '{documentos}'},
                     {'titulo': 'Texto', 'tipo': 'T', 'conteudo': 'x' * 30}])
    _posicao(*[_linha(documento=f"DOC{n}", valor="1") for n in range(1, 5)])
    seq = _lote(*[(ORGAO, f"DOC{n}") for n in range(1, 5)])
    _, ws = _baixar(seq, 'A')
    assert [l[0] for l in _tabela(ws)[1:]] == ["DOC1, DOC2, DOC3", "DOC4"]
    assert {l.ind_truncada for l in _linhas(seq)} == {'S'}


def test_base_adulterada_nao_gera_agrupado(ilha):
    """R71 (revisão B1): a versão 1 tem o hash conferido antes de reagrupar."""
    from fluxocaixa.services.validacao import RegraNegocioError

    _layout()
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    linha = _linhas(seq)[0]
    linha.json_celulas = linha.json_celulas.replace("NE1", "NE9")
    _db().session.commit()
    with pytest.raises(RegraNegocioError) as exc:
        _baixar(seq, 'A')
    assert "não confere com o registro da geração" in exc.value.mensagem


def test_heranca_de_baixado_guarda_o_primeiro_download(ilha, relogio_fixo):
    """R72 (revisão B5): a nova versão herda quem e quando do primeiro download."""
    _layout()
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    _baixar(seq, 'I')
    primeiro = _linhas(seq)[0].dat_exportacao
    relogio_fixo(datetime(2109, 3, 21, 9, tzinfo=timezone.utc))
    _baixar(seq, 'A')
    assert _linhas(seq)[0].dat_exportacao == primeiro


# ------------------------------------------------------------------ layout gravado


def test_gravar_e_inativar_layout(ilha):
    """R69: um ativo por vez; inativar; inativar sem ativo recusa."""
    from fluxocaixa.models import LayoutRemessa
    from fluxocaixa.services import remessa_service
    from fluxocaixa.services.validacao import RegraNegocioError

    primeiro = _layout()
    segundo = _layout(modo='A')
    _db().session.expire_all()
    assert _db().session.get(LayoutRemessa, primeiro.seq_layout_remessa).ind_status == 'I'
    assert remessa_service.layout_ativo().seq_layout_remessa == segundo.seq_layout_remessa
    assert remessa_service.retrato(segundo)['cod_modo_padrao'] == 'A'
    remessa_service.inativar_layout()
    assert remessa_service.layout_ativo() is None
    with pytest.raises(RegraNegocioError) as exc:
        remessa_service.inativar_layout()
    assert exc.value.mensagem == "Nenhum layout de remessa ativo."


# ------------------------------------------------------------------ rotas e telas


def test_rotas_da_remessa_e_do_layout(ilha, client):
    _posicao(_linha())
    tela = client.get('/programacao-financeira/layout-remessa').text
    assert 'data-testid="sem-layout"' in tela and '{documentos}' in tela
    r = client.post('/programacao-financeira/layout-remessa', data={
        'nom_layout': 'AL47R tela', 'nom_aba': 'Remessa', 'cod_modo_padrao': 'I', 'agrupamento': 'orgao',
        'colunas': '[{"titulo": "Doc", "conteudo": "{nada}"}]', 'ind_cabecalho': 'S'}, follow_redirects=False)
    assert r.status_code == 400 and 'Campo desconhecido no layout: nada.' in r.text and '{nada}' in r.text
    r = client.post('/programacao-financeira/layout-remessa', data={
        'nom_layout': 'AL47R tela', 'nom_aba': 'Remessa', 'cod_modo_padrao': 'A', 'agrupamento': 'orgao',
        'colunas': json.dumps(COLUNAS[:1] + [{'titulo': 'V', 'tipo': 'N', 'conteudo': '{valor}'}])},
        follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/layout-remessa')
    tela = client.get('/programacao-financeira/layout-remessa').text
    assert 'data-testid="layout-ativo-nome">AL47R tela' in tela
    seq = _lote((ORGAO, "NE1"))
    detalhe = client.get(f'/programacao-financeira/lotes/{seq}').text
    assert 'data-testid="remessa-lote"' in detalhe and 'value="A" selected' in detalhe
    r = client.post(f'/programacao-financeira/lotes/{seq}/remessa', data={'modo': 'I'})
    assert r.status_code == 200
    assert r.headers['content-disposition'] == f'attachment; filename="lote-{seq}-remessa.xlsx"'
    assert r.headers['cache-control'] == "no-store"
    from fluxocaixa.services.lote_documento_service import registrar

    _posicao(_linha(documento="NE2"))
    outro = registrar(json.dumps([{'orgao': ORGAO, 'documento': 'NE2'}]), "Remessa rota").seq_lote_documento
    r = client.post(f'/programacao-financeira/lotes/{outro}/aprovar', follow_redirects=False)
    assert r.status_code == 303
    pagina = client.get(f'/programacao-financeira/lotes/{outro}').text
    assert f"Lote {outro} aprovado — remessa gerada, arquivo disponível para download." in pagina
    detalhe = client.get(f'/programacao-financeira/lotes/{seq}').text
    assert 'arquivo baixado' in detalhe and 'data-testid="aviso-ja-baixado"' in detalhe
    r = client.post(f'/programacao-financeira/lotes/{seq}/remessa', data={'modo': 'Z'}, headers=_HTML,
                    follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, f'/programacao-financeira/lotes/{seq}')
    r = client.post('/programacao-financeira/lotes/abc/remessa', data={'modo': 'I'}, headers=_HTML,
                    follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/lotes')
    r = client.post('/programacao-financeira/layout-remessa/inativar', follow_redirects=False)
    assert r.status_code == 303
    r = client.post('/programacao-financeira/layout-remessa/inativar', headers=_HTML, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/layout-remessa')


def test_detalhe_sem_remessa_avisa(ilha, client):
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    assert 'data-testid="sem-remessa"' in client.get(f'/programacao-financeira/lotes/{seq}').text
    _posicao(_linha(documento="NE2"))
    pendente_seq = _lote((ORGAO, "NE2"), aprovar=False)
    pagina = client.get(f'/programacao-financeira/lotes/{pendente_seq}').text
    assert 'data-testid="sem-remessa"' not in pagina and 'data-testid="remessa-lote"' not in pagina


def test_matriz_de_perfis_da_remessa():
    """controle-acesso R24."""
    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS

    assert "remessa_lote.exportar" in MATRIZ_PERFIS["OPERADOR"]
    assert "layout_remessa.manter" not in MATRIZ_PERFIS["OPERADOR"]
    assert "layout_remessa.consultar" in MATRIZ_PERFIS["CONSULTA"]
    assert "remessa_lote.exportar" not in MATRIZ_PERFIS["CONSULTA"]
    assert {"remessa_lote.exportar", "layout_remessa.manter", "layout_remessa.consultar"} <= MATRIZ_PERFIS[
        "GESTOR_FINANCEIRO"]


@pytest.mark.parametrize("metodo, rota", [
    ("post", "/programacao-financeira/lotes/1/remessa"),
    ("get", "/programacao-financeira/layout-remessa"),
    ("post", "/programacao-financeira/layout-remessa"),
    ("post", "/programacao-financeira/layout-remessa/inativar"),
])
def test_rotas_exigem_permissao(ilha, app, metodo, rota):
    """R24: 403 sem as permissões da remessa."""
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL47R_SEM"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL47R", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        p = Permissao.query.filter_by(cod_permissao="dashboard.exibir").one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        assert getattr(tc, metodo)(rota).status_code == 403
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
