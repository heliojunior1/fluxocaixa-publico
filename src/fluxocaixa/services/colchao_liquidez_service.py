"""Colchão mínimo de liquidez do caixa total (relatorios R28).

Change `projetar-liquidez-e-colchao-no-dfc`. Reaproveita
`fluxo_parametro_desembolso` (parâmetro `COLCHAO_LIQUIDEZ`, grupo nulo) com
data de referência. Vale o valor de data de referência MAIS RECENTE até a
data da consulta (a data de referência manda, não a ordem de inclusão; data
futura é recusada na entrada). Informar de novo a MESMA data substitui (a
linha anterior é inativada, com o rastro); datas diferentes ficam ativas, é
o histórico. Não é o colchão por grupo da simulação, que segue intacto.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

from ..auth.contexto import cod_pessoa_atual
from ..models import ParametroDesembolso
from ..models.base import db
from ..models.simulacao_desembolso import PARAM_COLCHAO_LIQUIDEZ
from ..utils import relogio
from .validacao import RegraNegocioError

MSG_VALOR = "Informe o valor do colchão mínimo de liquidez."
MSG_NEGATIVO = "Colchão mínimo não pode ser negativo"
MSG_DATA = "Informe a data de referência."
MSG_DATA_FUTURA = "A data de referência não pode ser futura."
#: maior valor de `Numeric(18, 2)` (o PostgreSQL recusa acima)
MAXIMO = Decimal("9999999999999999.99")


def _ativos():
    return ParametroDesembolso.query.filter_by(
        cod_parametro=PARAM_COLCHAO_LIQUIDEZ, cod_grupo=None, ind_status='A')


def colchao_liquidez_vigente(data: date | None = None) -> ParametroDesembolso | None:
    """O valor de data de referência mais recente até `data` (padrão: hoje)."""
    data = data or relogio.hoje()
    return (_ativos()
            .filter(ParametroDesembolso.dat_referencia <= data)
            .order_by(ParametroDesembolso.dat_referencia.desc(),
                      ParametroDesembolso.seq_parametro_desembolso.desc())
            .first())


def historico_colchao_liquidez(limite: int = 5) -> list[ParametroDesembolso]:
    return (_ativos()
            .order_by(ParametroDesembolso.dat_referencia.desc(),
                      ParametroDesembolso.seq_parametro_desembolso.desc())
            .limit(limite).all())


def _valor(bruto) -> Decimal:
    if bruto is None or str(bruto).strip() == "":
        raise RegraNegocioError(MSG_VALOR)
    try:
        valor = Decimal(str(bruto).strip().replace(",", "."))
        if valor > MAXIMO:  # infinito também; NaN cai no InvalidOperation da comparação
            raise RegraNegocioError(MSG_VALOR)
        if valor < 0:
            raise RegraNegocioError(MSG_NEGATIVO)
        return valor.quantize(Decimal("0.01"))
    except InvalidOperation:
        raise RegraNegocioError(MSG_VALOR)


def _data(bruta) -> date:
    if isinstance(bruta, date):
        data = bruta
    else:
        if bruta is None or str(bruta).strip() == "":
            raise RegraNegocioError(MSG_DATA)
        try:
            data = date.fromisoformat(str(bruta).strip())
        except ValueError:
            raise RegraNegocioError(MSG_DATA)
    if data > relogio.hoje():
        raise RegraNegocioError(MSG_DATA_FUTURA)
    return data


def informar_colchao_liquidez(valor, dat_referencia) -> ParametroDesembolso:
    valor, data = _valor(valor), _data(dat_referencia)
    for anterior in _ativos().filter(ParametroDesembolso.dat_referencia == data).all():
        anterior.ind_status = 'I'
        anterior.dat_alteracao = relogio.hoje()
        anterior.cod_pessoa_alteracao = cod_pessoa_atual()
    novo = ParametroDesembolso(
        cod_parametro=PARAM_COLCHAO_LIQUIDEZ, cod_grupo=None, val_parametro=valor,
        dat_referencia=data, ind_status='A', cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(novo)
    db.session.commit()
    return novo
