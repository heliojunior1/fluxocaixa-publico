"""Indicadores do motor de alertas: catálogo, valores informados e indicador
criado pelo gestor (alertas R1, R3; CH-41a). Mensagens da
implementação de referência."""
from sqlalchemy import func

from datetime import date

from ...auth.contexto import cod_pessoa_atual
from ...models.base import db
from ...utils import relogio
from ..validacao import RegraNegocioError
from . import catalogo

MSG_SISTEMA = "Este indicador é mantido pelo sistema."
MSG_CALCULADO = "Este indicador é calculado pelo sistema e não aceita valor informado."
MSG_VALOR = "Informe o valor apurado."
MSG_DATA = "Informe a data de referência."
MSG_DATA_FUTURA = "A data de referência não pode ser futura."
MSG_CATEGORIA = "Informe a categoria."
MSG_UNIDADE = "Informe a unidade."
MSG_EM_USO = "Inative antes as regras que usam este indicador."
MSG_NOME_REPETIDO = "Já existe um indicador com este nome."
MSG_NOME = "Informe o nome do indicador."
MSG_NAO_ENCONTRADO = "Indicador não encontrado."


def garantir_catalogo() -> int:
    """Semeia o catálogo do sistema — só o que falta (idempotente)."""
    from ...models.motor_alerta import AlertaMetrica

    existentes = {i.cod_indicador for i in AlertaMetrica.query.all()}
    novos = 0
    for codigo, nome, categoria, unidade, _alvo in catalogo.CALCULADOS:
        if codigo not in existentes:
            db.session.add(AlertaMetrica(cod_indicador=codigo, nom_indicador=nome, cod_categoria=categoria,
                                           cod_unidade=unidade, cod_origem_valor='C', ind_sistema='S',
                                           ind_status='A'))
            novos += 1
    for codigo, nome, categoria, unidade in catalogo.INFORMADOS:
        if codigo not in existentes:
            db.session.add(AlertaMetrica(cod_indicador=codigo, nom_indicador=nome, cod_categoria=categoria,
                                           cod_unidade=unidade, cod_origem_valor='I', ind_sistema='S',
                                           ind_status='A'))
            novos += 1
    if novos:
        db.session.commit()
    return novos


def obter(seq_indicador: int, so_ativo: bool = True):
    """Como a referência: indicador inativo é "não encontrado" para escrita."""
    from ...models.motor_alerta import AlertaMetrica

    indicador = (db.session.get(AlertaMetrica, seq_indicador)
                 if seq_indicador and 0 < seq_indicador <= 2 ** 31 - 1 else None)
    if indicador is None or (so_ativo and indicador.ind_status != 'A'):
        raise RegraNegocioError(MSG_NAO_ENCONTRADO)
    return indicador


def listar() -> list:
    from ...models.motor_alerta import AlertaMetrica

    return AlertaMetrica.query.order_by(AlertaMetrica.cod_categoria, AlertaMetrica.nom_indicador).all()


def _decimal(valor):
    """Mesma leitura da regra (vírgula decimal, milhar com ponto, limite)."""
    from .regras import _decimal as decimal_da_regra

    return decimal_da_regra(valor)


def informar_valor(seq_indicador: int, dat_referencia, valor):
    """Valor datado do indicador informado; mesma data substitui (o histórico
    é por data)."""
    from ...models.motor_alerta import MetricaApurada

    indicador = obter(seq_indicador)
    if indicador.cod_origem_valor != 'I':
        raise RegraNegocioError(MSG_CALCULADO)
    numero = _decimal(valor)
    if numero is None:
        raise RegraNegocioError(MSG_VALOR)
    if dat_referencia in (None, ''):
        raise RegraNegocioError(MSG_DATA)
    dia = dat_referencia if isinstance(dat_referencia, date) else _data(dat_referencia)
    if dia > relogio.hoje():
        raise RegraNegocioError(MSG_DATA_FUTURA)
    existente = MetricaApurada.query.filter_by(seq_indicador_alerta=indicador.seq_indicador_alerta,
                                               dat_referencia=dia).first()
    if existente is None:
        existente = MetricaApurada(seq_indicador_alerta=indicador.seq_indicador_alerta, dat_referencia=dia,
                                   val_informado=numero, cod_pessoa_inclusao=cod_pessoa_atual())
        db.session.add(existente)
    else:
        existente.val_informado = numero
        existente.cod_pessoa_inclusao = cod_pessoa_atual()
    db.session.commit()
    return existente


def _data(texto) -> date:
    try:
        return date.fromisoformat(str(texto).strip())
    except ValueError:
        raise RegraNegocioError(f"Data inválida: {texto}.")


def historico(seq_indicador: int) -> list:
    from ...models.motor_alerta import MetricaApurada

    return (MetricaApurada.query.filter_by(seq_indicador_alerta=seq_indicador)
            .order_by(MetricaApurada.dat_referencia.desc()).all())


def criar_indicador(nome, categoria, unidade):
    """Indicador do gestor: informado, código `USR_<seq>`."""
    from ...models.motor_alerta import CATEGORIAS, UNIDADES, AlertaMetrica

    nome = (nome or '').strip()[:100]   # trunca ANTES de comparar
    if not nome:
        raise RegraNegocioError(MSG_NOME)
    if (categoria or '') not in CATEGORIAS:
        raise RegraNegocioError(MSG_CATEGORIA)
    if (unidade or '') not in UNIDADES:
        raise RegraNegocioError(MSG_UNIDADE)
    if AlertaMetrica.query.filter(func.lower(AlertaMetrica.nom_indicador) == nome.lower(),
                                    AlertaMetrica.ind_status == 'A').first():
        raise RegraNegocioError(MSG_NOME_REPETIDO)
    indicador = AlertaMetrica(cod_indicador='USR_NOVO', nom_indicador=nome, cod_categoria=categoria,
                                cod_unidade=unidade, cod_origem_valor='I', ind_sistema='N', ind_status='A',
                                cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(indicador)
    db.session.flush()
    indicador.cod_indicador = f"USR_{indicador.seq_indicador_alerta}"
    db.session.commit()
    return indicador


def inativar_indicador(seq_indicador: int):
    from ...models.motor_alerta import AlertaCriterio

    indicador = obter(seq_indicador)
    if indicador.ind_sistema == 'S':
        raise RegraNegocioError(MSG_SISTEMA)
    if AlertaCriterio.query.filter_by(seq_indicador_alerta=indicador.seq_indicador_alerta, ind_status='A').first():
        raise RegraNegocioError(MSG_EM_USO)
    indicador.ind_status = 'I'
    indicador.dat_alteracao = relogio.hoje()
    indicador.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return indicador
