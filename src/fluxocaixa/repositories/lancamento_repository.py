from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import extract, func, or_
from sqlalchemy.orm import aliased, Session, joinedload, selectinload

from ..domain import LancamentoCreate
from ..models import Movimento
from ..models.base import db
from ..utils import relogio


def _dec2(valor) -> Decimal:
    """Agregação monetária sai como Decimal com 2 casas (R14) — float é
    decisão do CONSUMIDOR, nunca perda silenciosa na leitura."""
    return Decimal(str(valor if valor is not None else 0)).quantize(
        Decimal("0.01"))


def _no_ano(ano: int):
    """Filtro SARGÁVEL de ano (infraestrutura-banco R12).

    `extract('year', col) == ano` é função sobre a coluna: o planejador não
    usa o índice. A faixa de datas usa; o resultado é o mesmo.
    """
    return Movimento.dat_lancamento.between(date(ano, 1, 1), date(ano, 12, 31))


def _no_mes(ano: int, mes: int):
    """Filtro SARGÁVEL de mês — o último dia vem do calendário (29/02 ok)."""
    ultimo = calendar.monthrange(ano, mes)[1]
    return Movimento.dat_lancamento.between(
        date(ano, mes, 1), date(ano, mes, ultimo))


def _nos_anos(anos: list[int]):
    """`year.in_(anos)` sargável: OR de faixas anuais."""
    return or_(*[_no_ano(ano) for ano in anos])


class LancamentoRepository:
    """Data access layer for Lancamento records."""

    def __init__(self, session: Session | None = None):
        self.session = session or db.session

    def list(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        tipo: str | None = None,
        qualificador_folha: int | None = None,
        seq_conta: int | None = None,
        cod_origem: int | None = None,
        seq_fonte_recurso: int | None = None,
        page: int = 1,
        per_page: int = 50,
        sort_by: str = 'dat_lancamento',
        sort_order: str = 'desc',
        situacao: str = 'ativo',
    ) -> tuple[list, int]:
        query = (
            self.session.query(Movimento)
            .options(
                joinedload(Movimento.qualificador),
                joinedload(Movimento.tipo),
                joinedload(Movimento.origem),
                joinedload(Movimento.conta),
                joinedload(Movimento.fonte_recurso)
            )
        )
        # cadastros-nucleo R41: situação ativo (padrão) / inativo / todos
        if situacao == 'ativo':
            query = query.filter(Movimento.ind_status == 'A')
        elif situacao == 'inativo':
            query = query.filter(Movimento.ind_status != 'A')

        # cada limite vale sozinho (como a referência)
        if start_date:
            query = query.filter(Movimento.dat_lancamento >= start_date)
        if end_date:
            query = query.filter(Movimento.dat_lancamento <= end_date)

        if tipo:
            query = query.filter(Movimento.cod_tipo_lancamento == tipo)

        if qualificador_folha:
            query = query.filter(Movimento.seq_qualificador == qualificador_folha)

        if seq_conta:
            query = query.filter(Movimento.seq_conta == seq_conta)

        if cod_origem:
            query = query.filter(Movimento.cod_origem_lancamento == cod_origem)

        if seq_fonte_recurso:
            query = query.filter(Movimento.seq_fonte_recurso == seq_fonte_recurso)

        # Contagem antes dos joins de ordenação
        total_count = query.count()

        # Ordenação (R41, como a referência): qualificador pelo CÓDIGO, conta
        # por banco/agência/número, situação; desempate pelo seq decrescente
        from ..models import DomicilioBancario, Qualificador

        direcao = (lambda c: c.asc()) if sort_order == 'asc' else (lambda c: c.desc())
        if sort_by == 'seq_qualificador':
            q_ord = aliased(Qualificador)
            query = query.join(q_ord, q_ord.seq_qualificador == Movimento.seq_qualificador)
            colunas = [q_ord.num_qualificador]
        elif sort_by == 'seq_conta':
            c_ord = aliased(DomicilioBancario)
            query = query.outerjoin(c_ord, c_ord.seq_conta == Movimento.seq_conta)
            colunas = [c_ord.cod_banco, c_ord.num_agencia, c_ord.num_conta]
        else:
            colunas = [{
                'val_lancamento': Movimento.valor_com_sinal,
                'cod_tipo_lancamento': Movimento.cod_tipo_lancamento,
                'cod_origem_lancamento': Movimento.cod_origem_lancamento,
                'ind_status': Movimento.ind_status,
            }.get(sort_by, Movimento.dat_lancamento)]
        # desempate pela ordem de cadastro (a tela da referência manda id,asc;
        # "mesma data, na ordem de cadastro")
        query = query.order_by(*[direcao(c) for c in colunas], Movimento.seq_lancamento.asc())

        # Aplicar paginação
        offset = (page - 1) * per_page
        lancamentos = query.offset(offset).limit(per_page).all()

        return lancamentos, total_count

    def get_total_by_tipo_and_period(
        self,
        cod_tipo: str,
        ano: int,
        meses: list[int] | None = None,
        start_date: date | None = None,
        end_date: date | None = None
    ) -> float:
        """Get total sum of lancamentos by tipo and period.
        
        Args:
            cod_tipo: Tipo lancamento code
            ano: Year
            meses: Optional list of months (1-12)
            start_date: Optional start date (overrides ano/meses)
            end_date: Optional end date (overrides ano/meses)
        
        Returns:
            Total sum (0 if no results)
        """
        query = self.session.query(func.sum(Movimento.valor_com_sinal)).filter(
            Movimento.cod_tipo_lancamento == cod_tipo,
            Movimento.ind_status == 'A'
        )

        if start_date and end_date:
            query = query.filter(Movimento.dat_lancamento.between(start_date, end_date))
        elif meses:
            query = query.filter(or_(*[_no_mes(ano, mes) for mes in meses]))
        else:
            query = query.filter(_no_ano(ano))

        return _dec2(query.scalar())

    def get_monthly_summary(
        self,
        ano: int,
        mes: int,
        cod_tipo: str | None = None
    ) -> float:
        """Get monthly sum for a specific month.
        
        Args:
            ano: Year
            mes: Month (1-12)
            cod_tipo: Optional tipo filter
        
        Returns:
            Monthly sum
        """
        query = self.session.query(func.sum(Movimento.valor_com_sinal)).filter(
            _no_mes(ano, mes),
            Movimento.ind_status == 'A'
        )
        
        if cod_tipo:
            query = query.filter(Movimento.cod_tipo_lancamento == cod_tipo)

        return _dec2(query.scalar())

    def _da_celula(self, ids: list[int], inicio: date, fim: date):
        """Lançamentos ATIVOS dos qualificadores na faixa de datas da célula."""
        return self.session.query(Movimento).filter(
            Movimento.seq_qualificador.in_(ids),
            Movimento.ind_status == 'A',
            Movimento.dat_lancamento.between(inicio, fim),
        )

    def totais_da_celula(self, ids: list[int], inicio: date, fim: date) -> tuple[int, Decimal]:
        """(quantidade, soma com o sinal do fluxo) da célula INTEIRA (R30)."""
        quantidade, soma = self._da_celula(ids, inicio, fim).with_entities(
            func.count(Movimento.seq_lancamento), func.sum(Movimento.valor_com_sinal)).one()
        return int(quantidade or 0), _dec2(soma)

    def pagina_da_celula(self, ids: list[int], inicio: date, fim: date, offset: int, limite: int):
        """Página estável: data e, no empate, a sequência (R30)."""
        return (self._da_celula(ids, inicio, fim)
                .options(selectinload(Movimento.conta), selectinload(Movimento.fonte_recurso),
                         selectinload(Movimento.origem), selectinload(Movimento.qualificador))
                .order_by(Movimento.dat_lancamento, Movimento.seq_lancamento)
                .offset(offset).limit(limite).all())

    def get_grouped_by_qualificador_and_period(
        self,
        ano: int,
        mes: int | None = None,
        groupby_column=None,
        meses: list[int] | None = None
    ):
        """Get lancamentos grouped by qualificador and time period.
        
        Args:
            ano: Year
            mes: Optional specific month
            groupby_column: SQLAlchemy extract expression for grouping (day/month)
            meses: Optional list of months to filter
        
        Returns:
            List of tuples (seq_qualificador, period_value, total)
        """
        if groupby_column is None:
            groupby_column = extract("month", Movimento.dat_lancamento)
        
        query = self.session.query(
            Movimento.seq_qualificador,
            groupby_column.label("col"),
            func.sum(Movimento.valor_com_sinal).label("total"),
        ).filter(
            _no_ano(ano),
            Movimento.ind_status == "A",
        )
        
        if mes:
            query = query.filter(_no_mes(ano, mes))
        elif meses:
            # residual sobre conjunto não contíguo — a faixa do ano delimita
            query = query.filter(extract("month", Movimento.dat_lancamento).in_(meses))
        
        return query.group_by("seq_qualificador", "col").all()

    def get_available_years(self) -> list[int]:
        """Get list of years with lancamento data.
        
        Returns:
            List of years sorted descending
        """
        years = self.session.query(
            extract("year", Movimento.dat_lancamento)
        ).distinct().all()
        
        return sorted([int(y[0]) for y in years if y[0]], reverse=True)

    def get_sum_by_account_before_date(
        self,
        seq_conta: int,
        before_date: date
    ) -> float:
        """Get sum of lancamentos for an account before a specific date.
        
        Args:
            seq_conta: Account sequence
            before_date: Date to filter before
        
        Returns:
            Sum value
        """
        result = self.session.query(func.sum(Movimento.valor_com_sinal)).filter(
            Movimento.seq_conta == seq_conta,
            Movimento.dat_lancamento < before_date,
            Movimento.ind_status == "A",
        ).scalar()
        
        return _dec2(result)

    def get_sum_by_account_on_date_positive(
        self,
        seq_conta: int,
        on_date: date
    ) -> float:
        """Get sum of positive lancamentos for an account on a specific date.
        
        Args:
            seq_conta: Account sequence
            on_date: Specific date
        
        Returns:
            Sum of positive values
        """
        result = self.session.query(func.sum(Movimento.valor_com_sinal)).filter(
            Movimento.seq_conta == seq_conta,
            Movimento.dat_lancamento == on_date,
            Movimento.valor_com_sinal > 0,
            Movimento.ind_status == "A",
        ).scalar()
        
        return _dec2(result)

    def get_sum_by_account_on_date_negative(
        self,
        seq_conta: int,
        on_date: date
    ) -> float:
        """Get sum of negative lancamentos for an account on a specific date.
        
        Args:
            seq_conta: Account sequence
            on_date: Specific date
        
        Returns:
            Sum of negative values (as absolute value)
        """
        result = self.session.query(func.sum(Movimento.valor_com_sinal)).filter(
            Movimento.seq_conta == seq_conta,
            Movimento.dat_lancamento == on_date,
            Movimento.valor_com_sinal < 0,
            Movimento.ind_status == "A",
        ).scalar()
        
        return abs(_dec2(result))

    def get_daily_sums_in_period(
        self,
        start_date: date,
        end_date: date
    ) -> dict[date, float]:
        """Get daily sums of lancamentos in a period.
        
        Args:
            start_date: Start date
            end_date: End date
        
        Returns:
            Dictionary mapping date to sum
        """
        results = self.session.query(
            Movimento.dat_lancamento,
            func.sum(Movimento.valor_com_sinal)
            ).filter(
            Movimento.ind_status == "A",
            Movimento.dat_lancamento >= start_date,
            Movimento.dat_lancamento <= end_date,
        ).group_by(Movimento.dat_lancamento).all()
        
        return {d: _dec2(val) for d, val in results}

    def get_sum_before_date(self, before_date: date) -> float:
        """Get total sum of all lancamentos before a specific date.
        
        Args:
            before_date: Date to filter before
        
        Returns:
            Sum value
        """
        result = self.session.query(func.sum(Movimento.valor_com_sinal)).filter(
            Movimento.ind_status == "A",
            Movimento.dat_lancamento < before_date,
        ).scalar()
        
        return _dec2(result)

    def get_grouped_by_qualificador_year_month(
        self,
        qualificador_ids: list[int],
        anos: list[int],
        meses: list[int]
    ) -> list:
        """Get lancamentos grouped by qualificador, year and month.
        
        Args:
            qualificador_ids: List of qualificador IDs
            anos: List of years to include
            meses: List of months to include
        
        Returns:
            List of rows with seq_qualificador, ano, mes, cod_tipo_lancamento, total
        """
        results = self.session.query(
            Movimento.seq_qualificador,
            extract("year", Movimento.dat_lancamento).label("ano"),
            extract("month", Movimento.dat_lancamento).label("mes"),
            Movimento.cod_tipo_lancamento,
            func.sum(Movimento.valor_com_sinal).label("total"),
        ).filter(
            Movimento.seq_qualificador.in_(qualificador_ids),
            _nos_anos(anos),
            extract("month", Movimento.dat_lancamento).in_(meses),
            Movimento.ind_status == "A",
        ).group_by(
            Movimento.seq_qualificador,
            "ano",
            "mes",
            Movimento.cod_tipo_lancamento,
        ).all()
        
        return results

    def get_base_values_for_projection(
        self,
        ano: int,
        mes: int
    ) -> list:
        """Get base values from previous year for projection scenarios.
        
        Args:
            ano: Year to get base values for (will query ano-1)
            mes: Month to filter
        
        Returns:
            List of tuples (seq_qualificador, cod_tipo_lancamento, total)
        """
        results = self.session.query(
            Movimento.seq_qualificador,
            Movimento.cod_tipo_lancamento,
            func.sum(Movimento.valor_com_sinal).label("total"),
        ).filter(
            _no_mes(ano - 1, mes),
            Movimento.ind_status == "A",
        ).group_by(Movimento.seq_qualificador, Movimento.cod_tipo_lancamento).all()
        
        return results

    def get_base_values_by_month(
        self,
        ano: int,
        meses: list[int]
    ) -> list:
        """Get base values from previous year grouped by month for DFC projections.
        
        Args:
            ano: Year to get base values for (will query ano-1)
            meses: List of months to filter
        
        Returns:
            List of tuples (seq_qualificador, month, total)
        """
        results = self.session.query(
            Movimento.seq_qualificador,
            extract("month", Movimento.dat_lancamento).label("col"),
            func.sum(Movimento.valor_com_sinal).label("total"),
        ).filter(
            _no_ano(ano - 1),
            extract("month", Movimento.dat_lancamento).in_(meses),
            Movimento.ind_status == "A",
        ).group_by("seq_qualificador", "col").all()
        
        return results

    def get_sum_by_qualificadores_and_month(
        self,
        qualificadores_ids: list[int],
        cod_tipo: str,
        ano: int,
        mes: int
    ) -> float:
        """Get sum of lancamentos for qualificadores in a specific month.
        
        Args:
            qualificadores_ids: List of qualificador IDs
            cod_tipo: Tipo lancamento code
            ano: Year
            mes: Month (1-12)
        
        Returns:
            Sum value
        """
        if not qualificadores_ids:
            return 0.0
        
        result = self.session.query(func.sum(Movimento.valor_com_sinal)).filter(
            Movimento.seq_qualificador.in_(qualificadores_ids),
            Movimento.cod_tipo_lancamento == cod_tipo,
            _no_mes(ano, mes),
            Movimento.ind_status == 'A'
        ).scalar()
        
        return _dec2(result)

    def get_sum_by_qualificadores_and_year(
        self,
        qualificadores_ids: list[int],
        cod_tipo: str,
        ano: int
    ) -> float:
        """Get sum of lancamentos for qualificadores in a full year.
        
        Args:
            qualificadores_ids: List of qualificador IDs
            cod_tipo: Tipo lancamento code
            ano: Year
        
        Returns:
            Sum value
        """
        if not qualificadores_ids:
            return 0.0
        
        result = self.session.query(func.sum(Movimento.valor_com_sinal)).filter(
            Movimento.seq_qualificador.in_(qualificadores_ids),
            Movimento.cod_tipo_lancamento == cod_tipo,
            _no_ano(ano),
            Movimento.ind_status == 'A'
        ).scalar()
        
        return _dec2(result)

    def get_sample(self, limit: int = 10) -> list[Movimento]:
        """Get a sample of lancamentos.
        
        Args:
            limit: Number of records to return
            
        Returns:
            List of Lancamento objects
        """
        return self.session.query(Movimento).limit(limit).all()

    def create(self, data: LancamentoCreate, cod_pessoa: int) -> Movimento:
        lanc = Movimento(
            dat_lancamento=data.dat_lancamento,
            seq_qualificador=data.seq_qualificador,
            val_lancamento=data.val_lancamento,
            cod_tipo_lancamento=data.cod_tipo_lancamento,
            cod_origem_lancamento=data.cod_origem_lancamento,
            cod_pessoa_inclusao=cod_pessoa,
            seq_conta=data.seq_conta,
            seq_fonte_recurso=data.seq_fonte_recurso,
        )
        self.session.add(lanc)
        self.session.commit()
        return lanc

    def get(self, ident: int) -> Movimento:
        """Erro de domínio, nunca HTTPException (R14): a camada de dados não
        fala HTTP — jobs/scripts/threads do agendador também a usam."""
        lanc = self.session.get(Movimento, ident)
        if lanc is None:
            raise LookupError(f"Lançamento {ident} inexistente")
        return lanc

    def update(self, ident: int, data: LancamentoCreate,
               cod_pessoa: int) -> Movimento:
        lanc = self.get(ident)
        lanc.dat_lancamento = data.dat_lancamento
        lanc.seq_qualificador = data.seq_qualificador
        lanc.val_lancamento = data.val_lancamento
        lanc.cod_tipo_lancamento = data.cod_tipo_lancamento
        lanc.cod_origem_lancamento = data.cod_origem_lancamento
        lanc.seq_conta = data.seq_conta
        lanc.seq_fonte_recurso = data.seq_fonte_recurso
        # auditoria de alteração (R14 — antes editar não deixava rastro)
        lanc.dat_alteracao = relogio.hoje()
        lanc.cod_pessoa_alteracao = cod_pessoa
        self.session.commit()
        return lanc

    def soft_delete(self, ident: int, cod_pessoa: int) -> None:
        lanc = self.get(ident)
        lanc.ind_status = 'I'
        lanc.dat_alteracao = relogio.hoje()
        lanc.cod_pessoa_alteracao = cod_pessoa
        self.session.commit()
