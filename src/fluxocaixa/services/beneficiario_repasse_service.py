"""Beneficiários de repasse (desembolso R92–R93; CH-49a).

A rubrica é informada pelo código no plano do exercício corrente e guardada
pela RAIZ (atravessa os exercícios). Um beneficiário ativo por órgão e por
rubrica: a dotação do público é por rubrica, sem órgão, e a carga e a
planilha identificam o beneficiário pelo código do órgão.
"""
from __future__ import annotations

from types import SimpleNamespace

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..models.repasse import GRUPOS, REFERENCIAS
from ..utils import relogio
from .natureza_rubrica_service import (MSG_RUBRICA_VAZIA, MSG_SEM_PLANO, _folha_de_despesa, _raiz,
                                       msg_rubrica_folha, msg_rubrica_inexistente)
from .validacao import RegraNegocioError

MAX_NOME = 100
MSG_NOME = f"Informe o nome do beneficiário (até {MAX_NOME} caracteres)."
MSG_GRUPO = ("O grupo deve ser P (poderes e órgãos autônomos), C (câmara municipal) ou O (outros repasses "
             "obrigatórios).")
MSG_REFERENCIA = "A referência deve ser S (dotação ÷ 12) ou N (informativa)."
MSG_NAO_ENCONTRADO = "Beneficiário de repasse não encontrado."
MSG_INATIVO = "Beneficiário inativo não pode ser alterado."
MSG_JA_INATIVO = "O beneficiário já está inativo."
MSG_ORGAO_VAZIO = "Informe o órgão."
MSG_CONTROLE = "O texto não pode ter caracteres de controle."
GRUPO_DA_ESFERA = {'estadual': 'P', 'municipal': 'C', 'outro': 'O'}


def msg_orgao(codigo) -> str:
    return f"Órgão {codigo} inexistente ou inativo."


def msg_orgao_repetido(codigo) -> str:
    return f"O órgão {codigo} já tem beneficiário de repasse ativo."


def msg_rubrica_repetida(codigo) -> str:
    return f"A rubrica {codigo} já é de outro beneficiário de repasse ativo."


def _texto(valor) -> str:
    return valor.strip() if isinstance(valor, str) else ('' if valor is None else str(valor).strip())


def grupo_padrao() -> str:
    """R93: estadual → P, municipal → C, outro → O."""
    from .alertas.catalogo import esfera_do_ente

    return GRUPO_DA_ESFERA.get(esfera_do_ente(), 'P')


def validar(dados: dict, seq_atual: int | None = None) -> dict:
    """R92: campos normalizados ou RegraNegocioError com a primeira recusa."""
    from ..models import BeneficiarioRepasse as B
    from ..models import Orgao, Qualificador
    from .qualificador_service import exercicio_corrente

    for campo in ('nom_beneficiario', 'cod_orgao', 'num_rubrica', 'cod_grupo', 'ind_referencia'):
        if any(ord(c) < 32 or ord(c) == 127 for c in _texto(dados.get(campo))):
            raise RegraNegocioError(MSG_CONTROLE)
    nome = " ".join(_texto(dados.get('nom_beneficiario')).split())
    if not nome or len(nome) > MAX_NOME:
        raise RegraNegocioError(MSG_NOME)
    orgao_txt = _texto(dados.get('cod_orgao'))
    if not orgao_txt:
        raise RegraNegocioError(MSG_ORGAO_VAZIO)
    orgao = None
    if orgao_txt.isascii() and orgao_txt.isdigit() and len(orgao_txt) <= 9:
        orgao = db.session.get(Orgao, int(orgao_txt))
    if orgao is None or orgao.ind_status != 'A':
        raise RegraNegocioError(msg_orgao(orgao_txt[:20]))
    grupo = _texto(dados.get('cod_grupo')).upper()
    if grupo not in GRUPOS:
        raise RegraNegocioError(MSG_GRUPO)
    referencia = _texto(dados.get('ind_referencia')).upper() or 'S'
    if referencia not in REFERENCIAS:
        raise RegraNegocioError(MSG_REFERENCIA)
    codigo = _texto(dados.get('num_rubrica'))[:60]
    if not codigo:
        raise RegraNegocioError(MSG_RUBRICA_VAZIA)
    plano = exercicio_corrente()
    if plano is None:
        raise RegraNegocioError(MSG_SEM_PLANO)
    do_codigo = Qualificador.query.filter_by(num_ano_exercicio=plano, num_qualificador=codigo).all()
    if not do_codigo:
        raise RegraNegocioError(msg_rubrica_inexistente(codigo, plano))
    rubrica = next((q for q in do_codigo if q.ind_status == 'A'), None)
    if not _folha_de_despesa(rubrica):
        raise RegraNegocioError(msg_rubrica_folha(codigo))
    raiz = _raiz(rubrica)
    outros = B.query.filter(B.ind_status == 'A')
    if seq_atual is not None:
        outros = outros.filter(B.seq_beneficiario_repasse != seq_atual)
    if outros.filter(B.cod_orgao == orgao.cod_orgao).first() is not None:
        raise RegraNegocioError(msg_orgao_repetido(orgao.cod_orgao))
    if outros.filter(B.cod_rubrica_raiz == raiz).first() is not None:
        raise RegraNegocioError(msg_rubrica_repetida(codigo))
    return {'nom_beneficiario': nome, 'cod_orgao': orgao.cod_orgao, 'cod_rubrica_raiz': raiz,
            'cod_grupo': grupo, 'ind_referencia': referencia}


def obter(seq):
    from ..models import BeneficiarioRepasse

    beneficiario = (db.session.get(BeneficiarioRepasse, seq)
                    if isinstance(seq, int) and 0 < seq <= 2 ** 31 - 1 else None)
    if beneficiario is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADO)
    return beneficiario


def _gravar(dados: dict) -> None:
    """Commit; a corrida que escapa da validação (índice parcial) vira conflito
    com a mensagem do órgão ou da rubrica (revisão B1 da 49a)."""
    from sqlalchemy.exc import IntegrityError

    from .validacao import ConflitoError

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        texto = f"{msg_orgao_repetido(dados['cod_orgao'])} Ou a rubrica já é de outro beneficiário ativo."
        raise ConflitoError(texto) from None


def criar(dados: dict):
    from ..models import BeneficiarioRepasse

    normal = validar(dados)
    beneficiario = BeneficiarioRepasse(**normal, ind_status='A', dat_inclusao=relogio.hoje(),
                                       cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(beneficiario)
    _gravar(normal)
    return beneficiario


def alterar(seq: int, dados: dict):
    beneficiario = obter(seq)
    if beneficiario.ind_status != 'A':
        raise RegraNegocioError(MSG_INATIVO)
    normal = validar(dados, seq_atual=beneficiario.seq_beneficiario_repasse)
    for campo, valor in normal.items():
        setattr(beneficiario, campo, valor)
    beneficiario.dat_alteracao, beneficiario.cod_pessoa_alteracao = relogio.hoje(), cod_pessoa_atual()
    _gravar(normal)
    return beneficiario


def inativar(seq: int):
    beneficiario = obter(seq)
    if beneficiario.ind_status != 'A':
        raise RegraNegocioError(MSG_JA_INATIVO)
    beneficiario.ind_status = 'I'
    beneficiario.dat_alteracao, beneficiario.cod_pessoa_alteracao = relogio.hoje(), cod_pessoa_atual()
    db.session.commit()
    return beneficiario


def ativos() -> list:
    from ..models import BeneficiarioRepasse as B

    return B.query.filter_by(ind_status='A').order_by(B.cod_grupo, B.cod_orgao).all()


def raizes_de_repasse() -> set:
    """Raízes das rubricas dos beneficiários ativos (CH-49e: saem do pago do painel)."""
    from ..models import BeneficiarioRepasse as B

    return {r for (r,) in db.session.query(B.cod_rubrica_raiz).filter(B.ind_status == 'A')}


def listar(situacao: str = 'ativo') -> list:
    """R93: beneficiários com o órgão e a rubrica do plano corrente."""
    from ..models import BeneficiarioRepasse as B
    from ..models import Orgao
    from .natureza_rubrica_service import PlanoRubricas
    from .qualificador_service import exercicio_corrente

    consulta = B.query
    if situacao == 'ativo':
        consulta = consulta.filter(B.ind_status == 'A')
    elif situacao == 'inativo':
        consulta = consulta.filter(B.ind_status == 'I')
    beneficiarios = consulta.order_by(B.cod_grupo, B.cod_orgao, B.seq_beneficiario_repasse).all()
    plano = exercicio_corrente()
    rubricas = PlanoRubricas(plano) if plano else None
    orgaos = {o.cod_orgao: o.nom_orgao for o in Orgao.query.filter(
        Orgao.cod_orgao.in_({b.cod_orgao for b in beneficiarios} or {-1}))}
    saida = []
    for b in beneficiarios:
        rubrica = rubricas.rubrica(b.cod_rubrica_raiz) if rubricas else None
        saida.append(SimpleNamespace(
            b=b, nome_orgao=orgaos.get(b.cod_orgao, ""), grupo=GRUPOS[b.cod_grupo],
            referencia=REFERENCIAS[b.ind_referencia],
            rubrica=f"{rubrica.num_qualificador} — {rubrica.dsc_qualificador}" if rubrica else "fora do plano corrente",
            num_rubrica=rubrica.num_qualificador if rubrica else ""))
    return saida
