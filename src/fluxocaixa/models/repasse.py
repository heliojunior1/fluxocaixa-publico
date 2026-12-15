"""Repasses a beneficiários obrigatórios (desembolso R92–R93; CH-49a).

`BeneficiarioRepasse`: quem recebe o repasse mensal (poderes e órgãos
autônomos, câmara municipal ou outros repasses obrigatórios), pelo órgão e
pela rubrica de repasse — guardada pela RAIZ, que atravessa os exercícios,
sem FK (como a correspondência natureza → rubrica). Um ativo por órgão e
por rubrica. Nunca excluído: inativado.
"""
from sqlalchemy import CheckConstraint, Column, Date, ForeignKey, Index, Integer, Numeric, String, text

from .base import Base
from ..utils import relogio

GRUPOS = {'P': "Poderes e órgãos autônomos", 'C': "Câmara municipal", 'O': "Outros repasses obrigatórios"}
REFERENCIAS = {'S': "Dotação ÷ 12", 'N': "Informativa"}
_ATIVO = "ind_status = 'A'"


class BeneficiarioRepasse(Base):
    __tablename__ = 'fluxo_beneficiario_repasse'
    __table_args__ = (
        CheckConstraint("cod_grupo IN ('P', 'C', 'O')", name='grupo'),
        CheckConstraint("ind_referencia IN ('S', 'N')", name='referencia'),
        Index('ux_fluxo_beneficiario_repasse_orgao', 'cod_orgao', unique=True,
              sqlite_where=text(_ATIVO), postgresql_where=text(_ATIVO)),
        Index('ux_fluxo_beneficiario_repasse_rubrica', 'cod_rubrica_raiz', unique=True,
              sqlite_where=text(_ATIVO), postgresql_where=text(_ATIVO)),
    )

    seq_beneficiario_repasse = Column(Integer, primary_key=True)
    nom_beneficiario = Column(String(100), nullable=False)
    cod_orgao = Column(Integer, ForeignKey('fluxo_orgao.cod_orgao'), nullable=False)
    cod_rubrica_raiz = Column(Integer, nullable=False)
    cod_grupo = Column(String(1), nullable=False)
    ind_referencia = Column(String(1), nullable=False, default='S', server_default='S')
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


ORIGEM_CARGA, ORIGEM_PLANILHA = 'A', 'M'
ORIGENS = {ORIGEM_CARGA: "carga", ORIGEM_PLANILHA: "planilha"}
FK_REPASSE_BENEFICIARIO = 'fk_fluxo_repasse_mensal_beneficiario'
FK_REPASSE_FONTE = 'fk_fluxo_repasse_mensal_fonte'


class RepasseMensal(Base):
    """Repasse do mês por beneficiário (desembolso R94; CH-49b): consolidado
    de forma idempotente (`repasse_service.gravar_repasses`), com sinal (o
    estorno reduz). Só meses 1 a 12 — o de encerramento fica fora na entrada."""
    __tablename__ = 'fluxo_repasse_mensal'
    __table_args__ = (
        CheckConstraint("num_mes BETWEEN 1 AND 12", name='mes'),
        CheckConstraint("cod_origem IN ('A', 'M')", name='origem'),
        Index('ux_fluxo_repasse_mensal_chave', 'num_ano', 'num_mes', 'seq_beneficiario_repasse', unique=True,
              sqlite_where=text(_ATIVO), postgresql_where=text(_ATIVO)),
    )

    seq_repasse_mensal = Column(Integer, primary_key=True)
    num_ano = Column(Integer, nullable=False)
    num_mes = Column(Integer, nullable=False)
    seq_beneficiario_repasse = Column(Integer, ForeignKey('fluxo_beneficiario_repasse.seq_beneficiario_repasse',
                                                          name=FK_REPASSE_BENEFICIARIO), nullable=False)
    val_repasse = Column(Numeric(18, 2), nullable=False)
    cod_origem = Column(String(1), nullable=False)
    seq_fonte_extracao = Column(Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao', name=FK_REPASSE_FONTE))
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
