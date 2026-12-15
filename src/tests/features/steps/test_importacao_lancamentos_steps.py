"""Steps BDD — importação de lançamentos (importacao-arquivos R9–R16).

Change: importar-lancamentos-com-previa-fiel-e-substituicao. Plano-ilha 2202,
ramo 1.202, conta de teste de `tests/apoio_conta.py` (990/0990/990001).
"""
import re
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pytest_bdd import given, parsers, scenarios, then, when

from tests.apoio_conta import conta_de_teste

scenarios("../importacao-arquivos/importacao_lancamentos.feature")

ANO = 2202
CAB = "DATA;QUALIFICADOR;BANCO;AGENCIA;DOMICILIO;TIPO_LANCAMENTO;VALOR"
MARCO = (date(ANO, 3, 1), date(ANO, 3, 31))
VALIDA = "10/03/2202;1.202.1;990;0990;990001;C;100,00"
REJEITADA = "12/03/2202;9.999;990;0990;990001;C;7,00"


def _db():
    from fluxocaixa.models.base import db

    return db


def _texto(bruto: str) -> str:
    """Gherkin não interpreta escape: `\\"` e `\\ufeff` viram o caractere."""
    return bruto.replace('\\"', '"').replace("\\ufeff", "﻿")


def _limpar():
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    for ano in (ANO, ANO + 1):
        ExercicioHistorico.query.filter_by(num_ano_exercicio=ano).delete()
        Exercicio.query.filter_by(num_ano_exercicio=ano).delete()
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
    conta_de_teste()
    yield
    _limpar()


def _analisar(contexto, linhas, inicio=MARCO[0], fim=MARCO[1], cabecalho=CAB):
    from fluxocaixa.services.importacao_lancamento_service import analisar
    from fluxocaixa.services.validacao import RegraNegocioError

    conteudo = "\n".join([cabecalho] + list(linhas)).encode("utf-8")
    try:
        contexto["analise"] = analisar(conteudo, "lanc.csv", inicio, fim)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        contexto["analise"] = None
        contexto["erro"] = exc
    contexto["conteudo"] = conteudo


def _confirmar(contexto, linhas, somente_validas):
    from fluxocaixa.services.importacao_lancamento_service import confirmar
    from fluxocaixa.services.validacao import RegraNegocioError

    conteudo = "\n".join([CAB] + list(linhas)).encode("utf-8")
    try:
        contexto["resultado"] = confirmar(conteudo, "lanc.csv", *MARCO,
                                          somente_validas=somente_validas)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


def _seq(codigo):
    from fluxocaixa.models import Qualificador

    return Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ANO).one()


# --- Dado -----------------------------------------------------------------------

@given(parsers.parse('o plano de 2202 com o bloco "{bloco}", a folha "{folha}" e a folha inativa "{inativa}"'))
def plano(bloco, folha, inativa):
    from fluxocaixa.models import Qualificador

    pai = Qualificador(num_qualificador=bloco, dsc_qualificador="IMP02 bloco",
                       num_ano_exercicio=ANO, ind_status='A')
    _db().session.add(pai)
    _db().session.flush()
    for codigo, status in ((folha, 'A'), (inativa, 'I')):
        _db().session.add(Qualificador(num_qualificador=codigo, dsc_qualificador=f"IMP02 {codigo}",
                                       num_ano_exercicio=ANO, ind_status=status,
                                       cod_qualificador_pai=pai.seq_qualificador))
    _db().session.commit()


@given(parsers.parse("o exercício {ano:d} fechado"))
def exercicio_fechado(ano):
    from fluxocaixa.services.exercicio_service import fechar_exercicio

    fechar_exercicio(ano, "Encerramento IMP02", confirmado=True, user_id=1)


@given(parsers.parse('um lançamento Manual, um Importado e um Automático iguais à linha "{linha}"'))
def tres_iguais(contexto, linha):
    from fluxocaixa.models import Movimento, OrigemLancamento

    seq_conta = conta_de_teste()
    origens = {o.dsc_origem_lancamento: o.cod_origem_lancamento for o in OrigemLancamento.query.all()}
    contexto["existentes"] = {}
    for nome in ("Manual", "Importado", "Automático"):
        lanc = Movimento(dat_lancamento=date(ANO, 3, 10), seq_qualificador=_seq("1.202.1").seq_qualificador,
                          val_lancamento=Decimal("100.00"), cod_tipo_lancamento='C',
                          cod_origem_lancamento=origens[nome], seq_conta=seq_conta,
                          cod_pessoa_inclusao=1, ind_status='A')
        _db().session.add(lanc)
        _db().session.flush()
        contexto["existentes"][nome] = lanc.seq_lancamento
    _db().session.commit()


# --- Quando ---------------------------------------------------------------------

@when(parsers.parse('analiso o arquivo com o cabeçalho "{cabecalho}"'))
def analiso_cabecalho(contexto, cabecalho):
    _analisar(contexto, [VALIDA], cabecalho=_texto(cabecalho))


@when(parsers.re(r'analiso a linha "(?P<linha>.*)"$'))
def analiso_linha(contexto, linha):
    _analisar(contexto, [_texto(linha)])


@when(parsers.parse('analiso com a competência de 2203 a linha "{linha}"'))
def analiso_2203(contexto, linha):
    _analisar(contexto, [linha], date(ANO + 1, 1, 1), date(ANO + 1, 12, 31))


@when("analiso com a competência de março de 2202 o arquivo:")
def analiso_arquivo(contexto, datatable):
    _analisar(contexto, [linha[0] for linha in datatable[1:]])


@when(parsers.parse('confirmo o arquivo com uma linha válida e uma rejeitada sem "só as válidas"'))
def confirmo_sem(contexto):
    _confirmar(contexto, [VALIDA, REJEITADA], False)


@when(parsers.parse('confirmo o arquivo com uma linha válida e uma rejeitada com "só as válidas"'))
def confirmo_com(contexto):
    _confirmar(contexto, [VALIDA, REJEITADA], True)


@when(parsers.parse('confirmo um arquivo só com linhas rejeitadas com "só as válidas"'))
def confirmo_so_rejeitadas(contexto):
    _confirmar(contexto, [REJEITADA], True)


@when("confirmo essa linha")
def confirmo_essa(contexto):
    _confirmar(contexto, [VALIDA], False)


def _cliente(app, senha):
    cliente = TestClient(app, follow_redirects=False, headers={"Accept": "text/html"})
    cliente.post("/login", data={"usuario": "admin", "senha": senha})
    return cliente


@when("envio pela tela o arquivo com uma linha válida e uma rejeitada na competência de março de 2202")
def envio_pela_tela(contexto, app, _admin_pronto):
    cliente = _cliente(app, _admin_pronto)
    conteudo = "\n".join([CAB, VALIDA, REJEITADA]).encode("utf-8")
    resp = cliente.post("/saldos/import", data={"competencia_inicio": "2202-03-01",
                                                "competencia_fim": "2202-03-31"},
                        files={"file": ("lanc.csv", conteudo, "text/csv")})
    assert resp.status_code == 200, resp.text[:300]
    contexto["cliente"], contexto["html"] = cliente, resp.text


@when("confirmo pela tela importando só as válidas")
def confirmo_pela_tela(contexto):
    token = re.search(r'/importacoes/([^/]+)/confirmar', contexto["html"]).group(1)
    resp = contexto["cliente"].post(f"/importacoes/{token}/confirmar", data={"somente_validas": "true"})
    assert resp.status_code == 303
    contexto["html"] = contexto["cliente"].get(resp.headers["location"]).text


# --- Então ----------------------------------------------------------------------

@then(parsers.re(r"a análise traz (?P<n>\d+) válidas?$"), converters={"n": int})
def traz_validas(contexto, n):
    assert contexto["erro"] is None, contexto["erro"]
    a = contexto["analise"]
    assert len(a.validas) == n and not a.rejeitadas, [(l.numero, l.motivos) for l in a.rejeitadas]


@then(parsers.parse('o arquivo é recusado com "{mensagem}"'))
def arquivo_recusado(contexto, mensagem):
    assert contexto["erro"] is not None and str(contexto["erro"]) == mensagem, contexto["erro"]


@then("a linha é válida")
def linha_valida(contexto):
    traz_validas(contexto, 1)


@then(parsers.re(r'a linha é rejeitada com "(?P<mensagem>.*)"$'))
def linha_rejeitada(contexto, mensagem):
    assert contexto["erro"] is None, contexto["erro"]
    rejeitadas = contexto["analise"].rejeitadas
    assert len(rejeitadas) == 1, contexto["analise"]
    assert _texto(mensagem) in " ".join(rejeitadas[0].motivos), rejeitadas[0].motivos


@then(parsers.re(r'a linha é rejeitada com os motivos (?P<motivos>.+)$'))
def linha_com_motivos(contexto, motivos):
    esperados = [_texto(m) for m in re.findall(r'"((?:[^"\\]|\\.)*)"', motivos)]
    obtidos = contexto["analise"].rejeitadas[0].motivos
    assert len(obtidos) == len(esperados), obtidos
    for esperado, obtido in zip(esperados, obtidos):
        assert obtido.startswith(esperado), (esperado, obtido)


@then(parsers.parse('a análise traz {nv:d} válidas somando "{vv}", {nr:d} rejeitada somando "{vr}" e {nf:d} fora da competência'))
def totais(contexto, nv, vv, nr, vr, nf):
    a = contexto["analise"]
    assert (len(a.validas), a.valor_validas, len(a.rejeitadas), a.valor_rejeitadas,
            a.fora_da_competencia) == (nv, Decimal(vv), nr, Decimal(vr), nf)
    assert a.total_linhas == 4  # a linha `;;;;;;` não conta


@then(parsers.parse('a importação é recusada com "{mensagem}"'))
def importacao_recusada(contexto, mensagem):
    assert contexto["erro"] is not None and str(contexto["erro"]) == mensagem, contexto["erro"]


@then(parsers.parse("{n:d} lançamento importado é gravado"))
def gravado(contexto, n):
    from fluxocaixa.models import Movimento

    assert contexto["erro"] is None, contexto["erro"]
    _db().session.expire_all()
    assert Movimento.query.filter_by(seq_qualificador=_seq("1.202.1").seq_qualificador,
                                      ind_status='A').count() == n


@then(parsers.parse("a prévia mostra {n:d} lançamentos a substituir"))
def a_substituir(contexto, n):
    assert contexto["analise"].substituidos == n


@then("o Manual e o Importado ficam inativos, o Automático continua ativo e há 1 Importado novo")
def substituicao(contexto):
    from fluxocaixa.models import Movimento

    assert contexto["erro"] is None, contexto["erro"]
    _db().session.expire_all()
    ex = contexto["existentes"]
    situacao = {n: _db().session.get(Movimento, s).ind_status for n, s in ex.items()}
    assert situacao == {"Manual": 'I', "Importado": 'I', "Automático": 'A'}, situacao
    novos = Movimento.query.filter(Movimento.seq_qualificador == _seq("1.202.1").seq_qualificador,
                                    Movimento.ind_status == 'A',
                                    Movimento.seq_lancamento.notin_(list(ex.values()))).all()
    assert len(novos) == 1 and novos[0].origem.dsc_origem_lancamento == "Importado"
    assert contexto["resultado"]["substituidos"] == 2


@then("a prévia mostra os totais e o aviso de rejeitadas")
def previa_tela(contexto):
    html = contexto["html"]
    assert 'data-testid="resumo-importacao"' in html and 'data-testid="aviso-rejeitadas"' in html
    assert "Válidas: 1" in html and "Rejeitadas: 1" in html
    assert "Importar somente as válidas" in html


@then(parsers.parse('volto à consulta com o aviso "{aviso}"'))
def volta_com_aviso(contexto, aviso):
    assert 'data-testid="flash-sucesso"' in contexto["html"] and aviso in contexto["html"]



@then(parsers.parse('as rejeitadas somam "{valor}" com {n:d} sem valor legível'))
def rejeitadas_somam(contexto, valor, n):
    a = contexto["analise"]
    assert (a.valor_rejeitadas, a.rejeitadas_sem_valor) == (Decimal(valor), n)


@given(parsers.parse('uma folha inativa com o mesmo código "{codigo}" no plano de 2202'))
def folha_inativa_mesmo_codigo(codigo):
    from fluxocaixa.models import Qualificador

    pai = Qualificador.query.filter_by(num_qualificador="1.202", num_ano_exercicio=ANO).one()
    _db().session.add(Qualificador(num_qualificador=codigo, dsc_qualificador="IMP02 antiga",
                                   num_ano_exercicio=ANO, ind_status='I',
                                   cod_qualificador_pai=pai.seq_qualificador))
    _db().session.commit()


@when(parsers.re(r"analiso com a competência de (?P<ini>\d{2}/\d{2}/\d{4}) a (?P<fim>\d{2}/\d{2}/\d{4})$"))
def analiso_competencia(contexto, ini, fim):
    d = lambda t: date(int(t[6:]), int(t[3:5]), int(t[:2]))  # noqa: E731
    _analisar(contexto, [VALIDA], d(ini), d(fim))


@given("um lançamento Manual inativo e um Manual de tipo D iguais à mesma linha")
def inativo_e_tipo_d(contexto):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import ORIGEM_MANUAL, resolver_origem

    manual = resolver_origem(ORIGEM_MANUAL).cod_origem_lancamento
    for tipo, status, nome in (('C', 'I', "inativo"), ('D', 'A', "tipo_d")):
        lanc = Movimento(dat_lancamento=date(ANO, 3, 10), seq_qualificador=_seq("1.202.1").seq_qualificador,
                          val_lancamento=Decimal("100.00"), cod_tipo_lancamento=tipo,
                          cod_origem_lancamento=manual, seq_conta=conta_de_teste(),
                          cod_pessoa_inclusao=1, ind_status=status)
        _db().session.add(lanc)
        _db().session.flush()
        contexto["existentes"][nome] = lanc.seq_lancamento
    _db().session.commit()


@when("analiso o arquivo com a mesma linha duas vezes")
def analiso_duas_vezes(contexto):
    _analisar(contexto, [VALIDA, VALIDA])


@when("confirmo a mesma linha duas vezes")
def confirmo_duas_vezes(contexto):
    _confirmar(contexto, [VALIDA, VALIDA], False)


@then("o resultado informa 2 substituídos, o inativo e o de tipo D não mudam e os substituídos têm autor e data da importação")
def substituicao_detalhada(contexto):
    from fluxocaixa.models import Movimento
    from fluxocaixa.utils import relogio

    assert contexto["erro"] is None, contexto["erro"]
    assert contexto["resultado"]["substituidos"] == 2 and contexto["resultado"]["sucesso"] == 2
    _db().session.expire_all()
    ex = {n: _db().session.get(Movimento, s) for n, s in contexto["existentes"].items()}
    assert ex["inativo"].ind_status == 'I' and ex["inativo"].dat_alteracao is None
    assert ex["tipo_d"].ind_status == 'A'
    for nome in ("Manual", "Importado"):
        assert ex[nome].ind_status == 'I'
        assert ex[nome].cod_pessoa_alteracao == 1 and ex[nome].dat_alteracao == relogio.hoje()


@when("a confirmação falha no meio da gravação")
def falha_no_meio(contexto, monkeypatch):
    from fluxocaixa.models.base import db

    original = db.session.commit

    def explode():
        raise RuntimeError("falha simulada no commit")

    monkeypatch.setattr(db.session, "commit", explode)
    try:
        _confirmar(contexto, [VALIDA], False)
    except RuntimeError:
        _db().session.rollback()
    finally:
        monkeypatch.setattr(db.session, "commit", original)


@then("nenhum lançamento novo existe e o Manual e o Importado continuam ativos")
def nada_gravado(contexto):
    from fluxocaixa.models import Movimento

    _db().session.expire_all()
    ex = contexto["existentes"]
    ativos = Movimento.query.filter_by(seq_qualificador=_seq("1.202.1").seq_qualificador,
                                        ind_status='A').all()
    assert sorted(l.seq_lancamento for l in ativos) == sorted(ex.values())
