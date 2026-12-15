"""Filtro reutilizável de regra (spec automacao-lancamentos R23–R27).

Change: criar-filtros-reutilizaveis-de-regra (porte da referência). Um filtro
é um trecho de regra em pt-BR com descrição própria, citado nas regras dos
itens de mapeamento (e em outros filtros) pela marcação `<F>id</F>` — a
marcação usa o IDENTIFICADOR, estável a renome. O texto VIGENTE é expandido a
cada avaliação (o parser troca a marcação pela árvore do filtro).

`num_versao_regra` sobe quando a regra ou a situação muda: é o controle
otimista da edição e o
que a prévia de reabertura conta. Renomear não mexe nela. Sem exclusão:
inativa e reativa. Sem tipo receita/despesa (dimensão aposentada no público).
"""
from sqlalchemy import Column, Date, Integer, String

from ..utils import relogio
from .base import Base


class FiltroRegra(Base):
    __tablename__ = 'fluxo_filtro_regra'

    seq_filtro_regra = Column(Integer, primary_key=True)
    dsc_filtro = Column(String(255), nullable=False)
    txt_filtro = Column(String(2000), nullable=False)
    ind_status = Column(String(1), default='A', nullable=False)
    num_versao_regra = Column(Integer, default=1, nullable=False)
    dat_alteracao_regra = Column(Date, default=relogio.hoje, nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
