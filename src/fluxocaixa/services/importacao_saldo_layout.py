"""Arquivo de saldo lido pela tela com um LAYOUT CADASTRADO (importacao-arquivos R17).

Change `importar-saldo-por-layout-cadastrado` (terceira parte da CH-23, porte
da leitura de vários arquivos da referência). "Layout cadastrado" = fonte de
extração ATIVA, de conector de arquivo e destino de saldo, com `json_layout`
— sem tabela nova; a tela mostra só o nome da fonte (nunca config).

- detecção pelo `header_esperado` (o modelo CSV é testado ANTES);
- o dia vem da data de referência do arquivo; sem ela (e sem coluna de data),
  do nome do arquivo segundo o padrão da fonte; data do nome diferente da de
  referência recusa o arquivo;
- o arquivo é lido pelo mesmo motor da extração (`parsear`): estrutura
  inválida recusa só aquele arquivo.
"""
import re
from datetime import date

from .validacao import RegraNegocioError


def _serve_de_layout(fonte) -> bool:
    """O MESMO predicado na lista e na escolha (a escolha forjada por seq não
    pode alcançar fonte de outro destino ou conector)."""
    from ..extracao import registry
    from ..models.extracao import DESTINO_SALDO_FUNDO

    conector = registry.obter(fonte.cod_tipo_conector)
    return (fonte.ind_status == "A" and fonte.cod_destino == DESTINO_SALDO_FUNDO
            and bool(fonte.json_layout) and getattr(conector, "layout_kind", None) == "ARQUIVO")


def carregar_layouts() -> list:
    """`[(fonte, sigla do sistema)]` das fontes que servem de layout, com o
    sistema de origem ATIVO — carregadas uma vez por envio."""
    from ..models import FonteExtracao, SistemaExterno

    sistemas = {s.seq_sistema_origem: s for s in SistemaExterno.query.all()}
    saida = []
    for fonte in FonteExtracao.query.filter_by(ind_status="A").order_by(FonteExtracao.nom_fonte):
        sistema = sistemas.get(fonte.seq_sistema_origem)
        if _serve_de_layout(fonte) and sistema is not None and sistema.ind_status == "A":
            saida.append((fonte, sistema.txt_sigla))
    return saida


def layouts_de_saldo() -> list:
    """Fontes que servem de layout para a tela: `[(seq, nome)]` — nada de
    config/credencial."""
    return [(fonte.seq_fonte_extracao, fonte.nom_fonte) for fonte, _ in carregar_layouts()]


def fonte_do_layout(seq: int):
    """`(fonte, sigla)` se a fonte serve de layout (mesmo predicado da lista,
    sistema ativo); senão `(None, None)`."""
    for fonte, sigla in carregar_layouts():
        if fonte.seq_fonte_extracao == seq:
            return fonte, sigla
    return None, None


def dia_do_nome(padrao: str | None, nome: str):
    """Data do nome do arquivo segundo o padrão da fonte (`{:%Y%m%d}` etc.):
    `date`, `None` (o nome não segue o padrão ou o padrão não tem data) ou a
    string do trecho quando ele não é uma data válida."""
    if not padrao or "{" not in padrao:
        return None
    inicio, _, resto = padrao.partition("{")
    formato, _, fim = resto.partition("}")
    formato = formato.lstrip(":")
    regex, ordem = "", []
    i = 0
    while i < len(formato):
        if formato[i] == "%" and i + 1 < len(formato) and formato[i + 1] in "Ymd":
            cod = formato[i + 1]
            regex += r"([0-9]{4})" if cod == "Y" else r"([0-9]{2})"
            ordem.append(cod)
            i += 2
        else:
            regex += re.escape(formato[i])
            i += 1
    if sorted(ordem) != ["Y", "d", "m"]:
        return None
    casado = re.fullmatch(re.escape(inicio) + regex + re.escape(fim), (nome or "").strip(),
                          re.IGNORECASE)
    if not casado:
        return None
    partes = dict(zip(ordem, (int(g) for g in casado.groups())))
    try:
        return date(partes["Y"], partes["m"], partes["d"])
    except ValueError:
        # só o trecho da data (como a referência), não o nome inteiro
        return "".join(casado.groups())


def ler_por_layout(nome: str, conteudo: bytes, fonte) -> tuple[list, list, date | None]:
    """`(linhas, avisos, data de referência)` — `RegraNegocioError` recusa o
    arquivo inteiro."""
    from pydantic import ValidationError

    from ..extracao.conector import ErroLinha, LinhaExtraida
    from ..extracao.parser_arquivo import LayoutArquivo, ParserArquivoError, parsear
    from .importacao_saldo_arquivos import ARQUIVO_VAZIO

    try:
        cfg = LayoutArquivo.model_validate(fonte.json_layout)
    except ValidationError:
        raise RegraNegocioError("O layout escolhido não está disponível.") from None
    config = fonte.json_config or {}
    padroes = [config.get("padrao_nome")] + [c.get("padrao_nome") for c in (config.get("alternativas") or [])
                                              if isinstance(c, dict)]
    padrao = padroes[0]
    do_nome = None
    for candidato in padroes:  # extracao R34: o nome pode ser de uma alternativa
        do_nome = dia_do_nome(candidato, nome)
        if do_nome is not None:
            break
    if isinstance(do_nome, str):
        raise RegraNegocioError(f"A data do nome do arquivo ({do_nome}) não é uma data válida.")
    try:
        itens = list(parsear(conteudo, fonte.json_layout, nome))
    except ParserArquivoError as exc:
        raise RegraNegocioError(str(exc)) from None
    linhas = [i for i in itens if isinstance(i, LinhaExtraida)]
    avisos = [i for i in itens if isinstance(i, ErroLinha) and i.aviso]
    erros = [i for i in itens if isinstance(i, ErroLinha) and not i.aviso]
    if not linhas and not avisos and not erros:
        raise RegraNegocioError(ARQUIVO_VAZIO)
    data_ref = linhas[0].dat_saldo if linhas and cfg.rotulo_data_referencia else None
    if cfg.rotulo_data_referencia and do_nome and data_ref and do_nome != data_ref:
        raise RegraNegocioError(
            f"A data do nome do arquivo ({do_nome:%d/%m/%Y}) é diferente da "
            f'"{cfg.rotulo_data_referencia}" do arquivo ({data_ref:%d/%m/%Y}).')
    mapeia_data = any(c.destino == "dat_saldo" for c in cfg.colunas)
    if not cfg.rotulo_data_referencia and not mapeia_data:
        # sem data no conteúdo, o dia vem do nome — sem ele, o saldo cairia em
        # "hoje" em silêncio
        if do_nome is None:
            raise RegraNegocioError(
                "O arquivo não traz a data do saldo: o nome deve seguir o padrão "
                f"da fonte ({padrao or 'sem padrão'}).")
        for linha in linhas:
            linha.dat_saldo = do_nome
        data_ref = do_nome
    return linhas + erros, avisos, data_ref


def detectar(conteudo: bytes, carregadas: list | None = None) -> list:
    """Fontes cujo layout RECONHECE o arquivo pelo `header_esperado`
    (deduplicadas por layout e sistema)."""
    from ..extracao.parser_arquivo import reconhece

    vistos, saida = set(), []
    for fonte, sigla in (carregadas if carregadas is not None else carregar_layouts()):
        if not reconhece(conteudo, fonte.json_layout):
            continue
        chave = (repr(sorted(fonte.json_layout.items())), sigla)
        if chave not in vistos:
            vistos.add(chave)
            saida.append(fonte)
    return saida
