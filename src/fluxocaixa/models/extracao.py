"""Fontes e execuções de extração embutida (spec extracao-configuravel).

`fluxo_fonte_extracao` é o cadastro parametrizável (design D4): o tipo de
conector é a chave do registry (`extracao/registry.py`), não uma tabela de
domínio — tipos vêm de código/plugin. `json_config` guarda apenas
parâmetros e placeholders `${VAR}`; credenciais resolvidas NUNCA são
persistidas.

`fluxo_execucao_extracao` é log imutável (sem `ind_status`): cada execução —
agendada ou manual — vira uma linha com status, contadores e janela.
"""

from sqlalchemy.orm import relationship
from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)

from .base import Base
from ..utils import relogio

# Domínios de aplicação (semântica do sistema, não cadastro do usuário)
DESTINO_SALDO_FUNDO = 'SALDO_FUNDO'
DESTINO_LANCAMENTO = 'LANCAMENTO'  # reservado — habilita na automação (F4)
DESTINO_ANULACAO = 'ANULACAO'  # extracao R31: anulações de documento
DESTINO_POSICAO_CONTABIL = 'POSICAO_CONTABIL'  # saldo-por-fundo R28 / extracao R36
DESTINO_DOCUMENTO_PAGAR = 'DOCUMENTO_PAGAR'  # desembolso R27 / extracao R40 (CH-44a)
DESTINO_PAGAMENTO = 'PAGAMENTO'  # extracao R42 (CH-46b2)
DESTINO_DEVOLUCAO = 'DEVOLUCAO'  # extracao R43 (CH-46c)
DESTINO_LIBERACAO_ORIGEM = 'LIBERACAO_ORIGEM'  # extracao R44 (CH-47c)
DESTINO_REPASSE = 'REPASSE'  # extracao R46 (CH-49d)

DISPARO_AGENDADO = 'AGENDADO'
DISPARO_MANUAL = 'MANUAL'
DISPARO_REPESCAGEM = 'REPESCAGEM'  # extracao R32: horário extra sem carga no dia

STATUS_SUCESSO = 'SUCESSO'
STATUS_PARCIAL = 'PARCIAL'
STATUS_ERRO = 'ERRO'
STATUS_SEM_DADOS = 'SEM_DADOS'


class FonteExtracao(Base):
    """Fonte de extração parametrizável por cadastro."""

    __tablename__ = 'fluxo_fonte_extracao'

    seq_fonte_extracao = Column(Integer, primary_key=True)
    # Unicidade entre fontes ATIVAS é regra de serviço (inativas mantêm o nome)
    nom_fonte = Column(String(120), nullable=False)
    cod_tipo_conector = Column(String(30), nullable=False)
    cod_destino = Column(String(20), nullable=False, default=DESTINO_SALDO_FUNDO)
    seq_sistema_origem = Column(
        Integer, ForeignKey('fluxo_sistema_externo.seq_sistema_origem'), nullable=False
    )
    txt_cron = Column(String(60))  # crontab 5 campos; None = só execução manual
    # extracao R32: "HH:MM,HH:MM" (até 4) — repescagem se o dia ficou sem carga
    txt_horarios_repescagem = Column(String(30))
    # extracao R35: a carga diária só grava os dias SEM saldo ativo desta
    # origem (não sobrescreve ajuste manual) e a data do saldo é o dia do
    # fechamento representado (posição corrente = D-1)
    ind_somente_dias_sem_saldo = Column(String(1), nullable=False, default='N', server_default='N')
    num_defasagem_dias = Column(Integer, nullable=False, default=0, server_default='0')
    json_config = Column(JSON, nullable=False, default=dict)
    json_layout = Column(JSON)  # parser/mapeamento — usado a partir da F3.2
    # janela padrão (execução sem datas): hoje − N .. hoje (R24)
    num_dias_retroativos = Column(Integer, nullable=False, default=0, server_default='0')
    # conta de destino dos lançamentos automáticos (destino LANCAMENTO, opcional;
    # sem ela vale a Conta Única — automacao-lancamentos R46)
    seq_conta_destino = Column(Integer, ForeignKey('fluxo_domicilio_bancario.seq_conta'))
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)

    conta_destino = relationship('DomicilioBancario')


class ExecucaoExtracao(Base):
    """Log imutável de execuções de fonte (alimenta o KPI de defasagem)."""

    __tablename__ = 'fluxo_execucao_extracao'

    seq_execucao_extracao = Column(Integer, primary_key=True)
    seq_fonte_extracao = Column(
        Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao'), nullable=False
    )
    dat_inicio_execucao = Column(DateTime, default=relogio.agora, nullable=False)
    num_duracao_segundos = Column(Numeric(12, 3))
    cod_disparo = Column(String(10), nullable=False)
    cod_status = Column(String(10), nullable=False)
    dat_janela_inicio = Column(Date, nullable=False)
    dat_janela_fim = Column(Date, nullable=False)
    qtd_linhas_inseridas = Column(Integer, nullable=False, default=0)
    qtd_linhas_erro = Column(Integer, nullable=False, default=0)
    qtd_fundos_auto_cadastrados = Column(Integer, nullable=False, default=0)
    txt_detalhe_erros = Column(Text)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
