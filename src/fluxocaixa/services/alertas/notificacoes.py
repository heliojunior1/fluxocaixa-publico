"""Notificação das ocorrências de alerta por e-mail (alertas R20–R24, CH-41c).

Porte da implementação de referência. A conferência só GRAVA
a notificação; o envio é outro passo (fim da rotina ou "Enviar pendentes
agora"), e a falha de envio nunca desfaz a ocorrência. Uma linha por
destinatário (divergência declarada): tentativa e falha individuais e
ninguém vê os demais. SMTP pela biblioteca padrão, configurado por ambiente;
desligado por padrão (`ALERTA_EMAIL_HABILITADO`).
"""
from __future__ import annotations

import html
import logging
import os
import re
import smtplib
import ssl
import threading
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr

from ...models.base import db
from ...utils import relogio
from ..validacao import ConflitoError, RegraNegocioError
from .formatador import formatar

log = logging.getLogger(__name__)

PREFIXO_ASSUNTO = "[Fluxo de Caixa] "
LIMITE_TENTATIVAS = 3
TAMANHO_ERRO = 500
ENVIO_DESLIGADO = "Envio de e-mail desligado na configuração do ambiente."
MSG_SEM_SERVIDOR = "O servidor de e-mail não está configurado neste ambiente."
MSG_FALHA = "Não foi possível enviar o e-mail: {}"
MSG_TESTE_DESLIGADO = "O envio de e-mail está desligado neste ambiente."
MSG_SEM_DESTINATARIOS = "Informe ao menos um destinatário."
MSG_ENVIO_EM_ANDAMENTO = "O envio das notificações já está em andamento; tente de novo em instantes."
DESTINATARIO_SAIU = "O destinatário não está mais na regra."
TIMEOUT_SMTP = 10
#: um envio da fila por vez no processo (perfil de um worker): o job das 13h e
#: o "Enviar pendentes agora" não mandam a mesma notificação duas vezes
_TRAVA_ENVIO = threading.Lock()
AVISO_GERENCIAL = ("Indicador gerencial, calculado ou informado no Fluxo de Caixa para antecipar. "
                   "O número oficial é o publicado pela Contabilidade.")
TITULOS = {'N': "Nova ocorrência de alerta", 'C': "A regra continua violada", 'Z': "A regra voltou ao limite"}
SITUACOES = {'PENDENTE': 'pendente', 'ENVIADA': 'enviada', 'FALHOU': 'falhou', 'DESISTIDA': 'desistida',
             'NAO_ENVIADA': 'não enviada'}
SEVERIDADES = {1: 'Informativo', 2: 'Atenção', 3: 'Crítico'}
_ENDERECO = re.compile(r"[\w.%+-]+@[\w-]+(\.[\w-]+)+")


class FalhaDeEnvio(Exception):
    """Falha do servidor ou configuração ausente: vira tentativa registrada.
    `do_servidor`: o problema é do servidor/configuração (vale para todas as
    mensagens) — o lote para e o resto fica para a próxima vez."""

    def __init__(self, mensagem: str, do_servidor: bool = False):
        super().__init__(mensagem)
        self.do_servidor = do_servidor


def uma_linha(texto) -> str:
    """Cabeçalho de e-mail não aceita quebra de linha: espaços colapsados."""
    return ' '.join(str(texto or '').split())


# ------------------------------------------------------------------ configuração

def _verdade(nome: str, padrao: bool) -> bool:
    valor = os.environ.get(nome)
    return padrao if valor is None or not valor.strip() else valor.strip().lower() in ('1', 'true', 'sim', 's', 'yes')


def habilitado() -> bool:
    return _verdade('ALERTA_EMAIL_HABILITADO', False)


def sem_endereco(mensagem: str | None) -> str:
    """O servidor costuma devolver o endereço recusado: não vai ao histórico."""
    return _ENDERECO.sub("(endereço omitido)", mensagem or '')


def enviar(destinatario: str, assunto: str, corpo_html: str) -> None:
    """Uma mensagem a um destinatário, sem anexo. `FalhaDeEnvio` em qualquer
    problema, para quem chama registrar a tentativa."""
    host = (os.environ.get('SMTP_HOST') or '').strip()
    remetente = (os.environ.get('ALERTA_EMAIL_REMETENTE') or '').strip()
    porta = (os.environ.get('SMTP_PORT') or '587').strip()
    if not host or not remetente or not porta.isdecimal() or not 0 < int(porta) < 65536:
        raise FalhaDeEnvio(MSG_SEM_SERVIDOR, do_servidor=True)
    no_servidor = True   # até o envio da mensagem, a falha é do servidor (conexão, TLS, login)
    try:
        mensagem = EmailMessage()
        mensagem['From'] = formataddr((uma_linha(os.environ.get('ALERTA_EMAIL_NOME_REMETENTE') or 'Fluxo de Caixa'),
                                       remetente))
        mensagem['To'] = destinatario
        mensagem['Subject'] = uma_linha(assunto)
        mensagem.set_content("Esta mensagem é em HTML.")
        mensagem.add_alternative(corpo_html, subtype='html')
        with smtplib.SMTP(host, int(porta), timeout=TIMEOUT_SMTP) as servidor:
            if _verdade('SMTP_STARTTLS', True):
                # certificado e nome do servidor conferidos: a senha não vai a um intermediário
                servidor.starttls(context=ssl.create_default_context())
            usuario = (os.environ.get('SMTP_USUARIO') or '').strip()
            if usuario:
                servidor.login(usuario, os.environ.get('SMTP_SENHA') or '')
            no_servidor = False
            servidor.send_message(mensagem)
    except Exception as erro:   # noqa: BLE001 — todo problema de envio vira tentativa
        motivo = sem_endereco(str(erro) or type(erro).__name__)
        log.warning("[ALERTA-EMAIL] falha no envio: assunto %r: %s", assunto, motivo)
        raise FalhaDeEnvio(MSG_FALHA.format(motivo), do_servidor=no_servidor) from erro
    log.info("[ALERTA-EMAIL] enviado: assunto %r", assunto)


# ------------------------------------------------------------------ corpo

def _preencher(titulo, severidade, nome_regra, mensagem, apurado, limite, referencia, gerencial: bool) -> str:
    e = html.escape
    url = (os.environ.get('ALERTA_URL_TELA') or '').strip()
    tela = f'<a href="{e(url)}">Fluxo de Caixa &gt; Alertas</a>' if url else "Fluxo de Caixa &gt; Alertas"
    aviso = f'<p style="color:#666666;font-size:12px">{e(AVISO_GERENCIAL)}</p>' if gerencial else ''
    linha = '<tr><td style="padding:4px 12px 4px 0;color:#555555">{}</td><td style="padding:4px 0">{}</td></tr>'
    return (
        '<!DOCTYPE html><html lang="pt-BR"><head><meta charset="UTF-8">'
        f'<title>{e(titulo)}</title></head>'
        '<body style="font-family:Arial,Helvetica,sans-serif;color:#222222;font-size:14px">'
        f'<h2 style="color:#0c326f;font-size:18px">{e(titulo)}</h2>'
        f'<p><strong>{e(nome_regra or "")}</strong></p><p>{e(mensagem or "")}</p>'
        '<table style="border-collapse:collapse;font-size:14px">'
        + linha.format("Severidade", e(severidade or "—"))
        + linha.format("Valor apurado", f"<strong>{e(apurado)}</strong>")
        + linha.format("Limite da regra", e(limite))
        + linha.format("Data de referência do dado", e(referencia))
        + f'</table>{aviso}<p>Para ver o detalhe e registrar a providência: {tela}.</p>'
        '<p style="color:#666666;font-size:12px">Mensagem automática do Fluxo de Caixa. '
        'Não responda a este e-mail.</p></body></html>')


def corpo_da_ocorrencia(ocorrencia, motivo: str) -> str:
    regra = ocorrencia.regra
    unidade = regra.indicador.cod_unidade
    data = ocorrencia.dat_referencia.strftime('%d/%m/%Y') if ocorrencia.dat_referencia else '—'
    return _preencher(TITULOS.get(motivo, TITULOS['N']), SEVERIDADES.get(ocorrencia.num_severidade),
                      regra.nom_regra, ocorrencia.txt_mensagem, formatar(ocorrencia.val_apurado, unidade),
                      formatar(ocorrencia.val_referencia, unidade), data,
                      regra.indicador.cod_categoria == 'LIMITES')


def corpo_de_teste(nome_regra: str) -> str:
    return _preencher("Mensagem de teste", "—", nome_regra,
                      "Esta é uma mensagem de teste do cadastro de regras de alerta do Fluxo de Caixa. "
                      "Nenhuma ocorrência foi registrada.", "—", "—", "—", False)


# ------------------------------------------------------------------ registro

def assunto(ocorrencia, motivo: str, regra) -> str:
    if motivo == 'C':
        texto = f"Continua: {regra.nom_regra}"
    elif motivo == 'Z':
        texto = f"Normalizado: {regra.nom_regra}"
    else:
        texto = f"{SEVERIDADES[ocorrencia.num_severidade]}: {regra.nom_regra}"
    return uma_linha(PREFIXO_ASSUNTO + texto)[:200]


def registrar(ocorrencia, motivo: str, regra) -> list:
    """Uma notificação por destinatário da regra; sem destinatário, nada."""
    from ...models.motor_alerta import AlertaAviso

    ligado = habilitado()
    linhas = []
    for destino in regra.destinos:
        linha = AlertaAviso(
            seq_ocorrencia_alerta=ocorrencia.seq_ocorrencia_alerta, cod_motivo=motivo, txt_email=destino.txt_email,
            txt_assunto=assunto(ocorrencia, motivo, regra), cod_situacao='PENDENTE' if ligado else 'NAO_ENVIADA',
            num_tentativas=0, txt_erro=None if ligado else ENVIO_DESLIGADO, dat_inclusao=relogio.agora())
        db.session.add(linha)
        linhas.append(linha)
    return linhas


# ------------------------------------------------------------------ envio

@dataclass
class ResumoEnvio:
    enviadas: int = 0
    falhas: int = 0
    desistidas: int = 0
    nao_enviadas: int = 0

    def somar(self, situacao: str | None) -> None:
        if situacao == 'ENVIADA':
            self.enviadas += 1
        elif situacao == 'FALHOU':
            self.falhas += 1
        elif situacao == 'DESISTIDA':
            self.falhas += 1
            self.desistidas += 1
        elif situacao == 'NAO_ENVIADA':
            self.nao_enviadas += 1


def _apos_falha(notificacao) -> str:
    return 'DESISTIDA' if notificacao.num_tentativas >= LIMITE_TENTATIVAS else 'FALHOU'


def _tratar(seq: int) -> str | None:
    from ...models.motor_alerta import AlertaAviso

    notificacao = db.session.get(AlertaAviso, seq)
    if notificacao is None or notificacao.cod_situacao not in ('PENDENTE', 'FALHOU'):
        return None
    if not habilitado():
        notificacao.cod_situacao, notificacao.txt_erro = 'NAO_ENVIADA', ENVIO_DESLIGADO
    elif notificacao.txt_email not in {d.txt_email for d in notificacao.ocorrencia.regra.destinos}:
        # destinatários da regra no momento do envio, como a referência
        notificacao.cod_situacao, notificacao.txt_erro = 'NAO_ENVIADA', DESTINATARIO_SAIU
    else:
        notificacao.num_tentativas += 1
        try:
            enviar(notificacao.txt_email, notificacao.txt_assunto,
                   corpo_da_ocorrencia(notificacao.ocorrencia, notificacao.cod_motivo))
            notificacao.cod_situacao, notificacao.dat_envio, notificacao.txt_erro = 'ENVIADA', relogio.agora(), None
        except FalhaDeEnvio as erro:
            notificacao.txt_erro = str(erro)[:TAMANHO_ERRO]
            notificacao.cod_situacao = _apos_falha(notificacao)
            db.session.commit()
            if erro.do_servidor:
                raise
    db.session.commit()
    return notificacao.cod_situacao


def _registrar_falha(seq: int, erro: Exception) -> str | None:
    from ...models.motor_alerta import AlertaAviso

    try:
        notificacao = db.session.get(AlertaAviso, seq)
        if notificacao is None:
            return None
        notificacao.num_tentativas += 1
        notificacao.txt_erro = sem_endereco(str(erro) or type(erro).__name__)[:TAMANHO_ERRO]
        notificacao.cod_situacao = _apos_falha(notificacao)
        db.session.commit()
        return notificacao.cod_situacao
    except Exception:   # noqa: BLE001 — a fila segue
        db.session.rollback()
        log.exception("[ALERTA-EMAIL] não foi possível registrar a falha da notificação %s", seq)
        return None


def enviar_pendentes() -> ResumoEnvio:
    """Envia as pendentes e as que falharam (até 3 tentativas), uma por vez.
    Um envio por vez no processo; com o servidor fora (conexão, TLS, login,
    configuração), o lote para na primeira falha e o resto fica na fila."""
    if not _TRAVA_ENVIO.acquire(blocking=False):
        raise ConflitoError(MSG_ENVIO_EM_ANDAMENTO)
    try:
        return _enviar_pendentes()
    finally:
        _TRAVA_ENVIO.release()


def _enviar_pendentes() -> ResumoEnvio:
    from ...models.motor_alerta import AlertaAviso

    resumo = ResumoEnvio()
    seqs = [n.seq_notificacao_alerta for n in AlertaAviso.query.filter(
        AlertaAviso.cod_situacao.in_(('PENDENTE', 'FALHOU'))).order_by(AlertaAviso.seq_notificacao_alerta)]
    for seq in seqs:
        try:
            situacao = _tratar(seq)
        except FalhaDeEnvio:   # servidor fora: esta já contou a tentativa; as demais esperam
            resumo.somar(_situacao(seq))
            break
        except Exception as erro:   # noqa: BLE001 — defeito de dado não trava a fila
            db.session.rollback()
            log.error("[ALERTA-EMAIL] erro ao tratar a notificação %s: %s", seq, erro, exc_info=True)
            situacao = _registrar_falha(seq, erro)
        resumo.somar(situacao)
    log.info("[ALERTA-EMAIL] enviadas %s, falhas %s, desistidas %s, não enviadas %s",
             resumo.enviadas, resumo.falhas, resumo.desistidas, resumo.nao_enviadas)
    return resumo


def _situacao(seq: int) -> str | None:
    from ...models.motor_alerta import AlertaAviso

    notificacao = db.session.get(AlertaAviso, seq)
    return notificacao.cod_situacao if notificacao is not None else None


def enviar_teste(nome, emails) -> int:
    """E-mail de teste aos destinatários do formulário; devolve quantos."""
    from .regras import normalizar_emails

    destinatarios = normalizar_emails(emails)
    if not destinatarios:
        raise RegraNegocioError(MSG_SEM_DESTINATARIOS)
    if not habilitado():
        raise ConflitoError(MSG_TESTE_DESLIGADO)
    nome = uma_linha(nome) or "regra sem nome"
    for destino in destinatarios:
        try:
            enviar(destino, f"{PREFIXO_ASSUNTO}TESTE: {nome}"[:200], corpo_de_teste(nome))
        except FalhaDeEnvio as erro:
            raise ConflitoError(str(erro)) from erro
    return len(destinatarios)


def historico(ocorrencia) -> list:
    """Eventos de e-mail da ocorrência: (quando, 'EMAIL', texto)."""
    from ...models.motor_alerta import AlertaAviso

    eventos = []
    for n in (AlertaAviso.query.filter_by(seq_ocorrencia_alerta=ocorrencia.seq_ocorrencia_alerta)
              .order_by(AlertaAviso.seq_notificacao_alerta)):
        quando = n.dat_envio or n.dat_inclusao
        motivo = ''
        if n.cod_situacao == 'NAO_ENVIADA':
            motivo = " (envio desligado)" if n.txt_erro == ENVIO_DESLIGADO else f" ({n.txt_erro})"
        elif n.cod_situacao in ('FALHOU', 'DESISTIDA') and n.txt_erro:
            motivo = f" ({n.txt_erro})"
        eventos.append((quando, 'EMAIL',
                        f"E-mail \"{n.txt_assunto}\" para {n.txt_email}: {SITUACOES[n.cod_situacao]}{motivo}."))
    return eventos
