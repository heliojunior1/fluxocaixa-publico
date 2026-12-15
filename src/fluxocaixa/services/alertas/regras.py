"""Regras de alerta: manter, descrever, avaliar e testar (alertas R4–R9, CH-41a).

Porte da implementação de referência, com as mensagens literais. A avaliação (`avaliar`) é a mesma que
a conferência da 41b usará; aqui ela serve ao "testar antes de salvar".
"""
import re
from sqlalchemy import func

from datetime import date
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace

from ...auth.contexto import cod_pessoa_atual
from ...models.base import db
from ...utils import relogio
from ..validacao import RegraNegocioError
from . import calendario, catalogo
from .formatador import formatar
from .indicadores import Alvo, Apuracao, SemDado, alvo_da_regra, apurar

MAX_NOME = 100
MAX_EMAIL = 254

MSG_NOME = "Informe o nome da regra."
MSG_NOME_LONGO = f"O nome da regra deve ter no máximo {MAX_NOME} caracteres."
MSG_INDICADOR = "Informe o indicador."
MSG_INDICADOR_NAO_ENCONTRADO = "Indicador não encontrado."
MSG_ALVO = {'CONTA': "Informe a conta bancária.", 'FUNDO': "Informe o fundo.",
            'CARGA': "Informe a carga.", 'RUBRICA': "Informe a rubrica."}
MSG_ALVO_NAO_SERVE = "O alvo informado não serve para este indicador."
MSG_CONTA = "Conta bancária não encontrada."
MSG_GRUPO = "Grupo de contas não encontrado."
MSG_FUNDO = "Fundo não encontrado."
MSG_CARGA = "Fonte de extração não encontrada."
MSG_RUBRICA = "Rubrica não encontrada no plano de qualificadores do exercício."
MSG_VALOR = "Informe o valor da condição."
MSG_IPCA = "Este indicador não pode ser comparado ao IPCA."
MSG_METAS = "Informe ao menos uma meta com data."
MSG_META_INCOMPLETA = "Informe a data e o valor de cada meta."
MSG_META_REPETIDA = "Há duas metas com a mesma data."
MSG_CENARIO = "Informe o cenário de previsão."
MSG_CENARIO_NAO_ENCONTRADO = "Cenário de previsão não encontrado."
MSG_CENARIO_SEM_VERSAO = "O cenário escolhido não tem versão publicada."
MSG_DIA_SEMANA = "O dia da semana deve ficar entre segunda e sexta."
MSG_DIA_MES = "O dia do mês deve ficar entre 1 e 28."
MSG_VIGENCIA = "O fim da vigência deve ser depois do início."
MSG_NOME_REPETIDO = "Já existe uma regra ativa com este nome."
MSG_INATIVA_NAO_ALTERA = "Regra inativa não pode ser alterada: reative-a antes."
MSG_JUSTIFICATIVA = "Informe a justificativa."
MSG_JA_INATIVA = "A regra já está inativa."
MSG_JA_ATIVA = "A regra já está ativa."
MSG_INDICADOR_INATIVO = "O indicador desta regra está inativo."
MSG_NAO_ENCONTRADA = "Regra de alerta não encontrada."
MSG_EMAIL = "E-mail inválido: {email}."
MSG_OPERADOR = "Informe o operador da condição."
MSG_PERIODICIDADE = "Informe a periodicidade da conferência."
MSG_SEVERIDADE = "Informe a severidade."

OPERADORES = {'MENOR': 'menor que', 'MENOR_IGUAL': 'menor ou igual a',
              'MAIOR': 'maior que', 'MAIOR_IGUAL': 'maior ou igual a'}
SEVERIDADES = {1: 'Informativo', 2: 'Atenção', 3: 'Crítico'}
REPETICOES = {'P': 'só na primeira vez', '7': 'de novo a cada 7 dias', 'S': 'a cada conferência'}
#: indicadores que aceitam comparação com o IPCA (os de variação — 41a2)
ACEITAM_IPCA = frozenset({'REC_VAR_ANO', 'DESP_VAR_ANO'})
#: indicadores que exigem cenário de previsão (os de execução — 41a2)
EXIGEM_CENARIO = frozenset({'REC_PREV_REAL', 'DESP_PREV_REAL', 'EST_REC_ANO', 'EST_DESP_ANO',
                            'CAIXA_MIN_PROJ', 'FOLGA_COLCHAO_PROJ'})

# e-mail como a referência: parte local comum, domínio com rótulos não vazios
_EMAIL = re.compile(r'^[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)*\.[a-z]{2,}$')
MAX_DESTINATARIOS = 50
MSG_DESTINATARIOS = f"Informe no máximo {MAX_DESTINATARIOS} destinatários."
MSG_JUSTIFICATIVA_LONGA = "A justificativa deve ter no máximo 500 caracteres."
MAX_INTEIRO = 2 ** 31 - 1
MAX_VALOR = Decimal('1E16')
_MILHAR = re.compile(r'^-?\d{1,3}(\.\d{3})+$')

VIOLADA, DENTRO, SEM_DADO, ANTES_DA_META, FORA_DA_VIGENCIA = (
    'VIOLADA', 'DENTRO_DO_LIMITE', 'SEM_DADO', 'ANTES_DA_META', 'FORA_DA_VIGENCIA')


# ---------------------------------------------------------------- utilidades

def _texto(valor) -> str:
    return '' if valor is None else str(valor).strip()


def _inteiro(valor):
    texto = _texto(valor)
    if not texto:
        return None
    # isdecimal + faixa: "²" e inteiros gigantes não chegam ao banco (500)
    sinal, corpo = ('-', texto[1:]) if texto.startswith('-') else ('', texto)
    # len antes do int(): acima de 4300 dígitos o próprio int() levanta ValueError
    if (not corpo.isdecimal() or not corpo.isascii() or len(corpo) > 10
            or abs(int(sinal + corpo)) > MAX_INTEIRO):
        raise RegraNegocioError(f"Valor inválido: {texto}.")
    return int(sinal + corpo)


def _decimal(valor):
    texto = _texto(valor).replace(' ', '')
    if not texto:
        return None
    if ',' in texto:
        texto = texto.replace('.', '').replace(',', '.')
    elif _MILHAR.match(texto):   # "1.000" e "500.000" são milhar, não decimal
        texto = texto.replace('.', '')
    try:
        numero = Decimal(texto)
        if not numero.is_finite() or abs(numero) >= MAX_VALOR:
            raise InvalidOperation
        numero = numero.quantize(Decimal('0.01'))
        if abs(numero) >= MAX_VALOR:   # o arredondamento pode passar do limite da coluna
            raise InvalidOperation
        return numero
    except InvalidOperation:
        raise RegraNegocioError(f"Valor inválido: {_texto(valor)}.")


def _data(valor):
    if valor in (None, ''):
        return None
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(_texto(valor))
    except ValueError:
        raise RegraNegocioError(f"Data inválida: {_texto(valor)}.")


def normalizar_emails(bruto) -> list[str]:
    """Destinatários opcionais (divergência declarada): minúsculas, sem
    repetidos, até 254 caracteres, separados por vírgula, ponto e vírgula,
    espaço ou quebra de linha."""
    if bruto in (None, ''):
        return []
    itens = bruto if isinstance(bruto, (list, tuple)) else re.split(r'[,;\s]+', str(bruto))
    saida = []
    for item in itens:
        email = _texto(item).lower()
        if not email:
            continue
        if len(email) > MAX_EMAIL or not _EMAIL.match(email):
            raise RegraNegocioError(MSG_EMAIL.format(email=_texto(item)))
        if email not in saida:
            saida.append(email)
    if len(saida) > MAX_DESTINATARIOS:
        raise RegraNegocioError(MSG_DESTINATARIOS)
    return saida


# ------------------------------------------------------------------ validação

def _indicador(dados):
    from ...models.motor_alerta import AlertaMetrica

    chave = dados.get('seq_indicador_alerta') or dados.get('cod_indicador')
    if chave in (None, ''):
        raise RegraNegocioError(MSG_INDICADOR)
    texto = str(chave).strip()
    if texto.isdecimal() and texto.isascii():
        seq = int(texto) if len(texto) <= 10 else MAX_INTEIRO + 1
        indicador = db.session.get(AlertaMetrica, seq) if seq <= MAX_INTEIRO else None
    else:
        indicador = AlertaMetrica.query.filter_by(cod_indicador=texto).first()
    # como a referência: indicador inativo é "não encontrado"
    if indicador is None or indicador.ind_status != 'A':
        raise RegraNegocioError(MSG_INDICADOR_NAO_ENCONTRADO)
    return indicador


def _validar_alvo(indicador, dados) -> dict:
    from ...models import DomicilioBancario, FundoInvestimento, AgrupamentoConta

    alvo = {k: _inteiro(dados.get(k)) for k in
            ('seq_conta', 'seq_grupo_conta', 'seq_fundo', 'cod_rubrica_raiz', 'seq_fonte_extracao')}
    informados = {k for k, v in alvo.items() if v is not None}
    tipo = catalogo.alvo_do_indicador(indicador.cod_indicador) if indicador.ind_sistema == 'S' else None
    aceitos = {None: set(), 'CONTA': {'seq_conta', 'seq_grupo_conta'}, 'FUNDO': {'seq_fundo'},
               'RUBRICA': {'cod_rubrica_raiz'}, 'CARGA': {'seq_fonte_extracao'}}[tipo]
    if informados - aceitos or len(informados) > 1:
        raise RegraNegocioError(MSG_ALVO_NAO_SERVE)
    if tipo is not None and not informados:
        raise RegraNegocioError(MSG_ALVO[tipo])
    if alvo['seq_conta'] is not None and db.session.get(DomicilioBancario, alvo['seq_conta']) is None:
        raise RegraNegocioError(MSG_CONTA)
    if alvo['seq_grupo_conta'] is not None and db.session.get(AgrupamentoConta, alvo['seq_grupo_conta']) is None:
        raise RegraNegocioError(MSG_GRUPO)
    if alvo['seq_fundo'] is not None and db.session.get(FundoInvestimento, alvo['seq_fundo']) is None:
        raise RegraNegocioError(MSG_FUNDO)
    if alvo['seq_fonte_extracao'] is not None:
        from ...models.extracao import FonteExtracao

        if db.session.get(FonteExtracao, alvo['seq_fonte_extracao']) is None:
            raise RegraNegocioError(MSG_CARGA)
    if alvo['cod_rubrica_raiz'] is not None:
        rubrica = _rubrica_do_exercicio(alvo['cod_rubrica_raiz'])
        natureza = catalogo.NATUREZA_DO_ALVO.get(indicador.cod_indicador)
        # como a referência: rubrica de outra natureza é "não encontrada"
        if rubrica is None or (natureza and not rubrica.num_qualificador.strip().startswith(natureza)):
            raise RegraNegocioError(MSG_RUBRICA)
    return alvo


def _rubrica_do_exercicio(raiz: int):
    """O qualificador da raiz no plano do exercício corrente — o alvo é a
    RAIZ, que atravessa a abertura de exercício (R5)."""
    from .execucao import no_da_raiz

    # o MESMO nó que o cálculo usa (mais alto, depois menor código)
    return no_da_raiz(raiz, relogio.hoje().year)


def _validar_cenario(indicador, dados) -> dict:
    from ...models import SimuladorCenario
    from ...repositories import projecao_versao_repository as repo

    seq = _inteiro(dados.get('seq_simulador_cenario'))
    if indicador.cod_indicador not in EXIGEM_CENARIO:
        # como na referência: quem não usa cenário não o guarda
        return {'seq_simulador_cenario': None, 'cod_versao_cenario': None}
    if seq is None:
        raise RegraNegocioError(MSG_CENARIO)
    if db.session.get(SimuladorCenario, seq) is None:
        raise RegraNegocioError(MSG_CENARIO_NAO_ENCONTRADO)
    if not repo.tem_versao_publicada(seq):
        raise RegraNegocioError(MSG_CENARIO_SEM_VERSAO)
    versao = _texto(dados.get('cod_versao_cenario')).upper() or 'U'
    if versao not in ('U', 'P'):
        raise RegraNegocioError(f"Valor inválido: {versao}.")
    return {'seq_simulador_cenario': seq, 'cod_versao_cenario': versao}


def _validar_comparacao(indicador, dados) -> dict:
    forma = _texto(dados.get('cod_forma_comparacao')).upper() or 'V'
    if forma not in ('V', 'I', 'M'):
        raise RegraNegocioError(f"Valor inválido: {forma}.")
    metas = []
    valor = None
    if forma == 'V':
        valor = _decimal(dados.get('val_referencia'))
        if valor is None:
            raise RegraNegocioError(MSG_VALOR)
    elif forma == 'I':
        if indicador.cod_indicador not in ACEITAM_IPCA:
            raise RegraNegocioError(MSG_IPCA)
    else:
        brutas = dados.get('metas') or []
        if not brutas:
            raise RegraNegocioError(MSG_METAS)
        vistas = set()
        for meta in brutas:
            dia = _data(meta.get('dat_meta') if isinstance(meta, dict) else meta[0])
            val = _decimal(meta.get('val_meta') if isinstance(meta, dict) else meta[1])
            if dia is None or val is None:
                raise RegraNegocioError(MSG_META_INCOMPLETA)
            if dia in vistas:
                raise RegraNegocioError(MSG_META_REPETIDA)
            vistas.add(dia)
            metas.append((dia, val))
        metas.sort()
    return {'cod_forma_comparacao': forma, 'val_referencia': valor, 'metas': metas}


def _validar_agenda(dados) -> dict:
    periodicidade = _texto(dados.get('cod_periodicidade')).upper()
    if periodicidade not in ('D', 'S', 'M', 'Q'):
        raise RegraNegocioError(MSG_PERIODICIDADE)
    dia = _inteiro(dados.get('num_dia_periodicidade'))
    if periodicidade == 'S' and (dia is None or not 1 <= dia <= 5):
        raise RegraNegocioError(MSG_DIA_SEMANA)
    if periodicidade == 'M' and (dia is None or not 1 <= dia <= 28):
        raise RegraNegocioError(MSG_DIA_MES)
    inicio, fim = _data(dados.get('dat_inicio_vigencia')), _data(dados.get('dat_fim_vigencia'))
    if inicio and fim and fim < inicio:   # vigência de um dia vale (referência)
        raise RegraNegocioError(MSG_VIGENCIA)
    return {'cod_periodicidade': periodicidade,
            'num_dia_periodicidade': dia if periodicidade in ('S', 'M') else None,
            'dat_inicio_vigencia': inicio, 'dat_fim_vigencia': fim}


def validar(dados: dict, seq_regra: int | None = None) -> dict:
    """Valida e normaliza a regra (sem gravar). Ordem e mensagens da referência."""
    if seq_regra is not None and not 0 < seq_regra <= MAX_INTEIRO:
        raise RegraNegocioError(MSG_NAO_ENCONTRADA)
    nome = ' '.join(_texto(dados.get('nom_regra')).split())   # sem quebra de linha (vai ao assunto do e-mail)
    if not nome:
        raise RegraNegocioError(MSG_NOME)
    if len(nome) > MAX_NOME:
        raise RegraNegocioError(MSG_NOME_LONGO)
    indicador = _indicador(dados)
    alvo = _validar_alvo(indicador, dados)
    operador = _texto(dados.get('cod_operador')).upper()
    if operador not in OPERADORES:
        raise RegraNegocioError(MSG_OPERADOR)
    comparacao = _validar_comparacao(indicador, dados)
    cenario = _validar_cenario(indicador, dados)
    agenda = _validar_agenda(dados)
    severidade = _inteiro(dados.get('num_severidade'))
    if severidade not in SEVERIDADES:
        raise RegraNegocioError(MSG_SEVERIDADE)
    # padrões da referência: repetir a cada 7 dias e avisar a normalização
    repeticao = _texto(dados.get('cod_repeticao_aviso')).upper() or '7'
    if repeticao not in REPETICOES:
        raise RegraNegocioError(f"Valor inválido: {repeticao}.")
    avisa = _texto(dados.get('ind_avisa_normalizacao')).upper()
    emails = normalizar_emails(dados.get('emails'))
    _exigir_nome_livre(nome, seq_regra)
    return {'nom_regra': nome, 'indicador': indicador, **alvo, 'cod_operador': operador,
            **comparacao, **cenario, **agenda, 'num_severidade': severidade,
            'cod_repeticao_aviso': repeticao,
            'ind_avisa_normalizacao': 'N' if avisa in ('N', 'OFF', '0', 'FALSE') else 'S',
            'emails': emails}


def _exigir_nome_livre(nome: str, seq_regra: int | None) -> None:
    from ...models.motor_alerta import AlertaCriterio

    consulta = AlertaCriterio.query.filter(func.lower(AlertaCriterio.nom_regra) == nome.lower(),
                                        AlertaCriterio.ind_status == 'A')
    if seq_regra is not None:
        consulta = consulta.filter(AlertaCriterio.seq_regra_alerta != seq_regra)
    if consulta.first() is not None:
        raise RegraNegocioError(MSG_NOME_REPETIDO)


# ------------------------------------------------------------------ gravação

def _proxima(normal: dict, hoje: date) -> date:
    inicio = max(hoje, normal['dat_inicio_vigencia'] or hoje)
    return calendario.primeira_a_partir_de(normal['cod_periodicidade'], normal['num_dia_periodicidade'], inicio)


def _aplicar(regra, normal: dict, hoje: date) -> None:
    from ...models.motor_alerta import AlertaDestinatario, AlertaLimiar

    regra.nom_regra = normal['nom_regra']
    regra.seq_indicador_alerta = normal['indicador'].seq_indicador_alerta
    for campo in ('seq_conta', 'seq_grupo_conta', 'seq_fundo', 'cod_rubrica_raiz', 'seq_fonte_extracao',
                  'cod_operador', 'cod_forma_comparacao', 'val_referencia', 'seq_simulador_cenario',
                  'cod_versao_cenario', 'cod_periodicidade', 'num_dia_periodicidade',
                  'dat_inicio_vigencia', 'dat_fim_vigencia', 'num_severidade', 'cod_repeticao_aviso',
                  'ind_avisa_normalizacao'):
        setattr(regra, campo, normal[campo])
    # reconcilia EM LUGAR: trocar a coleção inteira fazia o INSERT do novo
    # antes do DELETE do órfão e violava as únicas (409 ao manter um e-mail)
    metas = dict(normal['metas'])
    for meta in list(regra.metas):
        if meta.dat_meta in metas:
            meta.val_meta = metas.pop(meta.dat_meta)
        else:
            regra.metas.remove(meta)
    regra.metas.extend(AlertaLimiar(dat_meta=d, val_meta=v) for d, v in sorted(metas.items()))
    emails = list(normal['emails'])
    for destino in list(regra.destinos):
        if destino.txt_email in emails:
            emails.remove(destino.txt_email)
        else:
            regra.destinos.remove(destino)
    regra.destinos.extend(AlertaDestinatario(txt_email=e) for e in emails)
    agenda = (normal['cod_periodicidade'], normal['num_dia_periodicidade'], normal['dat_inicio_vigencia'])
    # só recalcula se a agenda mudou ou se não há próxima (como a referência)
    if getattr(regra, '_agenda_anterior', None) != agenda or regra.dat_proxima_conferencia is None:
        regra.dat_proxima_conferencia = _proxima(normal, hoje)


def criar(dados: dict):
    from ...models.motor_alerta import AlertaCriterio

    normal = validar(dados)
    regra = AlertaCriterio(ind_status='A', cod_pessoa_inclusao=cod_pessoa_atual())
    _aplicar(regra, normal, relogio.hoje())
    db.session.add(regra)
    db.session.commit()
    return regra


def obter(seq_regra: int):
    from ...models.motor_alerta import AlertaCriterio

    regra = db.session.get(AlertaCriterio, seq_regra) if seq_regra and 0 < seq_regra <= MAX_INTEIRO else None
    if regra is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADA)
    return regra


def alterar(seq_regra: int, dados: dict):
    regra = obter(seq_regra)
    if regra.ind_status != 'A':
        raise RegraNegocioError(MSG_INATIVA_NAO_ALTERA)
    normal = validar(dados, seq_regra)
    regra._agenda_anterior = (regra.cod_periodicidade, regra.num_dia_periodicidade, regra.dat_inicio_vigencia)
    _aplicar(regra, normal, relogio.hoje())
    regra.dat_alteracao = relogio.hoje()
    regra.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return regra


def inativar(seq_regra: int, justificativa: str):
    regra = obter(seq_regra)
    texto = _texto(justificativa)
    if not texto:
        raise RegraNegocioError(MSG_JUSTIFICATIVA)
    if len(texto) > 500:
        raise RegraNegocioError(MSG_JUSTIFICATIVA_LONGA)
    if regra.ind_status != 'A':
        raise RegraNegocioError(MSG_JA_INATIVA)
    regra.ind_status = 'I'
    regra.dsc_justificativa_inativacao = texto
    regra.dat_alteracao = relogio.hoje()
    regra.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return regra


def reativar(seq_regra: int):
    regra = obter(seq_regra)
    if regra.ind_status == 'A':
        raise RegraNegocioError(MSG_JA_ATIVA)
    if regra.indicador.ind_status != 'A':
        raise RegraNegocioError(MSG_INDICADOR_INATIVO)
    _exigir_nome_livre(regra.nom_regra, regra.seq_regra_alerta)
    regra.ind_status = 'A'
    regra.dsc_justificativa_inativacao = None
    hoje = relogio.hoje()
    regra.dat_proxima_conferencia = calendario.primeira_a_partir_de(
        regra.cod_periodicidade, regra.num_dia_periodicidade, max(hoje, regra.dat_inicio_vigencia or hoje))
    regra.dat_alteracao = hoje
    regra.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return regra


def listar(situacao: str | None = 'ativo') -> list:
    from ...models.motor_alerta import AlertaCriterio

    consulta = AlertaCriterio.query
    if situacao == 'ativo':
        consulta = consulta.filter_by(ind_status='A')
    elif situacao == 'inativo':
        consulta = consulta.filter(AlertaCriterio.ind_status != 'A')
    return consulta.order_by(func.lower(AlertaCriterio.nom_regra)).all()


# ------------------------------------------------------------------- texto

def rotulo_do_alvo(regra) -> str | None:
    from ...models import DomicilioBancario, FundoInvestimento, AgrupamentoConta

    if regra.seq_conta:
        conta = db.session.get(DomicilioBancario, regra.seq_conta)
        return f"conta {conta.cod_banco}/{conta.num_agencia}/{conta.num_conta}" if conta else None
    if regra.seq_grupo_conta:
        grupo = db.session.get(AgrupamentoConta, regra.seq_grupo_conta)
        return f"grupo {grupo.dsc_grupo_conta}" if grupo else None
    if regra.seq_fundo:
        fundo = db.session.get(FundoInvestimento, regra.seq_fundo)
        return f"fundo {fundo.cod_fundo}" if fundo else None
    if regra.seq_fonte_extracao:
        from ...models.extracao import FonteExtracao

        fonte = db.session.get(FonteExtracao, regra.seq_fonte_extracao)
        return f"carga {fonte.nom_fonte}" if fonte else None
    if regra.cod_rubrica_raiz:
        q = _rubrica_do_exercicio(regra.cod_rubrica_raiz)
        return f"rubrica {q.num_qualificador} {q.dsc_qualificador}" if q else "rubrica fora do plano do exercício"
    return None


def _referencia_texto(regra, unidade: str) -> str:
    if regra.cod_forma_comparacao == 'I':
        return "o IPCA de 12 meses"
    if regra.cod_forma_comparacao == 'M':
        metas = '; '.join(f"{formatar(m.val_meta, unidade)} até {m.dat_meta.strftime('%d/%m/%Y')}"
                          for m in regra.metas)
        return f"a meta de cada data ({metas})"
    return formatar(regra.val_referencia, unidade)


def _agenda_texto(regra) -> str:
    if regra.cod_periodicidade == 'D':
        return 'todo dia'
    if regra.cod_periodicidade == 'S':
        dia = calendario.DIAS_DA_SEMANA[regra.num_dia_periodicidade - 1]
        return f"toda {dia}"
    if regra.cod_periodicidade == 'M':
        return f"todo dia {regra.num_dia_periodicidade} do mês"
    return 'no fechamento de cada quadrimestre'


def _vigencia_texto(regra) -> str:
    fmt = (lambda d: d.strftime('%d/%m/%Y'))
    if regra.dat_inicio_vigencia and regra.dat_fim_vigencia:
        return f", de {fmt(regra.dat_inicio_vigencia)} a {fmt(regra.dat_fim_vigencia)}"
    if regra.dat_inicio_vigencia:
        return f", a partir de {fmt(regra.dat_inicio_vigencia)}"
    if regra.dat_fim_vigencia:
        return f", até {fmt(regra.dat_fim_vigencia)}"
    return ''


def texto(regra) -> str:
    """Descrição da regra em português (porte da referência)."""
    from ...models import SimuladorCenario

    indicador = regra.indicador
    alvo = rotulo_do_alvo(regra)
    sujeito = f"{indicador.nom_indicador} — {alvo}" if alvo else indicador.nom_indicador
    cenario = ''
    if regra.seq_simulador_cenario:
        s = db.session.get(SimuladorCenario, regra.seq_simulador_cenario)
        qual = 'primeira' if regra.cod_versao_cenario == 'P' else 'última'
        cenario = f", pela {qual} versão publicada do {s.nom_cenario if s else 'cenário'}"
    return (f"Avisar {len(regra.destinos)} destinatário(s) quando {sujeito} for "
            f"{OPERADORES[regra.cod_operador]} {_referencia_texto(regra, indicador.cod_unidade)}{cenario}, "
            f"conferindo {_agenda_texto(regra)}{_vigencia_texto(regra)}, "
            f"com severidade {SEVERIDADES[regra.num_severidade]}.")


# ----------------------------------------------------------------- avaliação

def _viola(operador: str, apurado: Decimal, referencia: Decimal) -> bool:
    return {'MENOR': apurado < referencia, 'MENOR_IGUAL': apurado <= referencia,
            'MAIOR': apurado > referencia, 'MAIOR_IGUAL': apurado >= referencia}[operador]


def vigente_em(regra, data: date) -> bool:
    return not ((regra.dat_inicio_vigencia and data < regra.dat_inicio_vigencia)
                or (regra.dat_fim_vigencia and data > regra.dat_fim_vigencia))


def avaliar(regra, data: date) -> dict:
    """Resultado da regra na data (porte da referência): vigência →
    meta vigente → apurar → sem dado → IPCA → comparar."""
    from ...models.motor_alerta import AlertaMetrica

    if not vigente_em(regra, data):
        return {'resultado': FORA_DA_VIGENCIA, 'motivo': 'fora da vigência'}
    referencia, meta = regra.val_referencia, None
    if regra.cod_forma_comparacao == 'M':
        vigentes = [m for m in regra.metas if m.dat_meta <= data]
        if not vigentes:
            return {'resultado': ANTES_DA_META, 'motivo': 'antes da data da meta'}
        meta = max(vigentes, key=lambda m: m.dat_meta)
        referencia = meta.val_meta
    alvo = alvo_da_regra(regra)
    apuracao = apurar(regra.indicador, alvo, data)
    if isinstance(apuracao, SemDado):
        return {'resultado': SEM_DADO, 'motivo': apuracao.motivo}
    if regra.cod_forma_comparacao == 'I':
        ipca = AlertaMetrica.query.filter_by(cod_indicador='IPCA_12M').first()
        valor_ipca = apurar(ipca, Alvo(), data) if ipca else SemDado('')
        if not isinstance(valor_ipca, Apuracao):
            return {'resultado': SEM_DADO, 'motivo': 'sem valor informado para o IPCA de 12 meses'}
        referencia = valor_ipca.valor
    violada = _viola(regra.cod_operador, apuracao.valor, Decimal(referencia))
    return {'resultado': VIOLADA if violada else DENTRO, 'apurado': apuracao.valor,
            'referencia': Decimal(referencia), 'data_referencia': apuracao.data_referencia,
            'numeros': apuracao.numeros, 'meta': meta.dat_meta if meta else None}


def _transitoria(normal: dict):
    """A regra validada como objeto em memória — testar nunca grava."""
    metas = [SimpleNamespace(dat_meta=d, val_meta=v) for d, v in normal['metas']]
    return SimpleNamespace(**{k: v for k, v in normal.items() if k not in ('indicador', 'metas', 'emails')},
                           indicador=normal['indicador'], metas=metas,
                           destinos=[SimpleNamespace(txt_email=e) for e in normal['emails']])


def _resultado_para_tela(resultado: dict, unidade: str) -> dict:
    saida = {'resultado': resultado['resultado'], 'motivo': resultado.get('motivo')}
    if 'apurado' in resultado:
        saida.update({'apurado': formatar(resultado['apurado'], unidade),
                      'referencia': formatar(resultado['referencia'], unidade),
                      'data_referencia': resultado['data_referencia'].strftime('%d/%m/%Y'),
                      'numeros': [list(n) for n in resultado['numeros']]})
    return saida


def testar(dados: dict, seq_regra: int | None = None, hoje: date | None = None) -> dict:
    """R9: mesma validação da gravação, sem gravar. Hoje e os seis períodos
    anteriores; com meta, cada meta "atingida" ou "não atingida"."""
    normal = validar(dados, seq_regra)
    regra = _transitoria(normal)
    hoje = hoje or relogio.hoje()
    unidade = normal['indicador'].cod_unidade
    atual = avaliar(regra, hoje)
    saida = {'texto': texto(regra), 'unidade': unidade,
             'hoje': _resultado_para_tela(atual, unidade),
             'dispararia': atual['resultado'] == VIOLADA,
             'periodos': [{'data': d.strftime('%d/%m/%Y'), **_resultado_para_tela(avaliar(regra, d), unidade)}
                          for d in calendario.anteriores(normal['cod_periodicidade'], hoje)]}
    if regra.cod_forma_comparacao == 'M':
        # como a referência: o valor de HOJE contra cada meta;
        # fora da vigência ou sem dado hoje, nenhuma meta tem situação
        apurado = None
        if atual['resultado'] not in (FORA_DA_VIGENCIA, SEM_DADO):
            hoje_apurado = apurar(regra.indicador, alvo_da_regra(regra), hoje)
            apurado = hoje_apurado.valor if isinstance(hoje_apurado, Apuracao) else None
        metas = []
        for meta in regra.metas:
            situacao = None
            if apurado is not None:
                situacao = 'não atingida' if _viola(regra.cod_operador, apurado, meta.val_meta) else 'atingida'
            metas.append({'data': meta.dat_meta.strftime('%d/%m/%Y'),
                          'meta': formatar(meta.val_meta, unidade), 'situacao': situacao})
        saida['metas'] = metas
    return saida
