"""O "hoje" da grade do DFC vem do relógio da aplicação (CH-34b, R31)."""
import re
from datetime import datetime, timezone
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[3] / "templates" / "rel_dfc.html"


def test_hoje_da_grade_e_o_do_relogio_da_aplicacao(client, relogio_fixo):
    relogio_fixo(datetime(2196, 6, 15, 15, 0, tzinfo=timezone.utc))
    html = client.get("/relatorios/dfc").text
    assert 'const hojeIso = "2196-06-15";' in html
    assert "const dataSelecionada = '2196-06';" in html


def test_a_tela_do_dfc_nao_usa_o_relogio_do_navegador():
    texto = TEMPLATE.read_text(encoding="utf-8")
    assert not re.search(r"new Date\(\s*\)|Date\.now\(", texto)


def test_mes_ano_e_ecoado_normalizado(client):
    html = client.post("/relatorios/dfc", data={"periodo": "mes", "mes_ano": "2196-6",
                                                 "grupo_saldo": "todas-as-contas"}).text
    assert "const dataSelecionada = '2196-06';" in html
