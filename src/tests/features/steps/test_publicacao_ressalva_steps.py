"""Steps BDD — publicar versão com ressalva (previsao R38).

Change publicar-versao-com-ressalva. Cenários "RES36 ...".
"""
import json
import re

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/publicacao_ressalva.feature")

MOTIVO = "Rascunho com lacunas conhecidas da receita."
LACUNAS = [f"1.736.{i}" for i in (1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13)]
PENDENTES = ["1.736.9"]

JUSTIFICATIVAS = {
    "de 19 caracteres": "x" * 19,
    "só de espaços em volta": "   " + "y" * 19 + "   ",
    "de 1001 caracteres": "z" * 1001,
    "com caractere de controle": "Receita extinta no plano\x07 novo.",
    "com caractere invisível": "Receita extinta no​ plano novo.",
    "igual ao motivo do rascunho": "  " + MOTIVO.upper() + " ",
    "de 20 caracteres": "a" * 20,
    "de 1000 caracteres": "b" * 1000,
    "com quebra de linha": "Receita extinta no plano novo.\r\nSem base para projetar.",
    "com tabulação": "Receita extinta\tno plano novo.",
    "igual ao motivo com espaços": " Rascunho  com lacunas   conhecidas da receita. ",
    "de 1000 com quebra CRLF": "c" * 499 + "\r\n" + "d" * 500,
    "de 1001 com quebra CRLF": "c" * 500 + "\r\n" + "d" * 500,
}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao, SetorPrevisao, SimuladorCenario

    _db().session.rollback()
    seqs = [c.seq_simulador_cenario for c in SimuladorCenario.query.filter(
        SimuladorCenario.nom_cenario.like("RES36%"))]
    if seqs:
        versoes = [v.seq_projecao_versao for v in ProjecaoVersao.query.filter(
            ProjecaoVersao.seq_simulador_cenario.in_(seqs))]
        if versoes:
            ProjecaoValor.query.filter(ProjecaoValor.seq_projecao_versao.in_(versoes)).delete(
                synchronize_session=False)
            ProjecaoVersao.query.filter(ProjecaoVersao.seq_projecao_versao.in_(versoes)).delete(
                synchronize_session=False)
        from fluxocaixa.models import SimuladorCenarioHistorico

        SimuladorCenarioHistorico.query.filter(
            SimuladorCenarioHistorico.seq_simulador_cenario.in_(seqs)).delete(synchronize_session=False)
    _db().session.commit()
    for seq in seqs:
        c = SimuladorCenario.query.get(seq)
        if c is not None:
            _db().session.delete(c)
    _db().session.commit()
    SetorPrevisao.query.filter_by(sgl_setor="RES36").delete(synchronize_session=False)
    _db().session.commit()
    from fluxocaixa.models import Movimento, Qualificador

    quals = [q.seq_qualificador for q in Qualificador.query.filter_by(num_ano_exercicio=2043)]
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(quals)).delete(synchronize_session=False)
        _db().session.commit()
        for q in Qualificador.query.filter_by(num_ano_exercicio=2043).all():
            _db().session.delete(q)
        _db().session.commit()
    from fluxocaixa.models import Qualificador

    for q in Qualificador.query.filter(Qualificador.num_ano_exercicio.in_((2121, 2122))).all():
        _db().session.delete(q)
    _db().session.commit()
    # delete em massa não tira o objeto do mapa de identidade, e o SQLite
    # reaproveita o id: a versão nova colidiria com a apagada
    _db().session.expunge_all()


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


@pytest.fixture()
def contexto():
    return {"cenarios": {}}


def _versao(nome):
    from fluxocaixa.models import ProjecaoVersao

    _db().session.expire_all()
    return (ProjecaoVersao.query.filter_by(nom_versao=nome)
            .order_by(ProjecaoVersao.seq_projecao_versao.desc()).first())


def _resumo(nome):
    return json.loads(_versao(nome).json_resumo or "{}")


@given(parsers.parse('o cenário de ressalva "{nome}" de {ano:d}'))
def cenario(contexto, nome, ano):
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(nom_cenario=nome, dsc_cenario="R38", ano_base=ano, num_periodos=12,
                                tipo_cenario_receita="MANUAL", config_receita={},
                                tipo_cenario_despesa="MANUAL", config_despesa={},
                                cod_periodicidade="MENSAL", user_id=1)
    # SQLite reaproveita o id de cenário apagado: limpa versões órfãs
    orfas = [v.seq_projecao_versao for v in ProjecaoVersao.query.filter_by(
        seq_simulador_cenario=c.seq_simulador_cenario)]
    if orfas:
        ProjecaoValor.query.filter(ProjecaoValor.seq_projecao_versao.in_(orfas)).delete(synchronize_session=False)
        ProjecaoVersao.query.filter(ProjecaoVersao.seq_projecao_versao.in_(orfas)).delete(synchronize_session=False)
        _db().session.commit()
    contexto["cenarios"][nome] = c.seq_simulador_cenario


@given(parsers.parse('o cenário "{nome}" é do setor "{sigla}"'))
def cenario_setorial(contexto, nome, sigla):
    from fluxocaixa.services.setor_previsao_service import criar_setor, definir_setor_do_cenario

    setor = criar_setor(f"Setor {sigla}", sigla, user_id=1)
    definir_setor_do_cenario(contexto["cenarios"][nome], setor.seq_setor_previsao, user_id=1)


@given(parsers.parse('um rascunho de ressalva "{nome}" com {lacunas:d} lacunas e {pendentes:d} '
                     'distribuição pendente no cenário "{cen}"'))
def rascunho(contexto, nome, lacunas, pendentes, cen):
    from fluxocaixa.models import ProjecaoVersao, SimuladorCenario

    c = SimuladorCenario.query.get(contexto["cenarios"][cen])
    resumo = {"lacunas": lacunas, "rubricas_sem_projecao": LACUNAS[:lacunas],
              "distribuicoes_pendentes": pendentes,
              "rubricas_distribuicao_pendente": PENDENTES[:pendentes]}
    _db().session.add(ProjecaoVersao(seq_simulador_cenario=c.seq_simulador_cenario, nom_versao=nome,
                                     ind_publicado="N", num_ano_base=c.ano_base, cod_periodicidade="MENSAL",
                                     dsc_motivo=MOTIVO, json_resumo=json.dumps(resumo)))
    _db().session.commit()


def _publicar(contexto, nome, justificativa):
    from fluxocaixa.services.projecao_versao_service import publicar_versao
    from fluxocaixa.services.validacao import RegraNegocioError

    v = _versao(nome)
    try:
        publicar_versao(v.seq_projecao_versao, justificativa=justificativa,
                        seq_simulador_cenario=v.seq_simulador_cenario, user_id=1)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


@when(parsers.re(r'publico a versão de ressalva "(?P<nome>[^"]+)" com a justificativa "(?P<texto>[^"]*)"$'))
def publico_com_texto(contexto, nome, texto):
    _publicar(contexto, nome, texto)


@when(parsers.parse('publico a versão de ressalva "{nome}" com uma justificativa {tipo}'))
def publico_com_tipo(contexto, nome, tipo):
    _publicar(contexto, nome, JUSTIFICATIVAS[tipo])


@when(parsers.re(r'publico pela rota a versão de ressalva "(?P<nome>[^"]+)" com a justificativa '
                 r'"(?P<texto>[^"]*)"$'))
def publico_rota(contexto, client, nome, texto):
    v = _versao(nome)
    contexto["resp"] = client.post(
        f"/simulador/{v.seq_simulador_cenario}/historico/{v.seq_projecao_versao}/publicar",
        data={"justificativa": texto}, headers={"accept": "application/json"}, follow_redirects=False)


@then(parsers.parse('a publicação é recusada com "{mensagem}"'))
def recusada(contexto, mensagem):
    assert contexto["erro"] is not None and str(contexto["erro"]) == mensagem, contexto["erro"]


@then(parsers.parse('a rota responde 400 com "{mensagem}"'))
def rota_400(contexto, mensagem):
    resp = contexto["resp"]
    assert resp.status_code == 400 and resp.json()["detail"] == mensagem, resp.text[:300]


@then(parsers.parse('a versão de ressalva "{nome}" continua rascunho'))
def continua_rascunho(nome):
    v = _versao(nome)
    assert v.ind_publicado == "N" and v.dat_publicacao is None
    assert "publicacao" not in json.loads(v.json_resumo or "{}")


@then(parsers.parse('a versão de ressalva "{nome}" fica publicada com ressalva'))
def publicada_com_ressalva(contexto, nome):
    assert contexto.get("erro") is None, contexto.get("erro")
    v = _versao(nome)
    assert v.ind_publicado == "S"
    assert len(json.loads(v.json_resumo)["publicacao"]["justificativa"]) >= 20


@then(parsers.parse('a versão de ressalva "{nome}" fica publicada sem ressalva'))
def publicada_sem_ressalva(contexto, nome):
    assert contexto.get("erro") is None, contexto.get("erro")
    v = _versao(nome)
    assert v.ind_publicado == "S" and "publicacao" not in json.loads(v.json_resumo)


@then(parsers.parse('a ressalva da versão "{nome}" registra a justificativa "{texto}", quem publicou, '
                    'quando, {lacunas:d} lacunas, {pendentes:d} pendente e as rubricas "{rubricas}"'))
def ressalva_gravada(nome, texto, lacunas, pendentes, rubricas):
    from fluxocaixa.utils import relogio

    v = _versao(nome)
    p = _resumo(nome)["publicacao"]
    assert p["justificativa"] == texto
    assert p["cod_pessoa"] == 1 == v.cod_pessoa_publicacao
    assert p["data"][:10] == relogio.hoje().isoformat()
    assert (p["lacunas"], p["pendentes"]) == (lacunas, pendentes)
    assert p["rubricas_aceitas"] == rubricas.split(", ")
    # o resumo do cálculo continua lá (a ressalva só acrescenta)
    assert _resumo(nome)["rubricas_sem_projecao"] == LACUNAS[:lacunas]


def _sem_form_aninhado(html):
    """O navegador descarta <form> aninhado: o botão Publicar da 1ª linha
    enviava a comparação (achado do E2E de R38)."""
    import re

    aberto = 0
    for tag in re.findall(r"<(/?)form\b", html):
        aberto += -1 if tag else 1
        assert aberto in (0, 1), "formulário aninhado no histórico"
    assert aberto == 0


def _historico(client, contexto, cen):
    resp = client.get(f"/simulador/{contexto['cenarios'][cen]}/historico")
    assert resp.status_code == 200
    _sem_form_aninhado(resp.text)
    return resp.text


@then(parsers.parse('o histórico do cenário "{cen}" mostra "Com ressalva" na versão "{nome}"'))
def historico_mostra(client, contexto, cen, nome):
    html = _historico(client, contexto, cen)
    # o salvar-e-publicar envia a justificativa pelo campo que a rota lê
    assert re.search(r'<textarea name="justificativa"[^>]*data-testid="justificativa-ao-salvar"', html)
    assert f'data-testid="ressalva-versao-{_versao(nome).seq_projecao_versao}"' in html


@then(parsers.parse('o histórico do cenário "{cen}" não mostra "Com ressalva" na versão "{nome}"'))
def historico_nao_mostra(client, contexto, cen, nome):
    html = _historico(client, contexto, cen)
    assert f'data-testid="ressalva-versao-{_versao(nome).seq_projecao_versao}"' not in html


def _avisos(contexto, cen):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.relatorio.dfc_projecao import resolver_projecao

    seq = contexto["cenarios"][cen]
    _mapa, origem = resolver_projecao(seq, SimuladorCenario.query.get(seq).ano_base)
    return origem["avisos"]


@then(parsers.parse('o DFC do cenário "{cen}" avisa "{aviso}"'))
def dfc_avisa(contexto, cen, aviso):
    assert aviso.replace('\\"', '"') in _avisos(contexto, cen)


@then(parsers.parse('o DFC do cenário "{cen}" não tem aviso de ressalva'))
def dfc_sem_ressalva(contexto, cen):
    assert not [a for a in _avisos(contexto, cen) if "ressalva" in a]


@then(parsers.parse('a lista de propostas mostra a versão "{nome}" com ressalva "{texto}"'))
def propostas(client, nome, texto):
    from fluxocaixa.services.setor_previsao_service import listar_propostas

    v = _versao(nome)
    linha = [p for p in listar_propostas() if p["versao"].seq_projecao_versao == v.seq_projecao_versao]
    assert len(linha) == 1 and linha[0]["ressalva"]["justificativa"] == texto
    html = client.get("/previsao/propostas").text
    assert 'data-testid="ressalva-proposta"' in html and texto in html


@given(parsers.parse('a rubrica "{antiga}" só no plano de {ano_antigo:d} e a rubrica "{nova}" no plano de {ano:d}'))
def rubricas_dos_planos(contexto, antiga, ano_antigo, nova, ano):
    from fluxocaixa.services import qualificador_service

    contexto["rubricas"] = {
        antiga: qualificador_service.create_qualificador(antiga, f"Extinta {antiga}", num_ano_exercicio=ano_antigo),
        nova: qualificador_service.create_qualificador(nova, f"Vigente {nova}", num_ano_exercicio=ano),
    }


@given(parsers.parse('a versão "{nome}" publicada no cenário "{cen}" com {v1} em "{r1}" e {v2} em "{r2}" '
                     'em janeiro de {ano:d}'))
def versao_com_valores(contexto, nome, cen, v1, r1, v2, r2, ano):
    from decimal import Decimal

    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao
    from fluxocaixa.utils import relogio

    versao = ProjecaoVersao(seq_simulador_cenario=contexto["cenarios"][cen], nom_versao=nome, ind_publicado="S",
                            num_ano_base=ano, cod_periodicidade="MENSAL", dat_publicacao=relogio.agora(),
                            json_resumo="{}")
    _db().session.add(versao)
    _db().session.flush()
    for rubrica, valor in ((r1, v1), (r2, v2)):
        _db().session.add(ProjecaoValor(
            seq_projecao_versao=versao.seq_projecao_versao,
            seq_qualificador=contexto["rubricas"][rubrica].seq_qualificador,
            cod_tipo="C", ano=ano, num_periodo=1, val_projetado=Decimal(valor)))
    _db().session.commit()


@then(parsers.parse('o DFC do cenário "{cen}" projeta {valor} em "{nova}" e nada em "{antiga}"'))
def dfc_projeta(contexto, cen, valor, nova, antiga):
    from decimal import Decimal

    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.relatorio.dfc_projecao import resolver_projecao

    seq = contexto["cenarios"][cen]
    mapa, _origem = resolver_projecao(seq, SimuladorCenario.query.get(seq).ano_base)
    por_seq = {}
    for (s, _t, _m), v in mapa.items():
        por_seq[s] = por_seq.get(s, Decimal("0")) + v
    assert por_seq.get(contexto["rubricas"][nova].seq_qualificador) == Decimal(valor)
    assert contexto["rubricas"][antiga].seq_qualificador not in por_seq


@then(parsers.parse('o selo "Com ressalva" da versão "{nome}" traz a justificativa no título'))
def selo_titulo(client, contexto, nome):
    import re

    v = _versao(nome)
    html = client.get(f"/simulador/{v.seq_simulador_cenario}/historico").text
    selo = re.search(rf'<span[^>]*data-testid="ressalva-versao-{v.seq_projecao_versao}"[^>]*>(.*?)</span>',
                     html, re.S)
    assert selo and selo.group(1).strip() == "Com ressalva"
    justificativa = json.loads(v.json_resumo)["publicacao"]["justificativa"]
    assert f'title="{justificativa}"' in selo.group(0)


@then(parsers.parse('a ressalva da versão "{nome}" guarda as {n:d} rubricas aceitas'))
def guarda_todas(nome, n):
    assert len(_resumo(nome)["publicacao"]["rubricas_aceitas"]) == n


@then(parsers.parse('o histórico do cenário "{cen}" pede justificativa para a versão "{nome}" e mostra "{texto}"'))
def pede_justificativa(client, contexto, cen, nome, texto):
    html = _historico(client, contexto, cen)
    assert f'data-testid="justificativa-{_versao(nome).seq_projecao_versao}"' in html
    assert texto in html


@given(parsers.parse('a rubrica "{num}" do plano de {ano:d} com histórico em {ano_hist:d}'))
def rubrica_com_historico(num, ano, ano_hist):
    from datetime import date
    from decimal import Decimal

    from fluxocaixa.models import Movimento
    from fluxocaixa.services import qualificador_service
    from fluxocaixa.services.dominio_lancamento import TIPO_ENTRADA, resolver_origem, resolver_tipo

    q = qualificador_service.create_qualificador(num, f"Ressalva {num}", num_ano_exercicio=ano)
    _db().session.add(Movimento(
        dat_lancamento=date(ano_hist, 5, 10), seq_qualificador=q.seq_qualificador, val_lancamento=Decimal("100"),
        cod_tipo_lancamento=resolver_tipo(TIPO_ENTRADA).cod_tipo_lancamento,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento, cod_pessoa_inclusao=1,
        ind_status="A"))
    _db().session.commit()


@when(parsers.re(r'salvo e publico pela rota a versão "(?P<nome>[^"]+)" do cenário "(?P<cen>[^"]+)" '
                 r'com a justificativa "(?P<texto>[^"]*)"$'))
def salvo_publico_rota(contexto, client, nome, cen, texto):
    contexto["resp"] = client.post(
        f"/simulador/{contexto['cenarios'][cen]}/historico/salvar",
        data={"nom_versao": nome, "publicar": "S", "justificativa": texto},
        headers={"accept": "application/json"}, follow_redirects=False)
    contexto["erro"] = None


@then(parsers.parse('a rota responde 400 com uma mensagem que começa por "{inicio}"'))
def rota_400_inicio(contexto, inicio):
    resp = contexto["resp"]
    assert resp.status_code == 400 and resp.json()["detail"].startswith(inicio), resp.text[:300]


def test_publicar_rele_a_versao_sob_trava(app, _admin_pronto, monkeypatch):
    """Revisão R38: a versão é relida com FOR UPDATE depois da trava do
    cenário (no PostgreSQL, duas publicações simultâneas passariam ambas pelo
    "já publicada"). No SQLite só dá para conferir a chamada."""
    from fluxocaixa.models.base import db
    from fluxocaixa.services.projecao_versao_service import publicar_versao
    contexto = {"cenarios": {}}
    _limpar()
    try:
        cenario(contexto, "RES36 T", 2043)
        rascunho(contexto, "LT", 0, 0, "RES36 T")
        v = _versao("LT")
        chamadas = []
        original = db.session.refresh

        def espiao(obj, *a, **k):
            chamadas.append((type(obj).__name__, k.get("with_for_update")))
            return original(obj, *a, **k)

        monkeypatch.setattr(db.session, "refresh", espiao)
        publicar_versao(v.seq_projecao_versao, seq_simulador_cenario=v.seq_simulador_cenario, user_id=1)
        assert ("ProjecaoVersao", True) in chamadas
    finally:
        monkeypatch.undo()
        _limpar()
