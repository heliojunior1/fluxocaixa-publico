"""Guarda estrutural: nenhum template carrega recurso de origem externa.

Spec controle-acesso R11 (change higiene-de-codigo-aberto). O teste anterior
da R11 lia só o `base.html`, e cinco relatórios continuaram carregando o
Chart.js de CDN — bloqueado pela CSP, mas a um afrouxamento da política de
voltar a executar código de terceiro em sessão autenticada.

Regex sobre o texto bruto, não parser HTML: os templates são Jinja e não são
HTML válido antes de renderizar. Link de navegação (`<a href>`) não executa
nada e fica fora.
"""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
TEMPLATES = RAIZ / "templates"

_EXTERNO = r"(?:https?:|wss?:)?//"
_ASPAS = r"[\"']?"
# Atributo pode estar noutra linha (`<script\n    src=...`) e sem aspas: os
# padrões rodam sobre o arquivo INTEIRO, e a linha reportada é a do atributo.
_TAGS_COM_SRC = r"script|img|iframe|source|video|audio|embed|track"
_PADROES = [
    re.compile(rf"<(?:{_TAGS_COM_SRC})\b[^>]*?\b(?:src|srcset|poster)\s*=\s*{_ASPAS}{_EXTERNO}", re.I | re.S),
    re.compile(rf"<link\b[^>]*?\bhref\s*=\s*{_ASPAS}{_EXTERNO}", re.I | re.S),
    re.compile(rf"<object\b[^>]*?\bdata\s*=\s*{_ASPAS}{_EXTERNO}", re.I | re.S),
    re.compile(rf"@import\s+(?:url\()?\s*{_ASPAS}{_EXTERNO}", re.I),
    re.compile(rf"url\(\s*{_ASPAS}{_EXTERNO}", re.I),
]


def recursos_externos(arquivo: Path) -> list[str]:
    texto = arquivo.read_text(encoding="utf-8")
    linhas = texto.splitlines()
    achados = set()
    for padrao in _PADROES:
        for casado in padrao.finditer(texto):
            numero = texto.count("\n", 0, casado.end()) + 1
            achados.add((numero, f"{arquivo}:{numero}: {linhas[numero - 1].strip()}"))
    return [texto_achado for _, texto_achado in sorted(achados)]


def _amostra(tmp_path, conteudo: str) -> Path:
    arquivo = tmp_path / "tela.html"
    arquivo.write_text(conteudo, encoding="utf-8")
    return arquivo


def test_script_externo_e_apontado_com_arquivo_e_linha(tmp_path):
    arquivo = _amostra(tmp_path, '{% extends "base.html" %}\n<script src="https://exemplo.org/lib.js"></script>\n')
    achados = recursos_externos(arquivo)
    assert len(achados) == 1 and f"{arquivo}:2:" in achados[0]


def test_estilo_fonte_imagem_e_origem_sem_esquema_sao_apontados(tmp_path):
    arquivo = _amostra(tmp_path, (
        '<link rel="stylesheet" href="https://exemplo.org/a.css">\n'
        "<style>@import url('https://exemplo.org/fonte.css');</style>\n"
        '<img src="//exemplo.org/logo.png">\n'
        '<script src="//exemplo.org/b.js"></script>\n'
        "<div style=\"background: url('https://exemplo.org/f.png')\"></div>\n"
    ))
    assert len(recursos_externos(arquivo)) == 5


def test_atributo_em_outra_linha_sem_aspas_e_tags_de_midia_sao_apontados(tmp_path):
    arquivo = _amostra(tmp_path, (
        "<script\n    defer\n    src=\"https://exemplo.org/c.js\"></script>\n"
        "<script src=https://exemplo.org/d.js></script>\n"
        '<iframe src="https://exemplo.org/painel"></iframe>\n'
        '<video poster="https://exemplo.org/capa.png"></video>\n'
        '<img srcset="https://exemplo.org/a.png 2x">\n'
        '<object data="https://exemplo.org/doc.pdf"></object>\n'
    ))
    achados = recursos_externos(arquivo)
    assert len(achados) == 6
    assert f"{arquivo}:3:" in achados[0]  # linha do atributo, não da tag


def test_navegacao_externa_e_recurso_local_nao_sao_apontados(tmp_path):
    arquivo = _amostra(tmp_path, (
        '<a href="https://exemplo.org/documentacao">Documentação</a>\n'
        "<script src=\"{{ url_for('static', path='vendor/chart.umd.min.js') }}\"></script>\n"
        '<link rel="stylesheet" href="/static/vendor/inter.css">\n'
    ))
    assert recursos_externos(arquivo) == []


def test_nenhum_template_carrega_recurso_externo():
    achados = []
    for arquivo in sorted(TEMPLATES.rglob("*.html")):
        achados += recursos_externos(arquivo)
    assert not achados, (
        "Template carregando recurso de origem externa — sirva a cópia de "
        "static/vendor/ (controle-acesso R11):\n" + "\n".join(achados))
