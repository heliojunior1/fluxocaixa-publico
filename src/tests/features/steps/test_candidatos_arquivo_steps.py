"""Steps BDD — candidatos ordenados no conector de arquivo (extracao R34). Massa fictícia."""
import html as html_mod
import os
import uuid
from datetime import date

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../extracao-configuravel/candidatos_arquivo.feature")

LAYOUT = {"separador": ";", "tem_header": True, "header_esperado": ["Conta", "Fundo", "Valor"],
          "colunas": [{"origem": 0, "destino": "num_conta"}, {"origem": 1, "destino": "cod_fundo"},
                      {"origem": 2, "destino": "val_saldo", "transformacao": "decimal"}]}
NOME_FONTE = "Arquivo candidatos R34"


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _app(app):
    yield
    from fluxocaixa.models import FonteExtracao
    from fluxocaixa.models.base import db

    db.session.rollback()
    fonte = FonteExtracao.query.filter_by(nom_fonte=NOME_FONTE).first()
    if fonte is not None:
        db.session.delete(fonte)
        db.session.commit()


def _raiz():
    return os.environ.get("EXTRACAO_PASTA_RAIZ", ".")


def _pasta(contexto, nome):
    # uuid, não id(contexto): o endereço do dict é reaproveitado entre cenários
    # e um cenário herdava as pastas (com arquivo) de outro
    base = contexto.setdefault("base", os.path.join(_raiz(), f"r34_{uuid.uuid4().hex}"))
    caminho = os.path.join(base, nome)
    os.makedirs(caminho, exist_ok=True)
    return caminho


def _arquivo(contexto, pasta, dia, conteudo=None):
    conteudo = conteudo or f"Conta;Fundo;Valor\n{pasta.upper()}-1;F1;10,00\n"
    with open(os.path.join(_pasta(contexto, pasta), f"ext_{dia:%Y%m%d}.csv"), "w", encoding="utf-8") as fh:
        fh.write(conteudo)


def _dia(texto):
    d, m, a = (int(x) for x in texto.split("/"))
    return date(a, m, d)


@given(parsers.parse('as pastas "{p1}" e "{p2}" com o arquivo do dia {dia} só na "{onde}"'))
def so_na(contexto, p1, p2, dia, onde):
    _pasta(contexto, p1)
    _pasta(contexto, p2)
    _arquivo(contexto, onde, _dia(dia))


@given(parsers.parse('o arquivo do dia {dia} também na "{onde}"'))
def tambem(contexto, dia, onde):
    _arquivo(contexto, onde, _dia(dia))


@given(parsers.parse('as pastas "{p1}" e "{p2}" com o arquivo do dia {dia} nas duas, o da "{ruim}" com cabeçalho errado'))
def nas_duas(contexto, p1, p2, dia, ruim):
    _arquivo(contexto, p1, _dia(dia), "Outra;Coisa\n1;2\n" if ruim == p1 else None)
    _arquivo(contexto, p2, _dia(dia))


@given(parsers.parse('as pastas "{p1}" e "{p2}" vazias'))
def vazias(contexto, p1, p2):
    _pasta(contexto, p1)
    _pasta(contexto, p2)


def _config(contexto, principal, alternativa):
    return {"protocolo": "PASTA_LOCAL", "diretorio": _pasta(contexto, principal),
            "padrao_nome": "ext_{:%Y%m%d}.csv",
            "alternativas": [{"diretorio": _pasta(contexto, alternativa), "padrao_nome": "ext_{:%Y%m%d}.csv"}]}


@when(parsers.parse('o conector lê o dia {dia} com a "{principal}" e a alternativa "{alternativa}"'))
def le(contexto, dia, principal, alternativa):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores.ftp_arquivo import ConectorFtpArquivo, ConfigFtpArquivo

    config = ConfigFtpArquivo.model_validate(_config(contexto, principal, alternativa)).model_dump()
    contexto["itens"] = list(ConectorFtpArquivo().extrair(config, LAYOUT, Janela(_dia(dia), _dia(dia))))


def _separar(contexto):
    from fluxocaixa.extracao.conector import ErroLinha, LinhaExtraida

    itens = contexto["itens"]
    return ([i for i in itens if isinstance(i, LinhaExtraida)],
            [i for i in itens if isinstance(i, ErroLinha) and i.aviso],
            [i for i in itens if isinstance(i, ErroLinha) and not i.aviso])


@then(parsers.parse('sai 1 linha do arquivo da "{pasta}" e o aviso "{texto}"'))
def uma_com_aviso(contexto, pasta, texto):
    linhas, avisos, erros = _separar(contexto)
    assert [x.num_conta for x in linhas] == [f"{pasta.upper()}-1"] and not erros
    assert [a.mensagem for a in avisos] == [texto]


@then(parsers.parse('sai 1 linha do arquivo da "{pasta}" e nenhum aviso'))
def uma_sem_aviso(contexto, pasta):
    linhas, avisos, erros = _separar(contexto)
    assert [x.num_conta for x in linhas] == [f"{pasta.upper()}-1"] and not avisos and not erros


@then(parsers.parse('sai só o erro do arquivo da "{pasta}"'))
def so_erro(contexto, pasta):
    linhas, avisos, erros = _separar(contexto)
    assert not linhas and not avisos and len(erros) == 1 and erros[0].dia_recusado


@then("não sai nada")
def nada(contexto):
    assert contexto["itens"] == []


def _recusada(config):
    from pydantic import ValidationError

    from fluxocaixa.extracao.conectores.ftp_arquivo import ConfigFtpArquivo

    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises((ValidationError, RegraNegocioError)):
        ConfigFtpArquivo.model_validate(config)


@then("a configuração com candidato repetido é recusada")
def repetido(contexto):
    base = _config(contexto, "principal", "reserva")
    base["alternativas"] = [{"diretorio": base["diretorio"], "padrao_nome": base["padrao_nome"]}]
    _recusada(base)


@then("a configuração que mistura padrão com data e nome fixo é recusada")
def mistura(contexto):
    base = _config(contexto, "principal", "reserva")
    base["alternativas"][0]["padrao_nome"] = "fixo.csv"
    _recusada(base)


@then(parsers.parse("a configuração com {n:d} alternativas é recusada"))
def muitas(contexto, n):
    base = _config(contexto, "principal", "reserva")
    base["alternativas"] = [{"diretorio": _pasta(contexto, f"p{i}"), "padrao_nome": "ext_{:%Y%m%d}.csv"}
                            for i in range(n)]
    _recusada(base)


@then('a alternativa com ".." no padrão é recusada')
def traversal(contexto):
    base = _config(contexto, "principal", "reserva")
    base["alternativas"][0]["padrao_nome"] = "../ext_{:%Y%m%d}.csv"
    _recusada(base)


@then("a alternativa com diretório fora da raiz de extração é recusada")
def fora_da_raiz(contexto):
    base = _config(contexto, "principal", "reserva")
    base["alternativas"][0]["diretorio"] = "/etc"
    _recusada(base)


@then("o teste de conexão falha quando a pasta da alternativa não existe")
def conexao_alternativa(contexto):
    from fluxocaixa.extracao.conectores.ftp_arquivo import ConectorFtpArquivo

    config = _config(contexto, "principal", "reserva")
    assert ConectorFtpArquivo().testar_conexao(config).ok
    config["alternativas"][0]["diretorio"] = os.path.join(_raiz(), "nao_existe_r34")
    resultado = ConectorFtpArquivo().testar_conexao(config)
    assert not resultado.ok and "nao_existe_r34" in resultado.mensagem


def _form(contexto, alternativas, nome=NOME_FONTE):
    from ..conftest_extracao import garantir_sistema_origem

    garantir_sistema_origem("SISR34")
    return {"nom_fonte": nome, "cod_tipo_conector": "FTP_ARQUIVO", "sigla_sistema": "SISR34",
            "protocolo": "PASTA_LOCAL", "diretorio": _pasta(contexto, "principal"),
            "padrao_nome": "ext_{:%Y%m%d}.csv", "alternativas": alternativas,
            "json_layout_raw": '{"header_esperado": ["Conta", "Fundo", "Valor"], "colunas": '
                               '[{"origem": 2, "destino": "val_saldo", "transformacao": "decimal"}]}'}


@when(parsers.parse('cadastro pela tela uma fonte de arquivo com a alternativa "{pasta}"'))
def cadastra(contexto, client, pasta):
    import json

    alternativas = json.dumps([{"diretorio": _pasta(contexto, pasta), "padrao_nome": "ext_{:%Y%m%d}.csv"}])
    resp = client.post("/extracao/fontes", data=_form(contexto, alternativas), follow_redirects=False)
    assert resp.status_code in (302, 303), resp.text[:300]


def _fonte():
    from fluxocaixa.models import FonteExtracao
    from fluxocaixa.models.base import db

    db.session.expire_all()
    return FonteExtracao.query.filter_by(nom_fonte=NOME_FONTE).one()


@then(parsers.parse("a fonte tem {n:d} alternativa"))
def tem(n):
    assert len(_fonte().json_config.get("alternativas") or []) == n


@then(parsers.parse('o formulário de edição traz a alternativa "{pasta}"'))
def form_edicao(contexto, client, pasta):
    html = html_mod.unescape(client.get(f"/extracao/fontes/{_fonte().seq_fonte_extracao}/editar").text)
    trecho = html.split('data-testid="config-alternativas"')[1].split("</textarea>")[0]
    assert _pasta(contexto, pasta) in trecho


@when("edito pela tela só o nome da fonte de arquivo")
def edita_nome(contexto, client):
    import json

    fonte = _fonte()
    form = _form(contexto, json.dumps(fonte.json_config["alternativas"]))
    resp = client.post(f"/extracao/fontes/{fonte.seq_fonte_extracao}/editar", data=form,
                       follow_redirects=False)
    assert resp.status_code in (302, 303), resp.text[:300]


@when(parsers.parse('edito pela tela a fonte com as alternativas "{texto}"'))
def edita_invalido(contexto, client, texto):
    fonte = _fonte()
    resp = client.post(f"/extracao/fontes/{fonte.seq_fonte_extracao}/editar", data=_form(contexto, texto),
                       headers={"Accept": "text/html"}, follow_redirects=True)
    contexto["html"] = html_mod.unescape(resp.text)


@then(parsers.parse('a edição é recusada com "{texto}"'))
def recusada(contexto, texto):
    assert texto in contexto["html"]


@then(parsers.parse('o dia do nome "{nome}" sai pelo padrão da alternativa'))
def dia_alternativa(contexto, nome):
    from types import SimpleNamespace

    from fluxocaixa.services.importacao_saldo_layout import ler_por_layout

    layout = {"header_esperado": ["Conta", "Fundo", "Valor"],
              "colunas": [{"origem": 0, "destino": "num_conta"}, {"origem": 1, "destino": "cod_fundo"},
                          {"origem": 2, "destino": "val_saldo", "transformacao": "decimal"}]}
    fonte = SimpleNamespace(json_layout=layout, nom_fonte="F", json_config={
        "padrao_nome": "ext_{:%Y%m%d}.csv", "alternativas": [{"diretorio": "x", "padrao_nome": "alt_{:%Y%m%d}.csv"}]})
    linhas, _, data_ref = ler_por_layout(nome, b"Conta;Fundo;Valor\n1;F;1,00\n", fonte)
    assert data_ref == date(2063, 3, 1) and linhas[0].dat_saldo == date(2063, 3, 1)



# --- revisão ------------------------------------------------------------------------

@given(parsers.parse('as pastas "{p1}", "{p2}" e "{p3}" com o arquivo do dia {dia} nas duas alternativas, cada uma no seu padrão'))
def duas_alternativas(contexto, p1, p2, p3, dia):
    _pasta(contexto, p1)
    d = _dia(dia)
    for pasta in (p2, p3):
        with open(os.path.join(_pasta(contexto, pasta), f"{pasta}_{d:%Y%m%d}.csv"), "w", encoding="utf-8") as fh:
            fh.write(f"Conta;Fundo;Valor\n{pasta.upper()}-1;F1;10,00\n")


@when(parsers.parse('o conector lê o dia {dia} com a "{principal}" e as alternativas "{a1}" e "{a2}"'))
def le_duas(contexto, dia, principal, a1, a2):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores.ftp_arquivo import ConectorFtpArquivo, ConfigFtpArquivo

    config = {"protocolo": "PASTA_LOCAL", "diretorio": _pasta(contexto, principal),
              "padrao_nome": "ext_{:%Y%m%d}.csv",
              "alternativas": [{"diretorio": _pasta(contexto, a), "padrao_nome": a + "_{:%Y%m%d}.csv"}
                               for a in (a1, a2)]}
    config = ConfigFtpArquivo.model_validate(config).model_dump()
    contexto["itens"] = list(ConectorFtpArquivo().extrair(config, LAYOUT, Janela(_dia(dia), _dia(dia))))


@when(parsers.parse('o conector lê o dia {dia} com a "{principal}" falhando por erro de leitura e a alternativa "{alt}"'))
def le_com_falha(contexto, dia, principal, alt, monkeypatch):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores import ftp_arquivo

    config = ftp_arquivo.ConfigFtpArquivo.model_validate(_config(contexto, principal, alt)).model_dump()
    original = ftp_arquivo._BACKENDS["PASTA_LOCAL"]
    pasta_principal = config["diretorio"]

    def backend(cfg, nome):
        if cfg["diretorio"] == pasta_principal:
            raise PermissionError("sem permissão de leitura na principal")
        return original(cfg, nome)

    monkeypatch.setitem(ftp_arquivo._BACKENDS, "PASTA_LOCAL", backend)
    try:
        contexto["itens"] = list(ftp_arquivo.ConectorFtpArquivo().extrair(
            config, LAYOUT, Janela(_dia(dia), _dia(dia))))
        contexto["falha"] = None
    except PermissionError as exc:
        contexto["falha"] = str(exc)


@then(parsers.parse('a leitura falha com o erro da "{pasta}"'))
def falha(contexto, pasta):
    assert contexto["falha"] == f"sem permissão de leitura na {pasta}"


@then(parsers.parse('o padrão "{padrao}" é recusado como inválido'))
def padrao_invalido(contexto, padrao):
    base = _config(contexto, "principal", "reserva")
    base["padrao_nome"] = padrao
    base["alternativas"] = []
    _recusada(base)


@then("a alternativa igual à principal com barra no fim é recusada como repetida")
def repetida_barra(contexto):
    base = _config(contexto, "principal", "reserva")
    base["alternativas"] = [{"diretorio": base["diretorio"] + "/", "padrao_nome": base["padrao_nome"]}]
    _recusada(base)


@then("uma fonte FTP aceita diretório remoto fora da raiz local")
def ftp_remoto():
    from fluxocaixa.extracao.conectores.ftp_arquivo import ConfigFtpArquivo

    config = ConfigFtpArquivo.model_validate({
        "protocolo": "FTP", "host": "ftp.exemplo.com.br", "diretorio": "/extratos",
        "padrao_nome": "ext_{:%Y%m%d}.csv",
        "alternativas": [{"diretorio": "/extratos/alt", "padrao_nome": "alt_{:%Y%m%d}.csv"}]})
    assert config.alternativas[0].diretorio == "/extratos/alt"
    # repetido também no remoto, mesmo com a barra final
    _recusada({"protocolo": "FTP", "host": "ftp.exemplo.com.br", "diretorio": "/extratos",
               "padrao_nome": "ext_{:%Y%m%d}.csv",
               "alternativas": [{"diretorio": "/extratos/", "padrao_nome": "ext_{:%Y%m%d}.csv"}]})


@then("pela tela, alternativas que não são lista em JSON são recusadas")
def nao_lista():
    from fluxocaixa.services.extracao_service import montar_config_do_form
    from fluxocaixa.services.validacao import RegraNegocioError

    for texto in ("null", "{}", '"abc"', "[" * 50_000):
        with pytest.raises(RegraNegocioError):
            montar_config_do_form(None, "FTP_ARQUIVO", {"alternativas": texto})
    assert "alternativas" not in montar_config_do_form(None, "FTP_ARQUIVO", {"alternativas": "  "})
