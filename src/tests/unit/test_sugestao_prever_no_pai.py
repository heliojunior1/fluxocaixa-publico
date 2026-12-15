"""Aviso de série curta na visualização do cenário (previsao R30).

Com a R40 (CH-55a) a série de treino cobre o período carregado da perna; a
série curta é medida pelos meses COM VALOR. O bloco do template é
renderizado aqui, a partir do próprio arquivo."""
from pathlib import Path

from jinja2 import Environment

TEMPLATE = Path(__file__).resolve().parents[3] / "templates" / "simulador_visualizar.html"


def _bloco():
    texto = TEMPLATE.read_text(encoding="utf-8")
    inicio = texto.index("{% if series_info %}")
    fim = texto.index('data-testid="sugestao-prever-no-pai"', inicio)
    fim = texto.index("</div>", fim) + len("</div>")
    return Environment().from_string(texto[inicio:fim] + "{% endif %}")


def test_serie_curta_sugere_prever_no_pai():
    html = _bloco().render(series_info={"despesa": {"pontos": 8, "anos": [2031]}})
    assert 'data-testid="sugestao-prever-no-pai"' in html
    assert "8 mês(es) (2031)" in html


def test_serie_do_periodo_com_poucos_meses_com_valor_sugere():
    html = _bloco().render(series_info={"despesa": {"pontos": 36, "meses_com_valor": 1,
                                                    "anos": [2029, 2030, 2031]}})
    assert 'data-testid="sugestao-prever-no-pai"' in html


def test_serie_longa_nao_sugere():
    html = _bloco().render(series_info={"despesa": {"pontos": 36, "meses_com_valor": 20,
                                                    "anos": [2029, 2030, 2031]}})
    assert "sugestao-prever-no-pai" not in html
    assert "36 mês(es) (2029, 2030, 2031)" in html
