"""Steps BDD — confirmação estruturada e conflito (infraestrutura-banco R20).

Change: padronizar-erros-e-confirmacoes. Ilha 2159, ramo 1.959. As chamadas
não pedem HTML: a resposta é a da API (JSON).
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../infraestrutura-banco/erros_estruturados.feature")

ANO = 2159


@pytest.fixture()
def contexto():
    return {}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import EtlStaging, Movimento, Qualificador
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico

    sessao = _db().session
    sessao.rollback()
    EtlStaging.query.filter_by(num_ano_exercicio=ANO).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like("1.959%")).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    ExercicioHistorico.query.filter_by(num_ano_exercicio=ANO).delete(synchronize_session=False)
    Exercicio.query.filter_by(num_ano_exercicio=ANO).delete(synchronize_session=False)
    sessao.commit()


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


def _qualificador(codigo):
    from fluxocaixa.models import Qualificador

    return Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ANO).first()


@given(parsers.parse("o exercício {ano:d} com {n:d} linhas pendentes na automação"))
def linhas_pendentes(app, ano, n):
    from .apoio_exercicio import linha_pendente

    for _ in range(n):
        linha_pendente(ano, "1112")


@given(parsers.parse('a folha "{codigo}" do exercício {ano:d} com {n:d} lançamentos ativos'))
def folha_com_lancamentos(app, codigo, ano, n):
    from fluxocaixa.models import Movimento, Qualificador

    sessao = _db().session
    pai = Qualificador(num_qualificador=codigo.rsplit(".", 1)[0], dsc_qualificador="Ramo BDD59",
                       num_ano_exercicio=ano, ind_status="A")
    sessao.add(pai)
    sessao.flush()
    folha = Qualificador(num_qualificador=codigo, dsc_qualificador="Folha BDD59",
                         num_ano_exercicio=ano, ind_status="A",
                         cod_qualificador_pai=pai.seq_qualificador)
    sessao.add(folha)
    sessao.flush()
    for i in range(n):
        sessao.add(Movimento(dat_lancamento=date(ano, 3, i + 1),
                              seq_qualificador=folha.seq_qualificador,
                              val_lancamento=Decimal("10.00"), cod_tipo_lancamento="C",
                              cod_origem_lancamento=1, ind_status="A", cod_pessoa_inclusao=1))
    sessao.commit()


@when(parsers.parse("peço pela API o fechamento do exercício {ano:d} sem confirmar"))
def fecha_sem_confirmar(client, contexto, ano):
    contexto["resp"] = client.post(f"/exercicios/{ano}/fechar",
                                   data={"motivo": "Encerramento BDD59"})


@when(parsers.parse('peço pela API a inativação da folha "{codigo}" sem confirmar'))
@when(parsers.parse('peço pela API a inativação do nó "{codigo}" que tem filho ativo'))
def inativa_sem_confirmar(client, contexto, codigo):
    q = _qualificador(codigo)
    contexto["resp"] = client.post(f"/qualificadores/delete/{q.seq_qualificador}", data={})


@when(parsers.parse(
    'peço pela API a criação do filho "{filho}" sob a folha "{folha}" sem confirmar'))
def cria_filho_sem_confirmar(client, contexto, filho, folha):
    pai = _qualificador(folha)
    contexto["resp"] = client.post("/qualificadores/add", data={
        "num_qualificador": filho, "dsc_qualificador": "Filho BDD59",
        "cod_qualificador_pai": pai.seq_qualificador, "num_ano_exercicio": ANO})


@when("peço pela API a inativação de um mapeamento sem confirmar")
def inativa_mapeamento_sem_confirmar(client, contexto, monkeypatch):
    """Desde a change ciclo-de-vida-do-cadastro-de-mapeamento a confirmação só é
    pedida quando a próxima carga remove automáticos: o impacto é simulado."""
    from fluxocaixa.models import Classificacao
    from fluxocaixa.services import mapeamento_service

    from .conftest_regra import sistema_por_sigla

    m = Classificacao.query.filter_by(dsc_mapeamento="BDD59 inativar").first()
    if m is None:
        m = mapeamento_service.criar_mapeamento(
            num_ano_exercicio=2159, seq_sistema_origem=sistema_por_sigla("SIS59").seq_sistema_origem,
            dsc_mapeamento="BDD59 inativar", itens=[])
    monkeypatch.setattr(mapeamento_service, "_automaticos_ativos", lambda *a, **k: 2)
    contexto["resp"] = client.post(f"/mapeamentos/inativar/{m.seq_mapeamento}", data={})


@when("uma gravação pela API viola uma restrição de unicidade do banco")
def viola_unicidade(client, contexto, monkeypatch):
    """A validação do serviço normalmente pega a duplicidade antes do banco;
    aqui ela é desligada para a violação chegar ao banco, como numa corrida
    entre duas requisições."""
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.services import conta_bancaria_service

    sessao = _db().session
    if DomicilioBancario.query.filter_by(cod_banco="994", num_agencia="0001",
                                     num_conta="12345-6").first() is None:
        sessao.add(DomicilioBancario(cod_banco="994", num_agencia="0001", num_conta="12345-6",
                                 dsc_conta="Conta BDD59", ind_status="A"))
        sessao.commit()
    monkeypatch.setattr(conta_bancaria_service, "_validar_unicidade", lambda *a, **k: None)
    contexto["resp"] = client.post("/contas-bancarias/adicionar", data={
        "cod_banco": "994", "num_agencia": "0001", "num_conta": "12345-6",
        "dsc_conta": "Duplicada"})


@then(parsers.parse('a resposta é 400 pedindo confirmação da operação "{operacao}"'))
def pede_confirmacao(contexto, operacao):
    resp = contexto["resp"]
    assert resp.status_code == 400, (resp.status_code, resp.text[:300])
    corpo = resp.json()
    assert corpo.get("confirmacao_necessaria") is True, corpo
    assert corpo.get("operacao") == operacao, corpo
    assert corpo.get("detail")


@then(parsers.parse('o impacto informa "{chave}" igual a {n:d} e "{chave2}" igual a {n2:d}'))
def impacto_dois(contexto, chave, n, chave2, n2):
    impacto = contexto["resp"].json()["impacto"]
    assert (impacto.get(chave), impacto.get(chave2)) == (n, n2), impacto


@then(parsers.parse('o impacto informa "{chave}" igual a {n:d}'))
def impacto_um(contexto, chave, n):
    assert contexto["resp"].json()["impacto"].get(chave) == n, contexto["resp"].json()


@then(parsers.parse("o exercício {ano:d} continua aberto"))
def continua_aberto(ano):
    from fluxocaixa.services.exercicio_service import fechado

    _db().session.expire_all()
    assert not fechado(ano)


@then("a resposta é 400 sem pedido de confirmação")
def recusa_definitiva(contexto):
    resp = contexto["resp"]
    assert resp.status_code == 400, resp.status_code
    assert not resp.json().get("confirmacao_necessaria")


@then("a resposta é 409 com mensagem genérica de conflito")
def conflito(contexto):
    resp = contexto["resp"]
    assert resp.status_code == 409, (resp.status_code, resp.text[:300])
    assert "conflito" in resp.json()["detail"].lower()


@then("a mensagem não traz nome de tabela, coluna, restrição nem SQL")
def sem_detalhe_do_banco(contexto):
    texto = contexto["resp"].text.lower()
    for termo in ("fluxo_", "unique", "constraint", "insert", "integrity", "sqlite", "num_conta"):
        assert termo not in texto, termo


@then("a sessão do banco continua utilizável")
def sessao_utilizavel(client):
    assert client.get("/contas-bancarias").status_code == 200
