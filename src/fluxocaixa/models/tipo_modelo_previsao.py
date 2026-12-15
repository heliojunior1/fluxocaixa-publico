"""Catálogo de métodos de previsão com situação (previsao R45, CH-38).

A sigla continua decidindo QUAL MOTOR roda (código); a tabela guarda a
SITUAÇÃO (ativo/inativo) e a perna aplicável — o que permite desativar um
método por carga, sem deploy. Configurações e marcações seguem por sigla (sem
FK): a recusa é só na escrita; cenário já gravado continua calculando.
"""
from sqlalchemy import CheckConstraint, Column, Integer, String

from .base import Base

#: (sigla, descrição, perna aplicável C/D/A) — semeadura, todos ativos
CATALOGO_PADRAO = (
    ('MANUAL', 'Manual (ajustes)', 'A'),
    ('FORMULA', 'Fórmula', 'A'),
    ('CRESCIMENTO_ANO', 'Crescimento do ano', 'A'),
    ('MEDIA_CRESCIMENTO', 'Média de crescimento', 'A'),
    ('HOLT_WINTERS', 'Holt-Winters', 'C'),
    ('ARIMA', 'ARIMA', 'C'),
    ('SARIMA', 'SARIMA', 'C'),
    ('REGRESSAO', 'Regressão', 'C'),
    ('XGBOOST', 'XGBoost', 'C'),
    ('LIGHTGBM', 'LightGBM', 'C'),
    ('LOA', 'LOA', 'D'),
    ('MEDIA_HISTORICA', 'Média histórica', 'D'),
    ('VALOR_FIXO', 'Valor fixo', 'A'),
    ('PERCENTUAL', 'Percentual sobre o realizado', 'A'),
    ('SEM_PROJECAO', 'Sem projeção (declarado)', 'A'),
    ('PROPOSTA_SETORIAL', 'Proposta setorial', 'A'),
    ('PROGRAMACAO', 'Programação de desembolso', 'D'),
)


class MetodoPrevisao(Base):
    __tablename__ = 'fluxo_metodo_previsao'
    __table_args__ = (
        CheckConstraint("cod_tipo_lancamento_aplicavel IN ('C', 'D', 'A')", name='perna'),
        CheckConstraint("ind_status IN ('A', 'I')", name='status'),
    )

    seq_tipo_modelo_previsao = Column(Integer, primary_key=True)
    cod_sigla = Column(String(30), nullable=False, unique=True)
    dsc_tipo_modelo_previsao = Column(String(100), nullable=False)
    cod_tipo_lancamento_aplicavel = Column(String(1), nullable=False)
    ind_status = Column(String(1), nullable=False, default='A')
