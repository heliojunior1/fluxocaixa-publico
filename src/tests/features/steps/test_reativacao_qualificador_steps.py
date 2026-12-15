"""Steps BDD — reativação de qualificador (cadastros-nucleo R39).

Change: reativar-qualificador. Ilha 2187, ramos 1.987 e 8.987, sistemas
SIS87/SIS87B, termo "Termo BDD87", fonte "Fonte BDD87".
"""
from datetime import date, datetime
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../cadastros-nucleo/reativacao_qualificador.feature")

ANO = 2187
SISTEMAS = ("SIS87", "SIS87B")
TERMO = "Termo BDD87"
FONTE = "Fonte BDD87"


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        EtlStaging, ClassificacaoRodada, FonteExtracao, InativacaoQualificador, RegraClassificacao,
        Movimento, Classificacao, Qualificador, TermoRegra,
    )
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter_by(num_ano_exercicio=ANO).all()
    seqs = [q.seq_qualificador for q in quals]
    for m in Classificacao.query.filter_by(num_ano_exercicio=ANO).all():
        ClassificacaoRodada.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        sessao.delete(m)
    sessao.flush()
    if seqs:
        InativacaoQualificador.query.filter(
            InativacaoQualificador.seq_qualificador.in_(seqs)).delete(synchronize_session=False)
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    for fonte in FonteExtracao.query.filter_by(nom_fonte=FONTE).all():
        EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    TermoRegra.query.filter_by(nom_termo=TERMO).delete()
    ExercicioHistorico.query.filter_by(num_ano_exercicio=ANO).delete()
    Exercicio.query.filter_by(num_ano_exercicio=ANO).delete()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _rubrica(codigo, ano=ANO):
    from fluxocaixa.models import Qualificador

    _db().session.expire_all()
    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ano).order_by(
        Qualificador.seq_qualificador).first()
    if q is None:
        pai = _rubrica(codigo.rsplit(".", 1)[0], ano) if codigo.count(".") > 1 else None
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BDD87 {codigo}",
                         num_ano_exercicio=ano, ind_status='A',
                         cod_qualificador_pai=pai.seq_qualificador if pai else None)
        _db().session.add(q)
        _db().session.flush()
        # SQLite reaproveita seq de qualificador apagado: registro órfão de
        # outro teste não pode virar "deste" qualificador
        from fluxocaixa.models import InativacaoQualificador

        InativacaoQualificador.query.filter_by(seq_qualificador=q.seq_qualificador).delete()
        _db().session.commit()
    return q


def _sistema(sigla):
    from ..conftest_extracao import garantir_sistema_origem
    from .conftest_regra import sistema_por_sigla

    garantir_sistema_origem(sigla)
    return sistema_por_sigla(sigla)


def _mapear(sigla, codigo, regra):
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from .conftest_regra import garantir_termos_padrao

    garantir_termos_padrao()
    return criar_mapeamento(num_ano_exercicio=ANO,
                            seq_sistema_origem=_sistema(sigla).seq_sistema_origem,
                            dsc_mapeamento=f"BDD87 {sigla}",
                            itens=[{"seq_qualificador": _rubrica(codigo).seq_qualificador,
                                    "txt_regra": regra}])


def _lancar(codigo, origem="Manual"):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=date(ANO, 5, 10), seq_qualificador=_rubrica(codigo).seq_qualificador,
        val_lancamento=Decimal("10.00"), cod_tipo_lancamento=TIPO_CREDITO,
        cod_origem_lancamento=resolver_origem(origem).cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


def _itens(codigo):
    from fluxocaixa.models import RegraClassificacao

    _db().session.expire_all()
    return RegraClassificacao.query.filter_by(
        seq_qualificador=_rubrica(codigo).seq_qualificador).order_by(
        RegraClassificacao.seq_item_mapeamento).all()


# --- Dado ---------------------------------------------------------------------

@given(parsers.parse('o qualificador "{codigo}" com um item válido, um item cuja regra vai '
                     'deixar de valer e 1 lançamento manual'))
def qualificador_completo(codigo):
    from fluxocaixa.services.termo_regra_service import criar_termo

    criar_termo(TERMO, "ATRIBUTO", "termo87", "TEXTO")
    _mapear(SISTEMAS[0], codigo, "Natureza = '87'")
    _mapear(SISTEMAS[1], codigo, f"{TERMO} = '87'")
    _lancar(codigo)


@given(parsers.parse('o qualificador "{codigo}" inativado'))
def inativado(codigo):
    from fluxocaixa.services.qualificador_service import delete_qualificador

    delete_qualificador(_rubrica(codigo).seq_qualificador, confirmado=True)


@given("a regra do segundo item deixou de ser válida")
def regra_invalida():
    from fluxocaixa.models import TermoRegra
    from fluxocaixa.services.termo_regra_service import inativar_termo

    inativar_termo(TermoRegra.query.filter_by(nom_termo=TERMO).one().seq_termo_regra)


@given(parsers.parse('a raiz "{codigo}" inativada'))
def raiz_inativada(codigo):
    from fluxocaixa.services.qualificador_service import delete_qualificador

    delete_qualificador(_rubrica(codigo).seq_qualificador)


@given(parsers.parse('o qualificador "{codigo}" já reativado'))
def ja_reativado(codigo):
    from fluxocaixa.services.qualificador_service import reativar_qualificador

    reativar_qualificador(_rubrica(codigo).seq_qualificador, confirmado=True)


@given(parsers.parse('o pai "{codigo}" inativado'))
def pai_inativado(codigo):
    q = _rubrica(codigo)
    q.ind_status = 'I'  # direto: o serviço recusaria por filhos — aqui o filho já está inativo
    _db().session.commit()


@given(parsers.parse('outro "{codigo}" ativo em 2187'))
def outro_mesmo_codigo(codigo):
    from fluxocaixa.models import Qualificador

    pai = _rubrica(codigo.rsplit(".", 1)[0])
    _db().session.add(Qualificador(num_qualificador=codigo, dsc_qualificador="BDD87 outro",
                                   num_ano_exercicio=ANO, ind_status='A',
                                   cod_qualificador_pai=pai.seq_qualificador))
    _db().session.commit()


@given("outro ativo em 2187 com a mesma identidade")
def outro_mesma_raiz():
    from fluxocaixa.models import Qualificador

    origem = _rubrica("1.987.1")
    _db().session.add(Qualificador(num_qualificador="1.987.2", dsc_qualificador="BDD87 herdeiro",
                                   num_ano_exercicio=ANO, ind_status='A',
                                   cod_qualificador_pai=origem.cod_qualificador_pai,
                                   cod_rubrica_raiz=origem.cod_rubrica_raiz))
    _db().session.commit()


@given("outro com a mesma descrição ativo em 2187")
def outro_mesma_descricao():
    from fluxocaixa.models import Qualificador

    origem = _rubrica("1.987.1")
    _db().session.add(Qualificador(num_qualificador="1.987.9", dsc_qualificador=origem.dsc_qualificador,
                                   num_ano_exercicio=ANO, ind_status='A',
                                   cod_qualificador_pai=origem.cod_qualificador_pai))
    _db().session.commit()


@given("o mapeamento do item inativado")
def mapeamento_inativado(contexto):
    from fluxocaixa.models import Classificacao

    _db().session.get(Classificacao, contexto["mapeamento"]).ind_status = 'I'
    _db().session.commit()


@then(parsers.parse("a prévia conta {n:d} automático que volta e {m:d} sem item"))
def previa_automaticos(contexto, n, m):
    lanc = contexto["previa"]["lancamentos"]
    assert (lanc["automaticos"], lanc["automaticos_sem_item"]) == (n, m), lanc


@given("o exercício 2187 fechado")
def fechado():
    from fluxocaixa.services.exercicio_service import fechar_exercicio

    fechar_exercicio(ANO, "Fechado BDD87", confirmado=True, user_id=1)


@given(parsers.parse('o qualificador "{codigo}" com 1 item e 1 lançamento automático gerado pelo processamento'))
def automatico_processado(contexto, codigo):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao
    from fluxocaixa.services.processamento_service import processar_mapeamento

    from ..conftest_extracao import garantir_conector_fake
    from .apoio_exercicio import fonte_lancamento

    m = _mapear(SISTEMAS[0], codigo, "Natureza = '87'")
    contexto["mapeamento"] = m.seq_mapeamento
    garantir_conector_fake()
    fonte = fonte_lancamento(FONTE, SISTEMAS[0])
    execucao = ExecucaoExtracao(seq_fonte_extracao=fonte.seq_fonte_extracao,
                                dat_inicio_execucao=datetime(ANO, 6, 1), cod_disparo="MANUAL",
                                cod_status="SUCESSO", dat_janela_inicio=date(ANO, 6, 1),
                                dat_janela_fim=date(ANO, 6, 1))
    _db().session.add(execucao)
    _db().session.flush()
    _db().session.add(EtlStaging(
        seq_fonte_extracao=fonte.seq_fonte_extracao,
        seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=ANO,
        dat_referencia=date(ANO, 6, 1), val_referencia=Decimal("12.00"),
        json_atributos={"natureza": "87"}, ind_status_processamento='0'))
    _db().session.commit()
    processar_mapeamento(m.seq_mapeamento)
    assert _automaticos_ativos(codigo) == 1


def _automaticos_ativos(codigo):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _db().session.expire_all()
    return Movimento.query.filter_by(
        seq_qualificador=_rubrica(codigo).seq_qualificador, ind_status='A',
        cod_origem_lancamento=resolver_origem("Automático").cod_origem_lancamento).count()


# --- Quando -------------------------------------------------------------------

@when(parsers.parse('consulto a prévia da reativação de "{codigo}"'))
def previa(contexto, codigo):
    from fluxocaixa.services.qualificador_service import impacto_da_reativacao

    contexto["previa"] = impacto_da_reativacao(_rubrica(codigo).seq_qualificador)


@when(parsers.parse('reativo "{codigo}" religando os itens'))
def reativo(contexto, codigo):
    from fluxocaixa.services.qualificador_service import reativar_qualificador

    _capturar(contexto, reativar_qualificador, _rubrica(codigo).seq_qualificador,
              religar_itens=True, confirmado=True)


@when(parsers.parse('reativo "{codigo}" sem religar os itens'))
def reativo_sem_religar(contexto, codigo):
    from fluxocaixa.services.qualificador_service import reativar_qualificador

    _capturar(contexto, reativar_qualificador, _rubrica(codigo).seq_qualificador,
              religar_itens=False, confirmado=True)


@when(parsers.parse('reativo "{codigo}" religando os itens e processo o mapeamento'))
def reativo_e_processo(contexto, codigo):
    from fluxocaixa.services.processamento_service import processar_mapeamento

    reativo(contexto, codigo)
    assert contexto["erro"] is None, contexto["erro"]
    processar_mapeamento(contexto["mapeamento"])


# --- Então --------------------------------------------------------------------

@then(parsers.parse('a prévia mostra {n:d} item a religar e {m:d} de fora com o motivo "{motivo}"'))
def previa_mostra(contexto, n, m, motivo):
    p = contexto["previa"]
    assert len(p["religar"]) == n and len(p["fora"]) == m, p
    assert p["fora"][0]["motivo"].startswith(motivo)
    assert p["lancamentos"]["inativos"] == 1


@then(parsers.parse('"{codigo}" fica ativo com 1 item ativo sem marco de execução e o outro inativo'))
def ativo_com_um_item(contexto, codigo):
    assert contexto["erro"] is None, contexto["erro"]
    assert _rubrica(codigo).ind_status == 'A'
    ativos = [i for i in _itens(codigo) if i.ind_status == 'A']
    assert len(ativos) == 1 and ativos[0].dat_ultima_execucao is None
    assert len([i for i in _itens(codigo) if i.ind_status == 'I']) == 1


@then(parsers.parse('o lançamento manual de "{codigo}" continua inativo'))
def manual_inativo(codigo):
    from fluxocaixa.models import Movimento

    lanc = Movimento.query.filter_by(seq_qualificador=_rubrica(codigo).seq_qualificador).one()
    assert lanc.ind_status == 'I'


@then(parsers.parse('o registro da inativação de "{codigo}" guarda a reativação'))
def registro_reativacao(codigo):
    from fluxocaixa.models import InativacaoQualificador

    r = InativacaoQualificador.query.filter_by(
        seq_qualificador=_rubrica(codigo).seq_qualificador).one()
    assert r.dat_reativacao is not None and len(r.json_reativacao["religados"]) == 1
    assert len(r.json_reativacao["fora"]) == 1


@then(parsers.parse('"{codigo}" fica ativo sem nenhum item ativo'))
def ativo_sem_itens(contexto, codigo):
    assert contexto["erro"] is None, contexto["erro"]
    assert _rubrica(codigo).ind_status == 'A'
    assert not [i for i in _itens(codigo) if i.ind_status == 'A']


@then(parsers.parse('"{codigo}" fica ativo'))
def fica_ativo(contexto, codigo):
    assert contexto["erro"] is None, contexto["erro"]
    assert _rubrica(codigo).ind_status == 'A'


@then(parsers.parse('recebo a mensagem "{mensagem}"'))
def mensagem(contexto, mensagem):
    assert contexto["erro"] is not None and mensagem in str(contexto["erro"]), contexto["erro"]


@then(parsers.parse('há {n:d} lançamento automático ativo em "{codigo}"'))
def automatico_volta(n, codigo):
    assert _automaticos_ativos(codigo) == n


@given(parsers.parse('o pai "{codigo}" recebeu 2 lançamentos e 1 item de mapeamento já executado'))
def pai_recebeu_vinculos_executado(contexto, codigo):
    from fluxocaixa.models import RegraClassificacao

    pai_recebeu_vinculos(contexto, codigo)
    item = RegraClassificacao.query.get(contexto["item_pai"])
    item.dat_ultima_execucao = date(ANO, 6, 1)
    _db().session.commit()


@given(parsers.parse('o pai "{codigo}" recebeu 2 lançamentos e 1 item de mapeamento'))
def pai_recebeu_vinculos(contexto, codigo):
    from fluxocaixa.models import RegraClassificacao, Classificacao

    _lancar(codigo)
    _lancar(codigo)
    mapeamento = Classificacao.query.filter_by(num_ano_exercicio=ANO).order_by(
        Classificacao.seq_mapeamento).first()
    item = RegraClassificacao(seq_mapeamento=mapeamento.seq_mapeamento,
                          seq_qualificador=_rubrica(codigo).seq_qualificador,
                          txt_regra="Natureza = '88'", ind_status='A', cod_pessoa_inclusao=1)
    _db().session.add(item)
    _db().session.commit()
    contexto["item_pai"] = item.seq_item_mapeamento


@then(parsers.parse('a prévia informa que "{pai}" deixa de ser folha com {n:d} item e {m:d} lançamentos passando'))
def previa_pai(contexto, pai, n, m):
    p = contexto["previa"]["pai"]
    assert p and p["codigo_pai"] == pai and p["itens_pai"] == n and p["lancamentos_pai"] == m, p


@then(parsers.parse('a prévia deixa os itens de "{codigo}" de fora com o motivo "{motivo}"'))
def previa_itens_fora(contexto, codigo, motivo):
    r = contexto["previa"]
    assert not r["religar"], r["religar"]
    assert r["fora"] and all(f["motivo"] == motivo for f in r["fora"]), r["fora"]


@then(parsers.parse('os 2 lançamentos e o item de "{pai}" passam a "{codigo}"'))
def vinculos_passaram(contexto, pai, codigo):
    from fluxocaixa.models import Movimento

    assert contexto["erro"] is None, contexto["erro"]
    _db().session.expire_all()
    filho = _rubrica(codigo).seq_qualificador
    ativos = Movimento.query.filter_by(seq_qualificador=filho, ind_status='A').count()
    assert ativos == 2
    assert Movimento.query.filter_by(seq_qualificador=_rubrica(pai).seq_qualificador,
                                      ind_status='A').count() == 0
    ativos_itens = [i for i in _itens(codigo) if i.ind_status == 'A']
    assert [i.seq_item_mapeamento for i in ativos_itens] == [contexto["item_pai"]]


@then(parsers.parse('os itens próprios de "{codigo}" continuam inativos'))
def proprios_inativos(contexto, codigo):
    proprios = [i for i in _itens(codigo) if i.seq_item_mapeamento != contexto["item_pai"]]
    assert proprios and all(i.ind_status == 'I' for i in proprios)



@then(parsers.parse('o item vindo de "{pai}" mantém o marco de execução'))
def item_pai_com_marco(contexto, pai):
    from fluxocaixa.models import RegraClassificacao

    assert contexto["erro"] is None, contexto["erro"]
    _db().session.expire_all()
    assert RegraClassificacao.query.get(contexto["item_pai"]).dat_ultima_execucao == date(ANO, 6, 1)


@given(parsers.parse('o pai "{pai}" tem outro filho ativo "{irmao}" e 1 lançamento próprio'))
def pai_com_outro_filho(pai, irmao):
    _rubrica(irmao)
    _lancar(pai)


@then("a prévia não fala do pai")
def previa_sem_pai(contexto):
    assert contexto["previa"]["pai"] is None


@when(parsers.parse('tento consultar a prévia da reativação de "{codigo}"'))
def tento_previa(contexto, codigo):
    from fluxocaixa.services.qualificador_service import impacto_da_reativacao

    _capturar(contexto, impacto_da_reativacao, _rubrica(codigo).seq_qualificador)


def _cliente_admin(app, senha):
    from fastapi.testclient import TestClient

    cliente = TestClient(app, follow_redirects=False, headers={"Accept": "text/html"})
    cliente.post("/login", data={"usuario": "admin", "senha": senha})
    return cliente


@when(parsers.parse('abro a faixa de reativação de "{codigo}" pela tela'))
def abro_faixa(contexto, app, _admin_pronto, codigo):
    contexto["cliente"] = _cliente_admin(app, _admin_pronto)
    contexto["seq"] = _rubrica(codigo).seq_qualificador
    contexto["html"] = contexto["cliente"].get(
        f"/qualificadores?exercicio={ANO}&confirmar_reativacao={contexto['seq']}").text


@then(parsers.parse('a faixa avisa que "{pai}" deixará de ser folha e não oferece a escolha de religar'))
def faixa_avisa(contexto, pai):
    html = contexto["html"]
    assert 'data-testid="reativacao-pai"' in html
    assert f"O qualificador pai {pai} deixará de ser folha" in html
    assert 'data-testid="religar-itens"' not in html


@when("confirmo a reativação pela tela")
def confirmo_pela_tela(contexto):
    resp = contexto["cliente"].post(f"/qualificadores/{contexto['seq']}/reativar",
                                    data={"confirmado": "true", "religar_itens": "S"})
    assert resp.status_code == 303
    contexto["html"] = contexto["cliente"].get(resp.headers["location"]).text


@then(parsers.parse('vejo o aviso "{aviso}"'))
def vejo_aviso(contexto, aviso):
    assert 'data-testid="flash-sucesso"' in contexto["html"] and aviso in contexto["html"]
