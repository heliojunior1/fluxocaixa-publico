"""Guarda anti-regressão do escape de HTML dinâmico (spec relatorios R21).

Change: escapar-html-dinamico-relatorios.

No espírito de `test_completude_permissoes.py` (rota sem `requer(...)` derruba a
suíte) e de `test_costura_valor_com_sinal.py` (leitura crua da coluna de valor
fora da allow-list derruba a suíte).

Por que a guarda é a parte que não pode faltar: o defeito não estava num
template, estava em SETE. Isso não é sete descuidos — é a ausência de um
mecanismo que torne o descuido visível.
"""
import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[3] / "templates"

# Campos que carregam texto de CADASTRO (livre, digitado pelo usuário).
# Casar por nome conhecido, e não por qualquer interpolação: escapar número
# formatado ou classe CSS seria ruído, e guarda ruidosa é guarda que alguém
# desliga.
CAMPOS_DE_TEXTO = (
    "dsc_",
    "descricao",
    "nome",
    "name",
    "label",
    "mensagem",
    "titulo",  # title montado com nome de banco/conta (relatorios R25)
    # change corrigir-xss-em-templates: mensagem do servidor, resposta de fonte
    # externa na prévia e identificadores de cadastro também são texto
    "detail",
    "motivo",
    "rotulo",
    "nom_",
    "num_",
    "cod_",
    "origem",
    "perna",
)

# Funções locais que devolvem HTML já escapado por dentro (conferido em cada uma).
FUNCOES_QUE_ESCAPAM = ("opcoesTermo(", "opcoesOperador(", "optionsHtml(")

# `${...}` cujo conteúdo cita um campo de texto e NÃO passa por escHtml.
_INTERPOLACAO = re.compile(r"\$\{([^}]*)\}")


def _linhas_de_risco(texto: str) -> list[tuple[int, str]]:
    """Interpolações de texto de cadastro dentro de trecho que vira HTML."""
    achados = []
    em_html = False
    for numero, linha in enumerate(texto.splitlines(), start=1):
        # Heurística de contexto: a atribuição a innerHTML (ou o acúmulo de uma
        # string que será atribuída) abre um bloco de construção de HTML.
        if re.search(r"(innerHTML\s*=|innerHTML\s*\+=|\w*[Hh]tml\s*\+?=)", linha):
            em_html = True
        if em_html and ("`;" in linha or linha.strip() == "`" or "';" in linha):
            achados.extend(_conferir(numero, linha))
            em_html = False
            continue
        if em_html:
            achados.extend(_conferir(numero, linha))
    return achados


def _conferir(numero: int, linha: str) -> list[tuple[int, str]]:
    fora = []
    for expressao in _INTERPOLACAO.findall(linha):
        if "escHtml" in expressao or expressao.strip().startswith(FUNCOES_QUE_ESCAPAM):
            continue
        alvo = expressao.lower()
        if any(campo in alvo for campo in CAMPOS_DE_TEXTO):
            fora.append((numero, expressao.strip()))
    return fora


def test_guarda_enxerga_os_templates():
    """Guarda que varre zero arquivo passa sempre — e é pior que guarda nenhuma.

    Sem esta verificação, mover a pasta de templates ou errar o `parents[n]`
    deixaria o teste verde para sempre, exatamente enquanto deixa de proteger.
    """
    arquivos = list(TEMPLATES.glob("*.html"))
    assert len(arquivos) > 20, (
        f"a guarda encontrou só {len(arquivos)} template(s) em {TEMPLATES} — "
        "o caminho está errado e a verificação está vazia")


def test_texto_de_cadastro_nao_entra_cru_em_innerhtml():
    ofensas = {}
    for arquivo in sorted(TEMPLATES.glob("*.html")):
        achados = _linhas_de_risco(arquivo.read_text(encoding="utf-8"))
        if achados:
            ofensas[arquivo.name] = achados

    assert not ofensas, (
        "Texto de cadastro interpolado em HTML sem `escHtml` "
        "(spec relatorios R21):\n"
        + "\n".join(
            f"  {nome}:{linha} → ${{{expr}}}"
            for nome, achados in ofensas.items()
            for linha, expr in achados
        )
        + "\n\nUse `escHtml(...)` (static/js/seguranca.js) na interpolação."
    )


def test_tojson_nao_vai_dentro_de_atributo_entre_aspas_duplas():
    """`tojson` não escapa aspas duplas: dentro de `onclick="..."` (ou outro
    atributo entre aspas duplas) o JSON fecha o atributo — quebra o handler e
    abre XSS com texto de cadastro. Use `data-*="{{ v }}"` (autoescape) e leia
    por `dataset`; JSON em `data-*` só com `|tojson` E autoescape do Jinja
    (o Jinja escapa o resultado do filtro dentro de `{{ }}`)."""
    import re
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[3] / "templates"
    padrao = re.compile(r'\son\w+="[^"]*\{\{[^}]*\|\s*tojson[^}]*\}\}')
    achados = [
        f"{arquivo.name}:{n}: {linha.strip()}"
        for arquivo in sorted(raiz.rglob("*.html"))
        for n, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), 1)
        if padrao.search(linha)
    ]
    assert not achados, "\n".join(achados)


def test_tojson_em_atributo_entre_aspas_tem_forceescape():
    """`tojson` não escapa aspas duplas (só < > & '): dentro de atributo entre
    aspas duplas o JSON fecha o atributo e o `JSON.parse(dataset...)` quebra —
    a edição de fórmula ficou assim desde a troca do `onclick` por `data-*`.
    `|tojson|forceescape` vira `&#34;`, que o navegador devolve no dataset."""
    import re
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[3] / "templates"
    padrao = re.compile(r'="\{\{[^}]*\|tojson(?![^}]*forceescape)[^}]*\}\}"')
    ofensores = [f"{p.name}:{n}" for p in raiz.rglob("*.html")
                 for n, linha in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                 if padrao.search(linha)]
    assert not ofensores, ofensores


# controle-acesso R29 (change corrigir-xss-em-templates): atributo de evento
# não recebe dado. O navegador decodifica `&#39;` no atributo ANTES de rodar o
# JavaScript, então `onclick="f('{{ x|e }}')"` executa o que vier em `x`.
_ATRIBUTO_DE_EVENTO = re.compile(r"""(?<![\w-])on[a-z]+\s*=\s*(["'])(.*?)\1""", re.IGNORECASE | re.DOTALL)
_EVENTO_SEM_ASPAS = re.compile(r"""(?<![\w-])on[a-z]+\s*=\s*([^\s"'>][^\s>]*)""", re.IGNORECASE)
# dado no valor: template, interpolação JS, concatenação ou aspa escapada
_DADO = re.compile(r"\{\{|\{%|\$\{|\+|\\[\"']")
_OUTRAS_FORMAS = re.compile(
    r"""href\s*=\s*["']\s*javascript:|setAttribute\(\s*["']on""", re.IGNORECASE)
JS_ESTATICO = TEMPLATES.parent / "src" / "fluxocaixa" / "static" / "js"


def eventos_com_dado(texto: str) -> list[tuple[int, str]]:
    """No texto INTEIRO (o atributo pode quebrar linha), com a linha onde começa."""
    def linha(pos):
        return texto.count("\n", 0, pos) + 1

    achados = [(linha(m.start()), " ".join(m.group(0).split())[:80])
               for m in _ATRIBUTO_DE_EVENTO.finditer(texto) if _DADO.search(m.group(2))]
    achados += [(linha(m.start()), m.group(0)[:80]) for m in _EVENTO_SEM_ASPAS.finditer(texto)
                if _DADO.search(m.group(1))]
    achados += [(linha(m.start()), m.group(0)[:80]) for m in _OUTRAS_FORMAS.finditer(texto)]
    return sorted(set(achados))


def _arquivos_de_interface():
    yield from sorted(TEMPLATES.rglob("*.html"))
    yield from sorted(p for p in JS_ESTATICO.glob("*.js"))


def test_guarda_de_evento_acusa_dado_no_atributo():
    amostra = ('<button onclick="editar(\'{{ o.nome|e }}\')">\n'
               '<form onsubmit="return confirm(\'Inativar {% if x %}…\')">\n'
               "html += `<a onclick=\"usar('${p.nome}')\">`;\n"
               '<button onclick="abrir()" data-nome="{{ o.nome }}">\n'
               "<button onclick='abrirTermo({{ {\"a\": 1,\n   \"b\": t.nome} | tojson }})'>\n"
               "html += '<a onclick=\"usar(\\'' + p.nome + '\\')\">';\n"
               "<button onclick=abrir({{ o.seq }})>\n"
               "<a href=\"javascript:f('{{ x }}')\">\n"
               "el.setAttribute('onclick', 'f(' + x + ')');\n"
               '<button onclick="goToPage(1)" data-onclick="{{ x }}">\n')
    assert [n for n, _ in eventos_com_dado(amostra)] == [1, 2, 3, 5, 7, 8, 9, 10]  # a 11 (data-onclick) não


def test_nenhum_atributo_de_evento_recebe_dado():
    ofensas = {arquivo.name: achados for arquivo in _arquivos_de_interface()
               if (achados := eventos_com_dado(arquivo.read_text(encoding="utf-8")))}
    assert not ofensas, (
        "Atributo de evento com dado (controle-acesso R29) — use data-* e listener:\n"
        + "\n".join(f"  {nome}:{linha} → {trecho}" for nome, achados in ofensas.items()
                    for linha, trecho in achados))



def test_todo_data_chamar_esta_na_lista_do_despachante():
    """O despachante só chama funções da lista fechada (seguranca.js)."""
    js = (JS_ESTATICO / "seguranca.js").read_text(encoding="utf-8")
    bloco = js[js.index("var ACOES = {"):js.index("};", js.index("var ACOES = {"))]
    permitidas = set(re.findall(r"(\w+):\s*1", bloco))
    usadas = {m for arquivo in TEMPLATES.rglob("*.html")
              for m in re.findall(r'data-chamar="(\w+)"', arquivo.read_text(encoding="utf-8"))}
    assert usadas and usadas <= permitidas, sorted(usadas - permitidas)
