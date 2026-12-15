"""Ocorrências do motor de alertas (alertas R17–R19, CH-41b).

Porte da implementação de referência: uma ocorrência por violação contínua, severidade congelada na
abertura, normalização automática numa conferência com dado, reconhecimento
com providência (não encerra), painel com contadores e detalhe com histórico.
A notificação por e-mail (41c) é gravada nos três pontos de `_avisar`.
"""
from __future__ import annotations

from datetime import timedelta

from ...models.base import db
from ...utils import relogio
from ..validacao import ConflitoError, RegraNegocioError
from .formatador import formatar

EFEITO_NOVA, EFEITO_CONTINUA, EFEITO_NORMALIZADA = 'NOVA', 'CONTINUA', 'NORMALIZADA'
DIAS_REPETICAO = 7
TAMANHO_PROVIDENCIA = 1000
EM_ABERTO = ('A', 'R')
SITUACOES = {'A': 'Aberta', 'R': 'Reconhecida', 'N': 'Normalizada'}
FILTROS_SITUACAO = {'': EM_ABERTO, 'ABERTA': ('A',), 'RECONHECIDA': ('R',), 'NORMALIZADA': ('N',),
                    'TODAS': ('A', 'R', 'N')}
ROTULO_RESULTADO = {'VIOLADA': 'violada', 'DENTRO_DO_LIMITE': 'dentro do limite', 'SEM_DADO': 'sem dado',
                    'ERRO': 'erro'}

MSG_NAO_ENCONTRADA = "Ocorrência não encontrada."
MSG_PROVIDENCIA = "Informe a providência."
MSG_PROVIDENCIA_LONGA = f"A providência deve ter no máximo {TAMANHO_PROVIDENCIA} caracteres."
MSG_JA_NORMALIZADA = "A ocorrência já foi normalizada."
MSG_JA_RECONHECIDA = "A ocorrência já foi reconhecida."


def texto_do_calculo(numeros) -> str | None:
    """Números do cálculo como "rótulo: valor; …" (o separador da referência)."""
    return '; '.join(f"{rotulo}: {valor}" for rotulo, valor in numeros) if numeros else None


def mensagem(regra, avaliacao: dict) -> str:
    """Mensagem da ocorrência: "{Indicador} ({alvo}): apurado
    {v}; a regra avisa quando for {operador} {referência}[ (…)]."."""
    from . import regras

    unidade = regra.indicador.cod_unidade
    alvo = regras.rotulo_do_alvo(regra)
    texto = regra.indicador.nom_indicador + (f" ({alvo})" if alvo else '')
    texto += (f": apurado {formatar(avaliacao['apurado'], unidade)}; a regra avisa quando for "
              f"{regras.OPERADORES[regra.cod_operador]} {formatar(avaliacao['referencia'], unidade)}")
    if regra.cod_forma_comparacao == 'I':
        texto += " (IPCA de 12 meses)"
    elif regra.cod_forma_comparacao == 'M' and avaliacao.get('meta'):
        texto += f" (meta de {avaliacao['meta'].strftime('%d/%m/%Y')})"
    return (texto + '.')[:1000]


def nao_normalizada(seq_regra: int):
    from ...models.motor_alerta import AlertaDisparo

    return (AlertaDisparo.query.filter(AlertaDisparo.seq_regra_alerta == seq_regra,
                                          AlertaDisparo.cod_situacao != 'N').first())


def _deve_avisar_de_novo(regra, ocorrencia, agora) -> bool:
    if regra.cod_repeticao_aviso == 'S':
        return True
    if regra.cod_repeticao_aviso != '7':
        return False
    return (ocorrencia.dat_ultimo_aviso is None
            or (agora.date() - ocorrencia.dat_ultimo_aviso.date()).days >= DIAS_REPETICAO)


def _avisar(ocorrencia, motivo: str, regra) -> None:
    """Notificação por destinatário (41c): só grava; o envio é outro passo."""
    from .notificacoes import registrar

    registrar(ocorrencia, motivo, regra)


def aplicar(regra, avaliacao: dict, agora, cod_pessoa=None):
    """(efeito, ocorrência) da conferência sobre a ocorrência da regra; efeito
    None quando nada mudou. Sem dado e erro não mexem."""
    from ...models.motor_alerta import AlertaDisparo

    aberta = nao_normalizada(regra.seq_regra_alerta)
    resultado = avaliacao['resultado']
    if resultado == 'VIOLADA':
        calculo = texto_do_calculo(avaliacao.get('numeros'))
        if aberta is None:
            ocorrencia = AlertaDisparo(
                seq_regra_alerta=regra.seq_regra_alerta, cod_situacao='A', num_severidade=regra.num_severidade,
                val_apurado=avaliacao['apurado'], val_referencia=avaliacao['referencia'],
                dat_referencia=avaliacao.get('data_referencia'), txt_mensagem=mensagem(regra, avaliacao),
                txt_calculo=calculo, dat_abertura=agora, dat_ultima_conferencia=agora, dat_ultimo_aviso=agora,
                cod_pessoa_inclusao=cod_pessoa)
            db.session.add(ocorrencia)
            db.session.flush()
            _avisar(ocorrencia, 'N', regra)
            return EFEITO_NOVA, ocorrencia
        aberta.val_apurado, aberta.val_referencia = avaliacao['apurado'], avaliacao['referencia']
        aberta.dat_referencia = avaliacao.get('data_referencia')
        aberta.txt_mensagem, aberta.txt_calculo = mensagem(regra, avaliacao), calculo
        aberta.dat_ultima_conferencia, aberta.cod_pessoa_alteracao = agora, cod_pessoa
        if _deve_avisar_de_novo(regra, aberta, agora):
            aberta.dat_ultimo_aviso = agora
            _avisar(aberta, 'C', regra)
        return EFEITO_CONTINUA, aberta
    if resultado == 'DENTRO_DO_LIMITE' and aberta is not None:
        aberta.cod_situacao, aberta.dat_normalizacao = 'N', agora
        aberta.dat_ultima_conferencia, aberta.cod_pessoa_alteracao = agora, cod_pessoa
        if regra.ind_avisa_normalizacao == 'S':
            _avisar(aberta, 'Z', regra)
        return EFEITO_NORMALIZADA, aberta
    return None, aberta


# ------------------------------------------------------------------ painel

def obter(seq: int):
    from ...models.motor_alerta import AlertaDisparo

    ocorrencia = db.session.get(AlertaDisparo, seq) if 0 < seq <= 2 ** 31 - 1 else None
    if ocorrencia is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADA)
    return ocorrencia


def reconhecer(seq: int, providencia, cod_pessoa) -> object:
    ocorrencia = obter(seq)
    texto = '' if providencia is None else str(providencia).strip()
    if not texto:
        raise RegraNegocioError(MSG_PROVIDENCIA)
    if len(texto) > TAMANHO_PROVIDENCIA:
        raise RegraNegocioError(MSG_PROVIDENCIA_LONGA)
    if ocorrencia.cod_situacao == 'N':
        raise RegraNegocioError(MSG_JA_NORMALIZADA)
    if ocorrencia.cod_situacao == 'R':
        raise ConflitoError(MSG_JA_RECONHECIDA)   # 409, como a referência
    ocorrencia.cod_situacao = 'R'
    ocorrencia.dat_reconhecimento = relogio.agora()
    ocorrencia.cod_pessoa_reconhecimento = cod_pessoa
    ocorrencia.dsc_providencia = texto
    ocorrencia.cod_pessoa_alteracao = cod_pessoa
    db.session.commit()
    return ocorrencia


def consultar(situacao: str | None = None, severidade=None, categoria: str | None = None) -> list:
    """Painel: abertas e reconhecidas por padrão ("TODAS" inclui as
    normalizadas), da mais grave e mais recente para a menos. Filtro
    desconhecido vale o padrão."""
    from ...models.motor_alerta import AlertaMetrica, AlertaDisparo, AlertaCriterio

    situacoes = FILTROS_SITUACAO.get((situacao or '').strip().upper(), EM_ABERTO)
    consulta = (AlertaDisparo.query.join(AlertaCriterio)
                .join(AlertaMetrica, AlertaMetrica.seq_indicador_alerta == AlertaCriterio.seq_indicador_alerta)
                .filter(AlertaDisparo.cod_situacao.in_(situacoes)))
    if str(severidade or '').strip() in ('1', '2', '3'):
        consulta = consulta.filter(AlertaDisparo.num_severidade == int(severidade))
    if categoria:
        consulta = consulta.filter(AlertaMetrica.cod_categoria == categoria)
    return consulta.order_by(AlertaDisparo.num_severidade.desc(), AlertaDisparo.dat_abertura.desc(),
                             AlertaDisparo.seq_ocorrencia_alerta.desc()).all()


def resumo() -> dict:
    from sqlalchemy import func

    from ...models.motor_alerta import AlertaRodada, AlertaDisparo, AlertaCriterio

    por_severidade = dict(db.session.query(AlertaDisparo.num_severidade, func.count())
                          .filter(AlertaDisparo.cod_situacao.in_(EM_ABERTO))
                          .group_by(AlertaDisparo.num_severidade).all())
    ultima = (AlertaRodada.query.filter_by(cod_origem='R')
              .order_by(AlertaRodada.dat_inicio.desc()).first())
    return {
        'criticas': por_severidade.get(3, 0), 'atencao': por_severidade.get(2, 0),
        'informativas': por_severidade.get(1, 0),
        'aguardando': AlertaDisparo.query.filter_by(cod_situacao='A').count(),
        'regras_ativas': AlertaCriterio.query.filter_by(ind_status='A').count(),
        'ultima_conferencia': ultima.dat_inicio if ultima else None,
    }


def _texto_da_conferencia(resultado, unidade: str) -> str:
    if resultado.cod_resultado == 'ERRO':
        return f"Conferência com erro: {resultado.txt_motivo}"
    if resultado.cod_resultado == 'SEM_DADO':
        return f"Conferência sem dado: {resultado.txt_motivo}."
    return (f"Conferência: apurado {formatar(resultado.val_apurado, unidade)}, "
            f"{ROTULO_RESULTADO[resultado.cod_resultado]}.")


def historico(ocorrencia) -> list:
    """(quando, tipo, texto) da abertura, das conferências desde a abertura
    (até a normalização), do reconhecimento e da normalização, em ordem."""
    from ...models.motor_alerta import AlertaApuracao

    unidade = ocorrencia.regra.indicador.cod_unidade
    eventos = [(ocorrencia.dat_abertura, 'ABERTURA', "Ocorrência aberta.")]
    desde = ocorrencia.dat_abertura - timedelta(minutes=1)
    ate = ocorrencia.dat_normalizacao + timedelta(minutes=1) if ocorrencia.dat_normalizacao else None
    for resultado in (AlertaApuracao.query.filter(AlertaApuracao.seq_regra_alerta == ocorrencia.seq_regra_alerta,
                                                   AlertaApuracao.dat_inclusao >= desde)
                      .order_by(AlertaApuracao.seq_resultado_alerta)):
        if ate is None or resultado.dat_inclusao <= ate:
            eventos.append((resultado.dat_inclusao, 'CONFERENCIA', _texto_da_conferencia(resultado, unidade)))
    if ocorrencia.dat_reconhecimento:
        eventos.append((ocorrencia.dat_reconhecimento, 'RECONHECIMENTO',
                        f"Reconhecida pela pessoa nº {ocorrencia.cod_pessoa_reconhecimento}: "
                        f"{ocorrencia.dsc_providencia}"))
    from .notificacoes import historico as historico_de_email

    eventos.extend(historico_de_email(ocorrencia))
    if ocorrencia.dat_normalizacao:
        eventos.append((ocorrencia.dat_normalizacao, 'NORMALIZACAO',
                        "A regra voltou ao limite: ocorrência normalizada."))
    return sorted(eventos, key=lambda e: e[0])
