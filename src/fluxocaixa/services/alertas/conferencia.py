"""Conferência das regras de alerta (alertas R11–R16, CH-41b).

Porte da implementação de referência. Cada regra é conferida
com commit próprio: o erro de uma vira resultado ERRO e não impede as outras.
A rotina avança a próxima conferência; conferir a mesma data de novo não
grava segundo resultado nem abre segunda ocorrência. A execução na hora grava
resultado próprio e não mexe na agenda.

Antes da meta e fora da vigência não gravam resultado.
Concorrência: o índice único parcial de `fluxo_alerta_disparo` impede a
segunda ocorrência não normalizada — a corrida vira erro isolado da regra.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import date

from ...models.base import db
from ...utils import relogio
from ..validacao import RegraNegocioError
from . import calendario, ocorrencias, regras

log = logging.getLogger(__name__)

TAMANHO_MOTIVO = 1000
MSG_DATA_FUTURA = "A data de conferência não pode ser futura."
MSG_REGRA_INATIVA = "A regra está inativa."
MSG_EM_CONFERENCIA = "A regra está sendo conferida agora; tente de novo."
#: uma conferência por vez no processo (perfil de um worker, como a trava das
#: fontes): a rotina e o "conferir agora" não passam juntos pela verificação
#: de "já conferida no dia" (R15)
_TRAVA = threading.Lock()
NAO_GRAVADOS = (regras.ANTES_DA_META, regras.FORA_DA_VIGENCIA)


@dataclass
class Resumo:
    seq_execucao: int
    data: date
    conferidas: int = 0
    novas: int = 0
    continuam: int = 0
    normalizadas: int = 0
    dentro: int = 0
    sem_dado: int = 0
    antes_da_meta: int = 0
    fora_da_vigencia: int = 0
    erro: int = 0
    erros: list = field(default_factory=list)

    def somar(self, item: dict | None) -> None:
        if item is None:
            return
        resultado, efeito = item['resultado'], item.get('efeito')
        if resultado == 'ERRO':
            self.erro += 1
            self.erros.append((item['seq_regra'], item.get('nome'), item.get('motivo')))
        elif resultado == regras.ANTES_DA_META:
            self.antes_da_meta += 1
        elif resultado == regras.FORA_DA_VIGENCIA:
            self.fora_da_vigencia += 1
        else:
            self.conferidas += 1
            if resultado == regras.SEM_DADO:
                self.sem_dado += 1
            elif resultado == regras.VIOLADA:
                if efeito == ocorrencias.EFEITO_NOVA:
                    self.novas += 1
                else:
                    self.continuam += 1
            elif efeito == ocorrencias.EFEITO_NORMALIZADA:
                self.normalizadas += 1
            else:
                self.dentro += 1


def _abrir_execucao(data: date, origem: str, cod_pessoa) -> int:
    from ...models.motor_alerta import AlertaRodada

    execucao = AlertaRodada(dat_conferencia=data, cod_origem=origem, dat_inicio=relogio.agora(),
                              cod_pessoa_inclusao=cod_pessoa)
    db.session.add(execucao)
    db.session.commit()
    return execucao.seq_execucao_alerta


def _fechar_execucao(seq: int) -> None:
    from ...models.motor_alerta import AlertaRodada

    execucao = db.session.get(AlertaRodada, seq)
    if execucao is not None:
        execucao.dat_fim = relogio.agora()
        db.session.commit()


def _ja_conferida_pela_rotina(seq_regra: int, data: date) -> bool:
    from ...models.motor_alerta import AlertaRodada, AlertaApuracao

    return (AlertaApuracao.query.join(AlertaRodada)
            .filter(AlertaApuracao.seq_regra_alerta == seq_regra, AlertaRodada.cod_origem == 'R',
                    AlertaRodada.dat_conferencia == data).first()) is not None


def _avancar(regra, data: date) -> None:
    regra.dat_proxima_conferencia = calendario.proxima_depois_de(regra.cod_periodicidade,
                                                                 regra.num_dia_periodicidade, data)


def _conferir_regra(seq_execucao: int, seq_regra: int, data: date, rotina: bool, cod_pessoa):
    """Confere uma regra e faz commit; None quando ela saiu da vez."""
    from ...models.motor_alerta import AlertaCriterio, AlertaApuracao

    regra = db.session.get(AlertaCriterio, seq_regra)
    if regra is None or regra.ind_status != 'A':
        return None
    if rotina and (regra.dat_proxima_conferencia is None or regra.dat_proxima_conferencia > data):
        return None
    if rotina and _ja_conferida_pela_rotina(seq_regra, data):
        # voltou à vez no mesmo dia (reativada ou agenda alterada): só sai da vez
        _avancar(regra, data)
        db.session.commit()
        return None
    avaliacao = regras.avaliar(regra, data)
    efeito = ocorrencia = None
    if avaliacao['resultado'] not in NAO_GRAVADOS:
        db.session.add(AlertaApuracao(
            seq_execucao_alerta=seq_execucao, seq_regra_alerta=seq_regra, cod_resultado=avaliacao['resultado'],
            val_apurado=avaliacao.get('apurado'), val_referencia=avaliacao.get('referencia'),
            dat_referencia=avaliacao.get('data_referencia'),
            txt_calculo=ocorrencias.texto_do_calculo(avaliacao.get('numeros')),
            txt_motivo=(avaliacao.get('motivo') or None) and avaliacao['motivo'][:TAMANHO_MOTIVO],
            dat_inclusao=relogio.agora(), cod_pessoa_inclusao=cod_pessoa))
        efeito, ocorrencia = ocorrencias.aplicar(regra, avaliacao, relogio.agora(), cod_pessoa)
        regra.dat_ultima_conferencia = relogio.hoje()
    if rotina:
        _avancar(regra, data)
    db.session.commit()
    return {'seq_regra': seq_regra, 'nome': regra.nom_regra, 'data': data, 'resultado': avaliacao['resultado'],
            'motivo': avaliacao.get('motivo'), 'apurado': avaliacao.get('apurado'),
            'referencia': avaliacao.get('referencia'), 'efeito': efeito,
            'seq_ocorrencia': ocorrencia.seq_ocorrencia_alerta if ocorrencia is not None else None}


def _registrar_erro(seq_execucao: int, seq_regra: int, data: date, erro: Exception, cod_pessoa):
    """Depois do rollback da conferência: grava ERRO e tira a regra da vez.
    Se nem isso grava, o erro entra só no resumo."""
    from ...models.motor_alerta import AlertaCriterio, AlertaApuracao

    # erro de banco: só a mensagem do driver, sem o SQL e os parâmetros
    origem = getattr(erro, 'orig', None)
    mensagem = (str(origem or erro) or type(erro).__name__)[:TAMANHO_MOTIVO]
    try:
        regra = db.session.get(AlertaCriterio, seq_regra)
        if regra is None:
            return None
        db.session.add(AlertaApuracao(seq_execucao_alerta=seq_execucao, seq_regra_alerta=seq_regra,
                                       cod_resultado='ERRO', txt_motivo=mensagem, dat_inclusao=relogio.agora(),
                                       cod_pessoa_inclusao=cod_pessoa))
        _avancar(regra, data)
        regra.dat_ultima_conferencia = relogio.hoje()
        db.session.commit()
        nome = regra.nom_regra
    except Exception:   # noqa: BLE001 — a rotina segue com as outras regras
        db.session.rollback()
        log.exception("[ALERTA-CONFERENCIA] não foi possível registrar o erro da regra %s", seq_regra)
        nome = None
    return {'seq_regra': seq_regra, 'nome': nome, 'data': data, 'resultado': 'ERRO', 'motivo': mensagem}


def conferir(data: date | None = None, cod_pessoa=None) -> Resumo:
    """Confere as regras ativas na vez na data (padrão: hoje do ente)."""
    hoje = relogio.hoje()
    data = data or hoje
    if data > hoje:
        raise RegraNegocioError(MSG_DATA_FUTURA)
    with _TRAVA:
        return _conferir_na_trava(data, cod_pessoa)


def _conferir_na_trava(data: date, cod_pessoa) -> Resumo:
    from ...models.motor_alerta import AlertaCriterio

    seq_execucao = _abrir_execucao(data, 'R', cod_pessoa)
    resumo = Resumo(seq_execucao, data)
    seqs = [r.seq_regra_alerta for r in AlertaCriterio.query.filter(
        AlertaCriterio.ind_status == 'A', AlertaCriterio.dat_proxima_conferencia <= data)
        .order_by(AlertaCriterio.seq_regra_alerta)]
    for seq in seqs:
        try:
            item = _conferir_regra(seq_execucao, seq, data, True, cod_pessoa)
        except Exception as erro:   # noqa: BLE001 — falha isolada por regra (R14)
            db.session.rollback()
            log.error("[ALERTA-CONFERENCIA] erro na regra %s: %s", seq, erro, exc_info=True)
            item = _registrar_erro(seq_execucao, seq, data, erro, cod_pessoa)
        resumo.somar(item)
    _fechar_execucao(seq_execucao)
    log.info("[ALERTA-CONFERENCIA] data %s execução %s: conferidas %s, novas %s, continuam %s, normalizadas %s, "
             "dentro %s, sem dado %s, antes da meta %s, fora da vigência %s, erro %s", data, seq_execucao,
             resumo.conferidas, resumo.novas, resumo.continuam, resumo.normalizadas, resumo.dentro,
             resumo.sem_dado, resumo.antes_da_meta, resumo.fora_da_vigencia, resumo.erro)
    return resumo


def executar(seq_regra: int, cod_pessoa=None) -> dict:
    """Execução na hora (R16): fora da agenda, sem mexer na próxima conferência."""
    regra = regras.obter(seq_regra)
    if regra.ind_status != 'A':
        raise RegraNegocioError(MSG_REGRA_INATIVA)
    hoje = relogio.hoje()
    if not regras.vigente_em(regra, hoje):
        return {'seq_regra': seq_regra, 'nome': regra.nom_regra, 'data': hoje,
                'resultado': regras.FORA_DA_VIGENCIA, 'motivo': 'fora da vigência'}
    from sqlalchemy.exc import IntegrityError

    from ..validacao import ConflitoError

    with _TRAVA:
        seq_execucao = _abrir_execucao(hoje, 'M', cod_pessoa)
        try:
            item = _conferir_regra(seq_execucao, seq_regra, hoje, False, cod_pessoa)
        except IntegrityError:
            # corrida pelo índice "uma não normalizada por regra" (D7)
            db.session.rollback()
            raise ConflitoError(MSG_EM_CONFERENCIA)
        except Exception:
            db.session.rollback()   # nada parcial: nem resultado sem ocorrência
            raise
        finally:
            _fechar_execucao(seq_execucao)
    if item is None:   # inativada entre a leitura e a conferência
        raise RegraNegocioError(MSG_REGRA_INATIVA)
    return item
