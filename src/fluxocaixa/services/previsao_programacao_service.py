"""Previsão pela programação de desembolso (previsao R47, CH-39b).

Regras do método `PROGRAMACAO` que não dependem do motor de marcações:
normalização da configuração, filtro das linhas da grade das cotas
(`programacao_service.grade`, por CÓDIGO), totais mensais com o fator e os
textos de lacuna e aviso. Porte do método pela programação financeira da
referência, com os nomes do público (cota de desembolso, órgão, qualificador).
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .validacao import RegraNegocioError

PROGRAMACAO = 'PROGRAMACAO'
ROTULO = 'Programação de desembolso'

MSG_ORGAOS = ("Informe os órgãos a incluir ou os órgãos a excluir da programação: "
              "só uma das duas listas.")
MSG_FATOR = "O fator de execução da programação deve ser maior que 0 e no máximo 2."
MSG_LISTA = "Informe uma lista em {rotulo}."
MSG_LISTA_LONGA = "Informe no máximo {maximo} códigos em {rotulo}."
MSG_CODIGO_LONGO = "Código longo demais em {rotulo}: use no máximo {maximo} caracteres."
MSG_DESCENDENTE = ("{outra} tem método próprio ({sigla}) e fica fora do total da programação "
                   "de desembolso de {no}: a programação vai para as demais folhas de {no} e "
                   "{outra} é projetado por fora.")
MAXIMO_CODIGOS = 200
MAXIMO_CARACTERES = 30
MSG_PADRAO_DA_PERNA = (
    "O método Programação de desembolso só pode ser marcado em qualificadores de despesa: "
    "a programação não cobre toda a despesa e não serve como método padrão da perna.")
MSG_SEM_CRONOGRAMA = (
    "O cronograma da programação de desembolso para {ano} ainda não foi cadastrado. As "
    "rubricas marcadas com Programação de desembolso ficam sem valor até lá; recalcule ou "
    "publique nova versão depois do cadastro.")
MSG_SEM_VALOR = ("Sem valores na programação de desembolso para {ano} com os filtros de "
                 "{no} ({descricao}).")
MSG_MESES_ZERADOS = ("A programação de desembolso de {no} não tem valor em {meses} de {ano}: "
                     "esses meses ficam sem projeção pela programação.")
MSG_SEM_REALIZADO = ("Nenhuma folha do bloco tem realizado para ratear a programação de "
                     "desembolso: o total não foi projetado.")
MSG_SEM_REALIZADO_AVISO = "Bloco {no}: " + MSG_SEM_REALIZADO
MSG_HORIZONTE = ("A programação de desembolso lida é a de {ano}: os meses dos anos seguintes "
                 "repetem o cronograma de {ano}.")

#: chave da configuração → rótulo nas mensagens
LISTAS = (
    ('qualificadores', 'qualificadores'),
    ('fontes', 'fontes'),
    ('orgaos', 'órgãos a incluir'),
    ('orgaos_excluidos', 'órgãos a excluir'),
)

MESES = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto',
         'setembro', 'outubro', 'novembro', 'dezembro')

_CENTAVO = Decimal('0.01')
_FATOR = Decimal('0.0001')
_UM = Decimal('1')
_DOIS = Decimal('2')


def _lista(valor, rotulo: str, orgao: bool = False) -> list[str]:
    """Códigos em texto, com strip, sem brancos, ordenados e sem repetição.
    Órgão numérico perde os zeros à esquerda (a grade usa `str(cod_orgao)`)."""
    if valor in (None, ''):
        return []
    if isinstance(valor, str):
        valor = valor.split(',')
    if not isinstance(valor, (list, tuple, set)):
        raise RegraNegocioError(MSG_LISTA.format(rotulo=rotulo))
    codigos = set()
    for item in valor:
        if isinstance(item, (list, tuple, set, dict)):
            raise RegraNegocioError(MSG_LISTA.format(rotulo=rotulo))
        texto = str(item).strip() if item is not None else ''
        if not texto:
            continue
        if len(texto) > MAXIMO_CARACTERES:
            raise RegraNegocioError(MSG_CODIGO_LONGO.format(rotulo=rotulo, maximo=MAXIMO_CARACTERES))
        if orgao and texto.isdigit():
            texto = str(int(texto))
        codigos.add(texto)
    if len(codigos) > MAXIMO_CODIGOS:
        raise RegraNegocioError(MSG_LISTA_LONGA.format(rotulo=rotulo, maximo=MAXIMO_CODIGOS))
    return sorted(codigos)


def fator(config: dict) -> Decimal:
    """Fator de execução da configuração já normalizada (ausente = 1)."""
    bruto = (config or {}).get('fator_execucao')
    return _UM if bruto in (None, '') else Decimal(str(bruto))


def normalizar(config: dict | None) -> dict:
    """Valida e normaliza a configuração (R47): só as chaves usadas, listas
    ordenadas e sem repetição, vazias omitidas, fator omitido quando 1."""
    config = dict(config or {})
    saida = {}
    for chave, rotulo in LISTAS:
        codigos = _lista(config.get(chave), rotulo, orgao=chave.startswith('orgaos'))
        if codigos:
            saida[chave] = codigos
    if saida.get('orgaos') and saida.get('orgaos_excluidos'):
        raise RegraNegocioError(MSG_ORGAOS)
    bruto = config.get('fator_execucao')
    if bruto not in (None, ''):
        try:
            valor = Decimal(str(bruto).strip().replace(',', '.'))
            # quantizado ANTES de validar: 1e-400 não vira 0.0 gravado
            valor = valor.quantize(_FATOR, rounding=ROUND_HALF_UP) if valor.is_finite() else valor
        except (InvalidOperation, ValueError):
            raise RegraNegocioError(MSG_FATOR)
        if not valor.is_finite() or valor <= 0 or valor > _DOIS:
            raise RegraNegocioError(MSG_FATOR)
        if valor != _UM:
            saida['fator_execucao'] = float(valor)
    return saida


def aceita(config: dict, linha: tuple) -> bool:
    """A linha `(mes, qualificador, fonte, orgao, valor)` entra no filtro?
    Casamento EXATO por código; lista vazia = todos."""
    _mes, qualificador, fonte, orgao, _valor = linha
    if config.get('qualificadores') and qualificador not in config['qualificadores']:
        return False
    if config.get('fontes') and fonte not in config['fontes']:
        return False
    if config.get('orgaos') and orgao not in config['orgaos']:
        return False
    return orgao not in (config.get('orgaos_excluidos') or ())


def totais(linhas: list, config: dict) -> dict[int, Decimal]:
    """{mês 1..12: Σ das linhas aceitas × fator}, em centavos (HALF_UP) mês
    a mês; mês sem linha = zero."""
    soma = {m: Decimal('0') for m in range(1, 13)}
    for linha in linhas:
        if aceita(config, linha):
            soma[linha[0]] += Decimal(linha[4])
    f = fator(config)
    return {m: (v * f).quantize(_CENTAVO, rounding=ROUND_HALF_UP) for m, v in soma.items()}


def descricao(config: dict) -> str:
    """"qualificadores 2.1; fontes todas; órgãos exceto 999001"."""
    qualificadores = ', '.join(config.get('qualificadores') or ()) or 'todos'
    fontes = ', '.join(config.get('fontes') or ()) or 'todas'
    if config.get('orgaos'):
        orgaos = ', '.join(config['orgaos'])
    elif config.get('orgaos_excluidos'):
        orgaos = 'exceto ' + ', '.join(config['orgaos_excluidos'])
    else:
        orgaos = 'todos'
    return f"qualificadores {qualificadores}; fontes {fontes}; órgãos {orgaos}"


def _curta(codigos: list[str], limite: int = 5) -> str:
    """"1, 2, 3, 4, 5 +3" — o rótulo da árvore não cresce com a lista."""
    resto = len(codigos) - limite
    return ', '.join(codigos[:limite]) + (f" +{resto}" if resto > 0 else '')


def rotulo(config: dict) -> str:
    """Resumo curto para a árvore ("Programação de desembolso · órgãos 1, 2 · fator 0,90")."""
    partes = [ROTULO]
    if config.get('qualificadores'):
        partes.append('qualificadores ' + _curta(config['qualificadores']))
    if config.get('fontes'):
        partes.append('fontes ' + _curta(config['fontes']))
    if config.get('orgaos'):
        partes.append('órgãos ' + _curta(config['orgaos']))
    if config.get('orgaos_excluidos'):
        partes.append('exceto ' + _curta(config['orgaos_excluidos']))
    if config.get('fator_execucao') is not None:
        partes.append(f"fator {float(config['fator_execucao']):.2f}".replace('.', ','))
    return ' · '.join(partes)


def lista_de_meses(meses: list[int]) -> str:
    """"novembro e dezembro"; "janeiro, março e maio"."""
    nomes = [MESES[m - 1] for m in sorted(meses)]
    if len(nomes) == 1:
        return nomes[0]
    return ', '.join(nomes[:-1]) + ' e ' + nomes[-1]


# ---------------------------------------------------------------------------
# CH-39c (R48): prévia com aderência e dupla contagem
# ---------------------------------------------------------------------------

MSG_SO_DESPESA = "O método Programação de desembolso só vale para qualificadores de despesa."
MSG_ADERENCIA_SEM_MES = "O ano {ano} ainda não tem mês encerrado: não há aderência a medir."
MSG_ADERENCIA_SEM_PROGRAMACAO = ("Sem programação de desembolso em {ano} com esses filtros: "
                                 "não há como medir a aderência.")
MSG_CRUZAM = ("Atenção: as marcações de programação de desembolso de {a} e {b} podem alcançar "
              "as mesmas cotas: confira os filtros para não contar o valor duas vezes.")
MSG_EM_COMUM = ("As marcações de programação de desembolso de {a} e {b} alcançam as mesmas "
                "cotas de {ano} ({valor} em comum no ano): o valor pode estar contado duas vezes.")
MSG_OPCOES_ANO_ANTERIOR = "Sem cronograma em {ano}: as opções vêm de {anterior}."
MSG_MAIS_AVISOS = "… e mais {n} aviso(s)."
MAXIMO_AVISOS_NA_TELA = 20
ATENCAO = "Atenção: "

_QUATRO = Decimal('0.0001')


def moeda(valor) -> str:
    """"R$ 5.000,00" (pt-BR, espaço comum)."""
    texto = f"{Decimal(valor):,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')
    return f"R$ {texto}"


def meses_encerrados(ano: int, hoje=None) -> int:
    """12 se o ano já encerrou; até o último mês encerrado no ano corrente;
    0 no futuro (como na referência)."""
    from ..utils import relogio

    ano_fim, mes_fim = relogio.ultimo_mes_encerrado(hoje)
    if ano < ano_fim:
        return 12
    if ano == ano_fim:
        return mes_fim
    return 0


def _listas_cruzam(x, y) -> bool:
    return not x or not y or bool(set(x) & set(y))


def _orgaos_cruzam(a: dict, b: dict) -> bool:
    inc_a, exc_a = set(a.get('orgaos') or ()), set(a.get('orgaos_excluidos') or ())
    inc_b, exc_b = set(b.get('orgaos') or ()), set(b.get('orgaos_excluidos') or ())
    if inc_a and inc_b:
        return bool(inc_a & inc_b)
    if inc_a and inc_a <= exc_b:
        return False
    if inc_b and inc_b <= exc_a:
        return False
    return True


def podem_cruzar(a: dict, b: dict) -> bool:
    """Os filtros PODEM alcançar a mesma cota? (porte da referência; o
    qualificador vazio cruza com tudo, como a fonte — divergência D4)."""
    return (_listas_cruzam(a.get('qualificadores'), b.get('qualificadores'))
            and _listas_cruzam(a.get('fontes'), b.get('fontes'))
            and _orgaos_cruzam(a, b))


def em_comum(linhas: list, a: dict, b: dict) -> Decimal:
    """Σ das cotas aceitas pelos DOIS filtros, sem o fator."""
    return sum((Decimal(linha[4]) for linha in linhas if aceita(a, linha) and aceita(b, linha)),
               Decimal('0'))


def previa(simulador, qualificador, config_bruta: dict | None, hoje=None) -> dict:
    """R48: o que a marcação calcularia, sem gravar. Mesma normalização e
    recusas da gravação; projetado com o fator; aderência no ano anterior ao
    ano-base, sem o fator, até o último mês encerrado."""
    from .metodo_qualificador_service import _Realizado, folhas_sob, perna_do_qualificador
    from .programacao_service import grade

    from .metodo_qualificador_service import validar_no_do_cenario

    validar_no_do_cenario(simulador, qualificador)   # mesma validação da gravação
    if perna_do_qualificador(qualificador) != 'D':
        raise RegraNegocioError(MSG_SO_DESPESA)
    config = normalizar(config_bruta)
    ano = simulador.ano_base
    saida = {'ano': ano, 'configuracao': config, 'descricao': descricao(config)}

    linhas = grade(ano)['linhas']
    if not linhas:
        saida['motivo_lacuna'] = MSG_SEM_CRONOGRAMA.format(ano=ano)
    else:
        mensal = totais(linhas, config)
        if not any(mensal.values()):
            saida['motivo_lacuna'] = MSG_SEM_VALOR.format(
                ano=ano, no=qualificador.num_qualificador, descricao=descricao(config))
        else:
            saida['mensal'] = {m: float(v) for m, v in mensal.items()}
            saida['anual'] = float(sum(mensal.values()))

    ano_aderencia = ano - 1
    meses = meses_encerrados(ano_aderencia, hoje)
    aderencia = {'ano': ano_aderencia, 'meses': meses}
    if not meses:
        aderencia['motivo'] = MSG_ADERENCIA_SEM_MES.format(ano=ano_aderencia)
    else:
        sem_fator = {k: v for k, v in config.items() if k != 'fator_execucao'}
        cronograma = totais(grade(ano_aderencia)['linhas'], sem_fator)
        programado = sum(cronograma[m] for m in range(1, meses + 1))
        if not programado:
            aderencia['motivo'] = MSG_ADERENCIA_SEM_PROGRAMACAO.format(ano=ano_aderencia)
        else:
            seqs = [f.seq_qualificador for f in folhas_sob(qualificador)]
            serie = _Realizado().mensal_conjunto(seqs, ano_aderencia) if seqs else {}
            realizado = sum(Decimal(str(serie.get(m, 0.0))) for m in range(1, meses + 1))
            aderencia.update({
                'programado': float(programado), 'realizado': float(realizado),
                'razao': float((realizado / programado).quantize(_QUATRO, rounding=ROUND_HALF_UP)),
            })
    saida['aderencia'] = aderencia
    return saida


def _ancestrais(qualificador) -> list:
    saida, no, vistos = [], qualificador.pai if qualificador else None, set()
    while no is not None and no.seq_qualificador not in vistos:
        saida.append(no)
        vistos.add(no.seq_qualificador)
        no = no.pai
    return saida


def _sigla(marcacao) -> str:
    from .metodo_qualificador_service import MODELO, config_da_marcacao

    if marcacao.cod_metodo == MODELO:
        return config_da_marcacao(marcacao).get('modelo') or MODELO
    return marcacao.cod_metodo


def avisos_da_gravacao(seq_simulador_cenario: int, seq_qualificador: int) -> list[str]:
    """R48: avisos não bloqueantes depois de gravar a marcação do nó —
    filtros que podem cruzar com outra marcação PROGRAMACAO não aninhada, e
    descendente com método próprio (nos dois sentidos)."""
    from .metodo_qualificador_service import carregar_marcacoes, config_da_marcacao

    marcacoes = carregar_marcacoes(seq_simulador_cenario)
    gravada = marcacoes.get(seq_qualificador)
    if gravada is None or gravada.qualificador is None:
        return []
    avisos = []
    acima = {q.seq_qualificador for q in _ancestrais(gravada.qualificador)}
    codigo = gravada.qualificador.num_qualificador
    if gravada.cod_metodo == PROGRAMACAO:
        config = config_da_marcacao(gravada)
        for outra in sorted(marcacoes.values(),
                            key=lambda m: m.qualificador.num_qualificador if m.qualificador else ''):
            if outra.seq_qualificador == seq_qualificador or outra.qualificador is None:
                continue
            abaixo = seq_qualificador in {q.seq_qualificador for q in _ancestrais(outra.qualificador)}
            outro_codigo = outra.qualificador.num_qualificador
            if abaixo:
                avisos.append(ATENCAO + MSG_DESCENDENTE.format(
                    outra=outro_codigo, sigla=_sigla(outra), no=codigo))
            elif (outra.cod_metodo == PROGRAMACAO and outra.seq_qualificador not in acima
                  and podem_cruzar(config, config_da_marcacao(outra))):
                a, b = sorted((codigo, outro_codigo))
                avisos.append(MSG_CRUZAM.format(a=a, b=b))
    for ancestral in _ancestrais(gravada.qualificador):
        acima_marcacao = marcacoes.get(ancestral.seq_qualificador)
        if acima_marcacao is not None and acima_marcacao.cod_metodo == PROGRAMACAO:
            avisos.append(ATENCAO + MSG_DESCENDENTE.format(
                outra=codigo, sigla=_sigla(gravada), no=ancestral.num_qualificador))
    return avisos
