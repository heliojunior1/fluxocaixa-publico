"""Guarda do filtro de saldo do DFC (relatorios R26, D6): o rótulo da conta
é texto livre do cadastro e só entra na tela por `textContent`."""
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[3] / "templates" / "rel_dfc.html"


def test_rotulo_da_conta_entra_por_textcontent():
    texto = TEMPLATE.read_text(encoding="utf-8")
    trecho = texto[texto.index("function montarContasSaldo"):texto.index("function resumirContasSaldo")]
    assert "texto.textContent = c.rotulo" in trecho
    assert ".innerHTML =" not in trecho and "insertAdjacentHTML" not in trecho


def test_mapa_de_contas_vem_por_tojson():
    texto = TEMPLATE.read_text(encoding="utf-8")
    assert "const contasPorGrupo = {{ filtro_saldo.contas_por_grupo | tojson | safe }};" in texto
