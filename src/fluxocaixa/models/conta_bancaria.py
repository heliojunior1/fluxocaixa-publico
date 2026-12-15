
from sqlalchemy import (
    CheckConstraint, Column, Date, ForeignKey, Integer, String, UniqueConstraint,
)

from .base import Base
from ..utils import relogio


class DomicilioBancario(Base):
    __tablename__ = "fluxo_domicilio_bancario"
    __table_args__ = (
        # Unicidade garantida por constraint (não só validação): importações
        # concorrentes não duplicam conta (spec cadastros-nucleo R5)
        UniqueConstraint("cod_banco", "num_agencia", "num_conta"),
        # Ativa ⇔ sem data de inativação (cadastros-nucleo R22, migração 0043)
        CheckConstraint(
            "(ind_status = 'A' AND dat_inativacao IS NULL) OR "
            "(ind_status = 'I' AND dat_inativacao IS NOT NULL)",
            name="inativacao_coerente"),
    )

    seq_conta = Column(Integer, primary_key=True)
    cod_banco = Column(String(10), nullable=False)
    num_agencia = Column(String(20), nullable=False)
    num_conta = Column(String(30), nullable=False)
    dsc_conta = Column(String(100))
    ind_status = Column(String(1), default="A", nullable=False)
    dat_cadastro = Column(Date, default=relogio.hoje)
    # Auditoria (migração 0016): nullable — a tabela é anterior à convenção e
    # as linhas antigas não têm autor registrado (dat_cadastro cobre a época)
    dat_inclusao = Column(Date, default=relogio.hoje)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
    # A conta vale até a VÉSPERA desta data (cadastros-nucleo R22/R34)
    dat_inativacao = Column(Date)
    # Número antigo de conta renumerada pelo banco — informativo e filtrável
    num_conta_anterior = Column(String(30))
    # Tipo opcional (cadastros-nucleo R35); nulo = "não classificada"
    seq_tipo_conta = Column(Integer, ForeignKey('fluxo_tipo_domicilio_bancario.seq_tipo_conta'))

    def aceita_movimento_em(self, dia) -> bool:
        """Saldo/lançamento nesta data é aceito? Ativa: sempre. Inativa: só
        ANTES da data de inativação (carga retroativa); sem data, nunca."""
        if self.ind_status == "A":
            return True
        return self.dat_inativacao is not None and dia < self.dat_inativacao

    def display(self) -> str:
        desc = f" - {self.dsc_conta}" if self.dsc_conta else ""
        return f"{self.cod_banco} / {self.num_agencia} / {self.num_conta}{desc}"
