
from sqlalchemy import Column, Date, ForeignKey, Index, Integer, String, event, text
from sqlalchemy.orm import relationship

from .base import Base
from ..utils import relogio


def _ano_corrente() -> int:
    return relogio.hoje().year


def chave_codigo(num_qualificador: str | None) -> tuple:
    """Ordem NUMÉRICA por segmento (cadastros-nucleo R40): `1.2` antes de
    `1.10`. Origem única da ordem dos qualificadores na tela; segmento não
    numérico (dado legado) vai ao fim, pelo texto."""
    chave = []
    for parte in (num_qualificador or "").split("."):
        # isascii: "²" passa em isdigit e quebraria o int()
        numerico = parte.isascii() and parte.isdigit()
        chave.append((0, int(parte), "") if numerico else (1, 0, parte))
    return tuple(chave)


class Qualificador(Base):
    __tablename__ = 'fluxo_qualificador'
    __table_args__ = (
        # F10.1 (cadastros-nucleo R25): a unicidade do código é POR EXERCÍCIO,
        # entre ativos — índice único parcial no padrão da migração 0033 (LOA).
        # A unique global de num_qualificador caiu na migração 0035.
        Index(
            'ux_fluxo_qualificador_ano_codigo_ativo',
            'num_ano_exercicio',
            'num_qualificador',
            unique=True,
            sqlite_where=text("ind_status = 'A'"),
            postgresql_where=text("ind_status = 'A'"),
        ),
    )

    seq_qualificador = Column(Integer, primary_key=True)
    # F10.1 (R25): a classificação orçamentária pertence a um exercício — a
    # mesma rubrica em anos diferentes são linhas diferentes. Default = ano
    # corrente (callable): quem não informa (telas até a F10.4, testes, seeds)
    # trabalha no plano corrente.
    num_ano_exercicio = Column(Integer, nullable=False, default=_ano_corrente)
    # F10.1 (R26): identidade estável da rubrica — o "CPF" que costura a série
    # histórica entre exercícios (D-B da concepção). Nula na criação ⇒ o evento
    # after_insert grava o próprio seq. Renome/renumeração/reapontamento NUNCA
    # tocam esta coluna; a cópia de exercício (F10.3) a propaga explicitamente.
    # Nullable no DDL porque o valor-default só existe após o INSERT; o evento
    # garante o preenchimento para serviço, seeds e testes.
    cod_rubrica_raiz = Column(Integer, nullable=True)
    # 60, não 20: um código de 6 níveis com segmentos de três dígitos
    # ("1.100.200.300.400.500") tem 21 caracteres. SQLite não impõe tamanho de
    # VARCHAR e aceitava calado; PostgreSQL recusa (migração 0014).
    num_qualificador = Column(String(60), nullable=False)
    dsc_qualificador = Column(String(255), nullable=False)
    cod_qualificador_pai = Column(Integer, ForeignKey('fluxo_qualificador.seq_qualificador'))
    # Marcação de categoria fiscal (F6.5) — OPCIONAL e, ao contrário de
    # lançamento/ajuste/mapeamento (R12–R14), permitida em nó com filhos: o
    # propósito é marcar o BLOCO e as folhas herdarem. Guarda só a marcação
    # PRÓPRIA; a categoria efetiva é derivada na leitura por
    # `categoria_fiscal_service.categoria_resolvida` e nunca persistida —
    # reapontar um pai a mudaria para toda a subárvore.
    cod_categoria_fiscal = Column(
        Integer, ForeignKey('fluxo_categoria_fiscal.seq_categoria_fiscal'))
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    # F10.3 (R29): autor da criação — nullable, linha legada não ganha autor
    # fabricado (migração 0036).
    cod_pessoa_inclusao = Column(Integer, nullable=True)
    ind_status = Column(String(1), default='A', nullable=False)
    # Setor responsável pela previsão (previsao R24) — marcação PRÓPRIA, no
    # padrão da categoria fiscal: marca-se o bloco e as folhas herdam; o setor
    # efetivo é derivado por `setor_previsao_service.setor_resolvido`.
    seq_setor_previsao = Column(
        Integer, ForeignKey('fluxo_setor_previsao.seq_setor_previsao'))

    pai = relationship('Qualificador', remote_side=[seq_qualificador], backref='filhos')
    categoria_fiscal = relationship('CategoriaFiscal')
    setor_previsao = relationship('SetorPrevisao')

    def _erro_ciclo(self):
        from ..services.validacao import RegraNegocioError

        return RegraNegocioError(
            f"A hierarquia do qualificador {self.num_qualificador} tem um "
            "ciclo — corrija o qualificador pai antes de continuar"
        )

    @property
    def get_root(self):
        """Raiz da árvore.

        ⚠️ Era `while node.pai: node = node.pai`, SEM proteção. Num ciclo isso
        não levantava nada: **travava a thread para sempre**. Pior que os 500 de
        `nivel`/`path_completo` (que ao menos terminam), porque `tipo_fluxo`
        depende daqui e aparece em ~47 pontos — e produção roda
        `gunicorn --workers 1`, então UMA requisição derrubava o app inteiro.

        A guarda de ciclo do serviço impede CRIAR o estado; esta impede que
        dado legado, importação ou escrita direta no banco travem a aplicação.
        """
        node = self
        vistos = {self.seq_qualificador}
        while node.pai:
            node = node.pai
            if node.seq_qualificador in vistos:
                raise self._erro_ciclo()
            vistos.add(node.seq_qualificador)
        return node

    @property
    def filhos_ativos_ordenados(self):
        """Filhos ativos em ordem numérica por segmento (R40)."""
        return sorted((f for f in self.filhos if f.ind_status == 'A'),
                      key=lambda f: chave_codigo(f.num_qualificador))

    @property
    def tipo_fluxo(self):
        root_num = self.get_root.num_qualificador
        if root_num.startswith('1'):
            return 'receita'
        elif root_num.startswith('2'):
            return 'despesa'
        return 'indefinido'

    @property
    def nivel(self):
        """Profundidade na árvore. Iterativo, não recursivo: em ciclo a
        recursão dava `RecursionError` (500), e o R1 diz que erro de negócio
        nunca vira 500."""
        nivel = 0
        node = self
        vistos = {self.seq_qualificador}
        while node.cod_qualificador_pai is not None:
            node = node.pai
            if node is None:
                break
            if node.seq_qualificador in vistos:
                raise self._erro_ciclo()
            vistos.add(node.seq_qualificador)
            nivel += 1
        return nivel

    @property
    def path_completo(self):
        """Caminho da raiz até aqui. Iterativo pelo mesmo motivo do `nivel`."""
        partes = [self.dsc_qualificador]
        node = self
        vistos = {self.seq_qualificador}
        while node.cod_qualificador_pai is not None:
            node = node.pai
            if node is None:
                break
            if node.seq_qualificador in vistos:
                raise self._erro_ciclo()
            vistos.add(node.seq_qualificador)
            partes.append(node.dsc_qualificador)
        return " > ".join(reversed(partes))

    def get_todos_filhos(self, _vistos=None):
        """Descendentes ativos. `_vistos` corta ciclo — a descida também pode
        não terminar se a árvore estiver ciclada."""
        if _vistos is None:
            _vistos = {self.seq_qualificador}
        result = []
        for filho in self.filhos:
            if filho.ind_status != 'A':
                continue
            if filho.seq_qualificador in _vistos:
                raise self._erro_ciclo()
            _vistos.add(filho.seq_qualificador)
            result.append(filho)
            result.extend(filho.get_todos_filhos(_vistos))
        return result

    def is_folha(self):
        return len([f for f in self.filhos if f.ind_status == 'A']) == 0


@event.listens_for(Qualificador, 'after_insert')
def _atribuir_rubrica_raiz(mapper, connection, alvo):
    """Raiz nula na criação ⇒ raiz = próprio seq (R26).

    Evento ORM, não responsabilidade do chamador: vale para serviço, seeds e
    testes que criam direto — o chamador nº N+1 esqueceria. O UPDATE roda na
    mesma transação do INSERT.
    """
    if alvo.cod_rubrica_raiz is None:
        connection.execute(
            Qualificador.__table__.update()
            .where(Qualificador.__table__.c.seq_qualificador == alvo.seq_qualificador)
            .values(cod_rubrica_raiz=alvo.seq_qualificador)
        )
        # set_committed_value: reflete o valor no objeto sem marcá-lo sujo
        # (atribuição direta dentro do flush agendaria um UPDATE redundante).
        from sqlalchemy.orm.attributes import set_committed_value

        set_committed_value(alvo, 'cod_rubrica_raiz', alvo.seq_qualificador)
