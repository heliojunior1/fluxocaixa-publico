"""Anos oferecidos no DFC (relatorios R27, D10): os anos dos cenários ativos e o
ano selecionado entram na lista; o padrão da visão anual é escolhido ANTES,
só pelos anos com lançamento (senão abriria num ano futuro do cenário)."""
import json

import pytest

ANO_CENARIO = 2977


@pytest.fixture()
def cenario(app):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.models.base import db

    c = SimuladorCenario(nom_cenario="Cenário anos DFC", dsc_cenario="teste de anos",
                         ano_base=ANO_CENARIO, num_periodos=12, cod_periodicidade="MENSAL",
                         ind_status="A")
    db.session.add(c)
    db.session.commit()
    yield c
    db.session.rollback()
    db.session.delete(c)
    db.session.commit()


def _valor_js(html, nome):
    """Valor da `const` do script da página: JSON (`tojson`) ou string entre aspas simples."""
    bruto = html[html.index(f"const {nome} = "):].split(";\n", 1)[0].split("=", 1)[1].strip()
    return bruto.strip("'") if bruto.startswith("'") else json.loads(bruto)


def test_ano_do_cenario_e_ano_selecionado_entram_na_lista(client, cenario):
    html = client.post("/relatorios/dfc", data={"periodo": "ano", "mes_ano": "2988",
                                                 "grupo_saldo": "todas-as-contas"}).text
    anos = _valor_js(html, "availableYears")
    assert ANO_CENARIO in anos and 2988 in anos
    assert anos == sorted(anos, reverse=True)
    assert f'data-ano="{ANO_CENARIO}"' in html and f"Cenário anos DFC ({ANO_CENARIO})" in html


def test_padrao_da_anual_nao_e_o_ano_do_cenario(client, cenario):
    from fluxocaixa.services.relatorio.years_service import get_available_years

    com_lancamento = get_available_years()  # a mesma fonte da rota (lançamentos e pagamentos)
    html = client.post("/relatorios/dfc", data={"periodo": "ano", "grupo_saldo": "todas-as-contas"}).text
    esperado = str(com_lancamento[0]) if com_lancamento else None
    assert _valor_js(html, "dataSelecionada") == esperado
    assert esperado != str(ANO_CENARIO)
