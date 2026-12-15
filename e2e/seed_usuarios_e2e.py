"""Cria usuários de teste E2E — executado pelo start-server.sh antes do uvicorn.

Importa create_app() para migrar/seedar o banco descartável e então garante
um usuário com perfil CONSULTA para os testes de visibilidade por permissão.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from fluxocaixa import create_app  # noqa: E402

create_app()

from fluxocaixa.auth.service import gerar_hash  # noqa: E402
from fluxocaixa.models import Perfil, Usuario, UsuarioPerfil  # noqa: E402
from fluxocaixa.models.base import db  # noqa: E402
from fluxocaixa.utils import relogio  # noqa: E402

LOGIN = "consulta.e2e"
SENHA = "E2e-Consulta-123"

if not Usuario.query.filter_by(nom_usuario=LOGIN).first():
    usuario = Usuario(
        nom_usuario=LOGIN,
        nom_completo="Usuário Consulta (E2E)",
        txt_hash_senha=gerar_hash(SENHA),
        ind_troca_senha='N',
        ind_status='A',
    )
    db.session.add(usuario)
    db.session.commit()

    perfil = Perfil.query.filter_by(cod_perfil='CONSULTA').first()
    db.session.add(UsuarioPerfil(seq_usuario=usuario.seq_usuario, seq_perfil=perfil.seq_perfil))
    db.session.commit()

# Usuário de perfil EXTRACAO — telas de extração (executa/consulta fontes)
LOGIN_EXTRACAO = "extracao.e2e"
SENHA_EXTRACAO = "E2e-Extracao-123"
if not Usuario.query.filter_by(nom_usuario=LOGIN_EXTRACAO).first():
    usuario_ext = Usuario(
        nom_usuario=LOGIN_EXTRACAO,
        nom_completo="Usuário Extração (E2E)",
        txt_hash_senha=gerar_hash(SENHA_EXTRACAO),
        ind_troca_senha='N',
        ind_status='A',
    )
    db.session.add(usuario_ext)
    db.session.commit()
    perfil_ext = Perfil.query.filter_by(cod_perfil='EXTRACAO').first()
    db.session.add(UsuarioPerfil(seq_usuario=usuario_ext.seq_usuario, seq_perfil=perfil_ext.seq_perfil))
    db.session.commit()

# Qualificador dedicado com lançamento — usado pelo teste de exclusão com
# confirmação (validacoes.spec.ts). Fica numa raiz própria (9) para não
# interferir na árvore de demonstração.
from datetime import date, datetime  # noqa: E402
from decimal import Decimal  # noqa: E402

from fluxocaixa.models import Movimento, OrigemLancamento, Qualificador, TipoLancamento  # noqa: E402

if not Qualificador.query.filter_by(num_qualificador='9.9.9').first():
    q = Qualificador(
        num_qualificador='9.9.9',
        dsc_qualificador='Rubrica E2E Exclusao',
        ind_status='A',
    )
    db.session.add(q)
    db.session.commit()

    tipo = TipoLancamento.query.filter_by(dsc_tipo_lancamento='Entrada').first()
    origem = OrigemLancamento.query.filter_by(dsc_origem_lancamento='Manual').first()
    db.session.add(
        Movimento(
            dat_lancamento=relogio.hoje(),  # no exercício do qualificador (cascata da inativação)
            seq_qualificador=q.seq_qualificador,
            val_lancamento=Decimal("123.45"),
            cod_tipo_lancamento=tipo.cod_tipo_lancamento,
            cod_origem_lancamento=origem.cod_origem_lancamento,
            cod_pessoa_inclusao=1,
            ind_status='A',
        )
    )
    db.session.commit()

# Usuário dedicado ao teste de revogação de sessão (seguranca.spec.ts). Precisa
# ser SÓ dele: o teste troca a senha, o que revoga todas as sessões daquele
# usuário — usar o admin derrubaria o storageState dos outros specs.
from fluxocaixa.auth.service import gerar_hash as _gerar_hash  # noqa: E402
from fluxocaixa.models.usuario import Usuario as _Usuario  # noqa: E402

if _Usuario.query.filter_by(nom_usuario='sessao.e2e').first() is None:
    _u = _Usuario(
        nom_usuario='sessao.e2e',
        nom_completo='Usuário Sessão E2E',
        txt_hash_senha=_gerar_hash('E2e-Sessao-123'),
        ind_troca_senha='N',
        ind_status='A',
    )
    db.session.add(_u)
    db.session.commit()
    _perfil = Perfil.query.filter_by(cod_perfil='CONSULTA').first()
    db.session.add(UsuarioPerfil(seq_usuario=_u.seq_usuario,
                                 seq_perfil=_perfil.seq_perfil))
    db.session.commit()

# Usuário dedicado ao teste de bloqueio por tentativas (seguranca.spec.ts).
# Precisa ser SÓ dele: o teste o bloqueia por 15 minutos de propósito, e
# bloquear um usuário compartilhado derrubaria os demais specs.
if _Usuario.query.filter_by(nom_usuario='bloqueio.e2e').first() is None:
    _ub = _Usuario(
        nom_usuario='bloqueio.e2e',
        nom_completo='Usuário Bloqueio E2E',
        txt_hash_senha=_gerar_hash('E2e-Bloqueio-123'),
        ind_troca_senha='N',
        ind_status='A',
    )
    db.session.add(_ub)
    db.session.commit()
    db.session.add(UsuarioPerfil(
        seq_usuario=_ub.seq_usuario,
        seq_perfil=Perfil.query.filter_by(cod_perfil='CONSULTA').first().seq_perfil))
    db.session.commit()

# Rubrica com marcação HTML na descrição, para o teste de XSS armazenado
# (seguranca.spec.ts). A descrição é campo LIVRE — o serviço valida o formato do
# CÓDIGO e a unicidade, não o conteúdo —, e é assim que o payload entra pela
# porta legítima de cadastro (perfil OPERADOR basta). Raiz própria (8) para não
# poluir a árvore de demonstração nem o DFC dos outros specs.
_DSC_XSS = '<img src=x onerror="window.__xss_e2e=1">Rubrica'
if not Qualificador.query.filter_by(num_qualificador='8.8.8').first():
    _q_xss = Qualificador(
        num_qualificador='8.8.8',
        dsc_qualificador=_DSC_XSS,
        ind_status='A',
    )
    db.session.add(_q_xss)
    db.session.commit()

    _tipo = TipoLancamento.query.filter_by(dsc_tipo_lancamento='Entrada').first()
    _origem = OrigemLancamento.query.filter_by(dsc_origem_lancamento='Manual').first()
    db.session.add(
        Movimento(
            dat_lancamento=date(2026, 7, 1),
            seq_qualificador=_q_xss.seq_qualificador,
            val_lancamento=Decimal("456.78"),
            cod_tipo_lancamento=_tipo.cod_tipo_lancamento,
            cod_origem_lancamento=_origem.cod_origem_lancamento,
            cod_pessoa_inclusao=1,
            ind_status='A',
        )
    )
    db.session.commit()

# Fundo pendente de revisão para o teste de aprovação (fundos.spec.ts).
from fluxocaixa.models import FundoInvestimento, SistemaExterno  # noqa: E402
from fluxocaixa.services.fundo_service import upsert_fundo_pendente  # noqa: E402

if not SistemaExterno.query.filter_by(txt_sigla='SIS_E2E').first():
    db.session.add(SistemaExterno(txt_sigla='SIS_E2E', dsc_sistema_origem='Sistema E2E'))
    db.session.commit()

if not FundoInvestimento.query.filter_by(cod_fundo='9911').first():
    upsert_fundo_pendente('9911', 'Fundo Pendente E2E', 'SIS_E2E')

# Conta + saldos no modelo novo — dão conteúdo às visões da tela de saldos
# (agregado e por fundo) e opções aos selects do modal (fundos.spec/saldos).
from datetime import date as _date  # noqa: E402
from decimal import Decimal as _Dec  # noqa: E402

from fluxocaixa.models import DomicilioBancario  # noqa: E402
from fluxocaixa.services.fundo_service import criar_fundo, garantir_fundo_geral  # noqa: E402
from fluxocaixa.services.saldo_fundo_service import gravar_saldo  # noqa: E402

if not DomicilioBancario.query.filter_by(cod_banco='104', num_agencia='0001', num_conta='E2E-1').first():
    db.session.add(DomicilioBancario(cod_banco='104', num_agencia='0001', num_conta='E2E-1',
                                 dsc_conta='Conta E2E'))
    db.session.commit()

# Conta inativa de massa (contas-bancarias.spec.ts — reativação pela tela).
# Dados fictícios, como tudo neste seed.
if not DomicilioBancario.query.filter_by(cod_banco='237', num_agencia='0009', num_conta='INAT-1').first():
    db.session.add(DomicilioBancario(cod_banco='237', num_agencia='0009', num_conta='INAT-1',
                                 dsc_conta='Conta E2E Inativa', ind_status='I',
                                 dat_inativacao=relogio.hoje()))
    db.session.commit()

_conta_e2e = DomicilioBancario.query.filter_by(cod_banco='104', num_agencia='0001', num_conta='E2E-1').first()
_geral = garantir_fundo_geral()
if not FundoInvestimento.query.filter_by(cod_fundo='FIE2E').first():
    criar_fundo('FIE2E', 'Fundo Investimento E2E')
_fie2e = FundoInvestimento.query.filter_by(cod_fundo='FIE2E').first()

# Instrumento CDB com carência (change tipo-instrumento-financeiro) — massa
# do filtro por tipo em fundos.spec.ts e do split líquido × carência em
# fontes_recurso.spec.ts. Ilha 2048.
from fluxocaixa.services.fundo_service import resolver_tipo_instrumento  # noqa: E402

if not FundoInvestimento.query.filter_by(cod_fundo='CDBE2E').first():
    criar_fundo('CDBE2E', 'CDB Carencia E2E',
                seq_tipo_instrumento=resolver_tipo_instrumento(
                    'CDB').seq_tipo_instrumento,
                ind_liquidez_imediata='N',
                dat_vencimento=_date(2048, 12, 31))
_cdbe2e = FundoInvestimento.query.filter_by(cod_fundo='CDBE2E').first()

from fluxocaixa.models import PosicaoFundo  # noqa: E402

if not PosicaoFundo.query.filter_by(seq_conta=_conta_e2e.seq_conta).first():
    gravar_saldo(seq_conta=_conta_e2e.seq_conta, seq_fundo=_geral.seq_fundo,
                 dat_saldo=_date(2025, 4, 1), val_saldo=_Dec("100000.00"))
    gravar_saldo(seq_conta=_conta_e2e.seq_conta, seq_fundo=_fie2e.seq_fundo,
                 dat_saldo=_date(2025, 4, 1), val_saldo=_Dec("50000.00"),
                 val_aplicacoes=_Dec("1000.00"))
    # Posição do CDB com carência — alimenta o "aplicado com carência" do
    # painel de disponibilidade (fontes_recurso.spec.ts)
    gravar_saldo(seq_conta=_conta_e2e.seq_conta, seq_fundo=_cdbe2e.seq_fundo,
                 dat_saldo=_date(2025, 4, 1), val_saldo=_Dec("20000.00"))

# --- Editor de layout / conector de arquivo (editor-layout.spec.ts) ---
# Contas (número canônico só-dígitos, como o parser normaliza) + uma pasta
# com um CSV de amostra de nome FIXO (sem placeholder de data → "executar
# agora" no dia corrente o encontra).
for _num in ("123456", "987654"):
    if not DomicilioBancario.query.filter_by(cod_banco="104", num_agencia="0001", num_conta=_num).first():
        db.session.add(DomicilioBancario(cod_banco="104", num_agencia="0001",
                                     num_conta=_num, dsc_conta=f"Conta arquivo {_num}"))
db.session.commit()

_fixt_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "fixtures")
os.makedirs(_fixt_dir, exist_ok=True)
_amostra = (
    "Banco;Agência;Conta;Data;Descrição;Saldo\n"
    "104;0001;12345-6;10/07/2026;9999-FUNDO ALFA E2E;1.234,56\n"
    "104;0001;98765-4;10/07/2026;8888-FUNDO BETA E2E;7.890,12\n"
)
with open(os.path.join(_fixt_dir, "AMOSTRA_EXTRATO.csv"), "w", encoding="utf-8-sig", newline="") as _f:
    _f.write(_amostra)

# ---------------------------------------------------------------------------
# Motor de mapeamentos (F4.2b): vocabulário + staging para o preview da regra.
# Identificadores TODOS fictícios (repo público): natureza 1112xxxx, UG 999xxx.
# ---------------------------------------------------------------------------
from fluxocaixa.models import (  # noqa: E402
    EtlStaging, ExecucaoExtracao, FonteExtracao, SistemaExterno, TermoRegra,
)

for _nom, _origem, _campo, _tipo in (
    ("Natureza", "ATRIBUTO", "natureza", "TEXTO"),
    ("Unidade Gestora", "ATRIBUTO", "ug", "TEXTO"),
    ("Valor", "COLUNA", "val_referencia", "NUMERO"),
):
    if not TermoRegra.query.filter_by(nom_termo=_nom).first():
        db.session.add(TermoRegra(nom_termo=_nom, cod_origem_campo=_origem,
                                  nom_campo=_campo, cod_tipo=_tipo, ind_status='A'))
db.session.commit()

_sis = SistemaExterno.query.filter_by(txt_sigla="SIS_E2E").first()
if _sis is None:
    _sis = SistemaExterno(txt_sigla="SIS_E2E", dsc_sistema_origem="Sistema E2E")
    db.session.add(_sis)
    db.session.commit()

# Qualificador folha de receita para o item do mapeamento
if not Qualificador.query.filter_by(num_qualificador='1.9.9').first():
    _raiz = Qualificador.query.filter_by(num_qualificador='1').first()
    if _raiz is None:
        _raiz = Qualificador(num_qualificador='1', dsc_qualificador='Receitas E2E',
                             ind_status='A')
        db.session.add(_raiz)
        db.session.commit()
    db.session.add(Qualificador(num_qualificador='1.9.9',
                                dsc_qualificador='Receita E2E Mapeável',
                                cod_qualificador_pai=_raiz.seq_qualificador,
                                ind_status='A'))
    db.session.commit()

# Qualificador folha de DESPESA para o item misto do mapeamento (change
# mapeamento-sem-dimensao-receita-despesa: receita e despesa convivem)
if not Qualificador.query.filter_by(num_qualificador='2.9.9').first():
    _raiz2 = Qualificador.query.filter_by(num_qualificador='2').first()
    if _raiz2 is None:
        _raiz2 = Qualificador(num_qualificador='2', dsc_qualificador='Despesas E2E',
                              ind_status='A')
        db.session.add(_raiz2)
        db.session.commit()
    db.session.add(Qualificador(num_qualificador='2.9.9',
                                dsc_qualificador='Despesa E2E Mapeável',
                                cod_qualificador_pai=_raiz2.seq_qualificador,
                                ind_status='A'))
    db.session.commit()

# Fonte de destino LANCAMENTO + linhas de staging para o preview casar
_fonte = FonteExtracao.query.filter_by(nom_fonte="Fonte E2E Lancamento").first()
if _fonte is None:
    _fonte = FonteExtracao(
        nom_fonte="Fonte E2E Lancamento", cod_tipo_conector="DEMO_MANUAL",
        cod_destino="LANCAMENTO", seq_sistema_origem=_sis.seq_sistema_origem,
        json_config={}, ind_status='A',
    )
    db.session.add(_fonte)
    db.session.commit()

if not EtlStaging.query.filter_by(seq_fonte_extracao=_fonte.seq_fonte_extracao).first():
    _exec = ExecucaoExtracao(
        seq_fonte_extracao=_fonte.seq_fonte_extracao,
        dat_inicio_execucao=date(2026, 7, 10), cod_disparo="MANUAL",
        cod_status="SUCESSO", dat_janela_inicio=date(2026, 7, 10),
        dat_janela_fim=date(2026, 7, 10),
    )
    db.session.add(_exec)
    db.session.flush()
    for _nat, _ug, _val in (("11120001", "999001", "100.00"),
                            ("11120002", "999002", "200.00"),
                            ("22220003", "999001", "300.00")):
        db.session.add(EtlStaging(
            seq_fonte_extracao=_fonte.seq_fonte_extracao,
            seq_execucao_extracao=_exec.seq_execucao_extracao,
            num_ano_exercicio=2026, dat_referencia=date(2026, 7, 10),
            val_referencia=Decimal(_val),
            json_atributos={"natureza": _nat, "ug": _ug, "valor": _val},
            ind_status_processamento='0',
        ))
    db.session.commit()

# Sobreposição ao salvar (change avisar-sobreposicao-antes-de-salvar): ano 2033
# próprio do spec, linhas em outubro que "Natureza começa com '1112'" e
# "Unidade Gestora = '999001'" pegam em comum (uma).
if not EtlStaging.query.filter_by(seq_fonte_extracao=_fonte.seq_fonte_extracao,
                                  num_ano_exercicio=2033).first():
    _exec33 = ExecucaoExtracao(
        seq_fonte_extracao=_fonte.seq_fonte_extracao,
        dat_inicio_execucao=date(2033, 10, 10), cod_disparo="MANUAL",
        cod_status="SUCESSO", dat_janela_inicio=date(2033, 10, 10),
        dat_janela_fim=date(2033, 10, 10),
    )
    db.session.add(_exec33)
    db.session.flush()
    for _nat, _ug, _val in (("11120001", "999001", "100.00"),
                            ("11120002", "999002", "200.00")):
        db.session.add(EtlStaging(
            seq_fonte_extracao=_fonte.seq_fonte_extracao,
            seq_execucao_extracao=_exec33.seq_execucao_extracao,
            num_ano_exercicio=2033, dat_referencia=date(2033, 10, 10),
            val_referencia=Decimal(_val),
            json_atributos={"natureza": _nat, "ug": _ug, "valor": _val},
            ind_status_processamento='0',
        ))
    db.session.commit()

# Conta Única (change definir-conta-de-destino-do-lancamento-automatico): o
# lançamento automático vai para ela quando a fonte não tem conta de destino.
from fluxocaixa.models import DomicilioBancario as _ContaE2E  # noqa: E402
from fluxocaixa.models.classificacao_conta import TipoDomicilioBancario as _TipoContaE2E  # noqa: E402

_tipo_unica = _TipoContaE2E.query.filter_by(txt_sigla="CONTA_UNICA").first()
if _tipo_unica is not None and not _ContaE2E.query.filter_by(
        seq_tipo_conta=_tipo_unica.seq_tipo_conta, ind_status="A").first():
    _conta_unica = _ContaE2E.query.filter_by(cod_banco="999", num_agencia="0999",
                                             num_conta="999001").first()
    if _conta_unica is None:
        _conta_unica = _ContaE2E(cod_banco="999", num_agencia="0999", num_conta="999001",
                                 dsc_conta="Conta Única E2E", ind_status="A")
        db.session.add(_conta_unica)
    _conta_unica.seq_tipo_conta = _tipo_unica.seq_tipo_conta
    db.session.commit()

# --- Processamento (F4.3) --------------------------------------------------
# Sistema de origem PRÓPRIO: a unicidade do mapeamento é (ano, tipo, sistema),
# e o spec da F4.2b cria mapeamentos 2026/Receita em SIS_E2E — disputar o mesmo
# sistema faria um quebrar o outro.
from fluxocaixa.models import RegraClassificacao, Classificacao  # noqa: E402

_sis_proc = SistemaExterno.query.filter_by(txt_sigla="SIS_E2E_PROC").first()
if _sis_proc is None:
    _sis_proc = SistemaExterno(txt_sigla="SIS_E2E_PROC",
                              dsc_sistema_origem="Sistema E2E Processamento")
    db.session.add(_sis_proc)
    db.session.commit()

_fonte_proc = FonteExtracao.query.filter_by(nom_fonte="Fonte E2E Processamento").first()
if _fonte_proc is None:
    _fonte_proc = FonteExtracao(
        nom_fonte="Fonte E2E Processamento", cod_tipo_conector="DEMO_MANUAL",
        cod_destino="LANCAMENTO", seq_sistema_origem=_sis_proc.seq_sistema_origem,
        json_config={}, ind_status='A',
    )
    db.session.add(_fonte_proc)
    db.session.commit()

if not EtlStaging.query.filter_by(
        seq_fonte_extracao=_fonte_proc.seq_fonte_extracao).first():
    _exec_proc = ExecucaoExtracao(
        seq_fonte_extracao=_fonte_proc.seq_fonte_extracao,
        dat_inicio_execucao=date(2026, 7, 10), cod_disparo="MANUAL",
        cod_status="SUCESSO", dat_janela_inicio=date(2026, 7, 10),
        dat_janela_fim=date(2026, 7, 10),
    )
    db.session.add(_exec_proc)
    db.session.flush()
    for _nat, _ug, _val in (("11120001", "999001", "100.00"),
                            ("11120002", "999002", "200.00"),
                            ("22220003", "999001", "300.00")):
        db.session.add(EtlStaging(
            seq_fonte_extracao=_fonte_proc.seq_fonte_extracao,
            seq_execucao_extracao=_exec_proc.seq_execucao_extracao,
            num_ano_exercicio=2026, dat_referencia=date(2026, 7, 10),
            val_referencia=Decimal(_val),
            json_atributos={"natureza": _nat, "ug": _ug, "valor": _val},
            ind_status_processamento='0',
        ))
    db.session.commit()

# regra casa com as 2 linhas de natureza 1112xxxx
if not Classificacao.query.filter_by(
        seq_sistema_origem=_sis_proc.seq_sistema_origem).first():
    _q = Qualificador.query.filter_by(num_qualificador='1.9.9').first()
    _map = Classificacao(
        num_ano_exercicio=2026,
        seq_sistema_origem=_sis_proc.seq_sistema_origem,
        dsc_mapeamento='Mapeamento E2E Receita', ind_status='A',
    )
    _map.itens.append(RegraClassificacao(
        seq_qualificador=_q.seq_qualificador,
        txt_regra="Natureza começa com '1112'",
        ind_inversao_sinal='0', ind_status='A',
    ))
    db.session.add(_map)
    db.session.commit()

# ---------------------------------------------------------------------------
# Massa do relatório de KPIs (kpis.spec.ts) — ilha de datas 2031-07, fora do
# alcance do seed demo (2022–2026). Valores fictícios.
# ---------------------------------------------------------------------------

from fluxocaixa.models import DomicilioBancario, FundoInvestimento, CanalSaldo  # noqa: E402
from fluxocaixa.services.saldo_fundo_service import gravar_saldo  # noqa: E402

def _conta_kpi(cod_banco, num_conta):
    conta = DomicilioBancario.query.filter_by(
        cod_banco=cod_banco, num_agencia="0001", num_conta=num_conta
    ).first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=cod_banco, num_agencia="0001",
                              num_conta=num_conta, dsc_conta=f"Conta KPI {num_conta}")
        db.session.add(conta)
        db.session.commit()
    return conta

_conta_kpi_1 = _conta_kpi("001", "KPI-1")
_conta_kpi_2 = _conta_kpi("104", "KPI-2")

if FundoInvestimento.query.filter_by(cod_fundo="9902").first() is None:
    from fluxocaixa.services.fundo_service import resolver_tipo_instrumento
    _tipo_manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").first()
    db.session.add(FundoInvestimento(cod_fundo="9902", dsc_fundo="Fundo KPI E2E",
                         seq_tipo_origem=_tipo_manual.seq_tipo_origem_saldo,
                         seq_tipo_instrumento=resolver_tipo_instrumento(
                             'FUNDO').seq_tipo_instrumento))
    db.session.commit()
_fundo_kpi = FundoInvestimento.query.filter_by(cod_fundo="9902").first()

from fluxocaixa.models import PosicaoFundo  # noqa: E402

def _saldo_kpi(conta, dat, valor):
    existe = PosicaoFundo.query.filter_by(
        seq_conta=conta.seq_conta, seq_fundo=_fundo_kpi.seq_fundo,
        dat_saldo=dat, ind_status='A',
    ).first()
    if existe is None:
        gravar_saldo(seq_conta=conta.seq_conta, seq_fundo=_fundo_kpi.seq_fundo,
                     dat_saldo=dat, val_saldo=Decimal(valor),
                     val_aplicacoes=Decimal("0"), val_resgates=Decimal("0"),
                     sigla_tipo_origem="MANUAL", sigla_sistema_origem=None)

_saldo_kpi(_conta_kpi_1, date(2031, 7, 10), "900.00")
_saldo_kpi(_conta_kpi_1, date(2031, 7, 15), "1000.00")
_saldo_kpi(_conta_kpi_2, date(2031, 7, 15), "500.00")

# Conciliação contábil × bancária por conta (conciliacao_contas.spec.ts): data
# no PASSADO — a planilha da posição contábil recusa data futura. Fictício.
_conta_conc = _conta_kpi("967", "CONC-1")
_saldo_kpi(_conta_conc, date(1995, 6, 1), "150.00")

def _qualificador_com_pais(qual_num, dsc_prefixo="Rubrica"):
    """Cria (ou reusa) o qualificador garantindo a cadeia de pais — sem isso a
    rubrica vira raiz órfã e fica fora da árvore/totais do DFC."""
    _q = Qualificador.query.filter_by(num_qualificador=qual_num).first()
    if _q is not None:
        return _q
    _partes = qual_num.split('.')
    _pai = _qualificador_com_pais('.'.join(_partes[:-1]), dsc_prefixo) \
        if len(_partes) > 1 else None
    _q = Qualificador(num_qualificador=qual_num,
                      dsc_qualificador=f"{dsc_prefixo} {qual_num}", ind_status='A',
                      cod_qualificador_pai=_pai.seq_qualificador if _pai else None)
    db.session.add(_q)
    db.session.commit()
    return _q


def _lancamento_kpi(tipo_desc, origem_desc, valor, qual_num, seq_conta):
    _tipo = TipoLancamento.query.filter_by(dsc_tipo_lancamento=tipo_desc).first()
    _origem = OrigemLancamento.query.filter_by(dsc_origem_lancamento=origem_desc).first()
    _qual = _qualificador_com_pais(qual_num, dsc_prefixo="Rubrica KPI")
    existe = Movimento.query.filter_by(
        dat_lancamento=date(2031, 7, 5), val_lancamento=Decimal(valor),
        cod_origem_lancamento=_origem.cod_origem_lancamento, ind_status='A',
    ).first()
    if existe is None:
        db.session.add(Movimento(
            dat_lancamento=date(2031, 7, 5), seq_qualificador=_qual.seq_qualificador,
            val_lancamento=Decimal(valor), cod_tipo_lancamento=_tipo.cod_tipo_lancamento,
            cod_origem_lancamento=_origem.cod_origem_lancamento,
            seq_conta=seq_conta, cod_pessoa_inclusao=1, ind_status='A',
        ))
        db.session.commit()

_lancamento_kpi("Entrada", "Manual", "2000.00", "1.8.1", _conta_kpi_1.seq_conta)
_lancamento_kpi("Saída", "Manual", "500.00", "2.8.1", _conta_kpi_1.seq_conta)
# Lançamento automático SEM conta: entra no total sem filtro, sai no recorte
_lancamento_kpi("Entrada", "Automático", "100.00", "1.8.2", None)

# Fonte ativa de SALDO_FUNDO com execução SUCESSO agora → semáforo OK
_sis_kpi = SistemaExterno.query.filter_by(txt_sigla="SIS_E2E_KPI").first()
if _sis_kpi is None:
    _sis_kpi = SistemaExterno(txt_sigla="SIS_E2E_KPI",
                             dsc_sistema_origem="Sistema E2E KPIs")
    db.session.add(_sis_kpi)
    db.session.commit()

_fonte_kpi = FonteExtracao.query.filter_by(nom_fonte="Fonte E2E KPIs").first()
if _fonte_kpi is None:
    _fonte_kpi = FonteExtracao(
        nom_fonte="Fonte E2E KPIs", cod_tipo_conector="DEMO_MANUAL",
        cod_destino="SALDO_FUNDO", seq_sistema_origem=_sis_kpi.seq_sistema_origem,
        json_config={}, ind_status='A',
    )
    db.session.add(_fonte_kpi)
    db.session.commit()

if not ExecucaoExtracao.query.filter_by(
        seq_fonte_extracao=_fonte_kpi.seq_fonte_extracao).first():
    db.session.add(ExecucaoExtracao(
        seq_fonte_extracao=_fonte_kpi.seq_fonte_extracao,
        dat_inicio_execucao=relogio.agora(), cod_disparo="MANUAL",
        cod_status="SUCESSO", dat_janela_inicio=relogio.hoje(),
        dat_janela_fim=relogio.hoje(),
    ))
    db.session.commit()

# relatorios R7 / extracao R38 (CH-43): o semáforo olha a DATA DO DADO — a
# fonte de KPIs ganha um saldo do dia esperado (dia útil anterior a hoje), numa
# conta própria com valor zero para não mexer nos números da ilha de 2031.
from fluxocaixa.models import PosicaoFundo as _SaldoKpi, CanalSaldo as _TipoKpi  # noqa: E402
from fluxocaixa.services.fundo_service import garantir_fundo_geral as _fundo_geral  # noqa: E402
from fluxocaixa.services.saude_cargas_service import data_esperada as _esperada  # noqa: E402

_conta_saude = DomicilioBancario.query.filter_by(cod_banco="756", num_conta="SAUDE-KPI").first()
if _conta_saude is None:
    _conta_saude = DomicilioBancario(cod_banco="756", num_agencia="0001", num_conta="SAUDE-KPI",
                                 dsc_conta="Conta E2E da saúde das cargas")
    db.session.add(_conta_saude)
    db.session.commit()
_dia_saude = _esperada(_fonte_kpi, relogio.hoje())
if not _SaldoKpi.query.filter_by(seq_conta=_conta_saude.seq_conta, dat_saldo=_dia_saude).first():
    db.session.add(_SaldoKpi(
        seq_conta=_conta_saude.seq_conta, seq_fundo=_fundo_geral().seq_fundo, dat_saldo=_dia_saude,
        val_saldo=0, val_aplicacoes=0, val_resgates=0,
        seq_tipo_origem=_TipoKpi.query.filter_by(txt_sigla="MANUAL").one().seq_tipo_origem_saldo,
        seq_sistema_origem=_sis_kpi.seq_sistema_origem, ind_status='A'))
    db.session.commit()

# ---------------------------------------------------------------------------
# Massa do DFC projetado (dfc_projetado.spec.ts): cenário com versão publicada
# projetando 200.00/mês para o qualificador 1.8.3 em 2034 (ano futuro — todas
# as colunas abertas). Lançamento em 2034 só para o ano entrar no dropdown.
# ---------------------------------------------------------------------------
from fluxocaixa.models import ProjecaoValor, ProjecaoVersao, SimuladorCenario  # noqa: E402

_lancamento_kpi_2034 = Movimento.query.filter(
    Movimento.dat_lancamento == date(2034, 1, 10)).first()
if _lancamento_kpi_2034 is None:
    _q_dfc = _qualificador_com_pais('1.8.3', dsc_prefixo="Rubrica DFC")
    _tipo_e = TipoLancamento.query.filter_by(dsc_tipo_lancamento='Entrada').first()
    _origem_m = OrigemLancamento.query.filter_by(dsc_origem_lancamento='Manual').first()
    db.session.add(Movimento(
        dat_lancamento=date(2034, 1, 10), seq_qualificador=_q_dfc.seq_qualificador,
        val_lancamento=Decimal("50.00"), cod_tipo_lancamento=_tipo_e.cod_tipo_lancamento,
        cod_origem_lancamento=_origem_m.cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A',
    ))
    db.session.commit()

_cen_dfc = SimuladorCenario.query.filter_by(nom_cenario='Cenário E2E DFC').first()
if _cen_dfc is not None and _cen_dfc.ano_base != 2034:
    # ano_base = primeiro ano projetado (o cenário projeta 2034); banco E2E antigo
    _cen_dfc.ano_base = 2034
    db.session.commit()
if _cen_dfc is not None:
    # previsao R37: banco E2E antigo — a versão do seed não tinha metadados
    for _v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=_cen_dfc.seq_simulador_cenario,
                                             ind_publicado='S', num_ano_base=None).all():
        _v.num_ano_base, _v.cod_periodicidade = 2034, 'MENSAL'
        _v.dat_publicacao = _v.dat_publicacao or relogio.agora()
    db.session.commit()
if _cen_dfc is None:
    _cen_dfc = SimuladorCenario(
        nom_cenario='Cenário E2E DFC', dsc_cenario='Cenário do E2E do DFC projetado',
        ano_base=2034, num_periodos=12, cod_periodicidade='MENSAL', ind_status='A',
    )
    db.session.add(_cen_dfc)
    db.session.commit()

    _q_dfc = Qualificador.query.filter_by(num_qualificador='1.8.3').first()
    _versao_dfc = ProjecaoVersao(
        seq_simulador_cenario=_cen_dfc.seq_simulador_cenario,
        nom_versao='v1 E2E DFC', ind_publicado='S',
        # previsao R37: metadados do cálculo e a publicação
        num_ano_base=2034, cod_periodicidade='MENSAL', dat_publicacao=relogio.agora(),
    )
    db.session.add(_versao_dfc)
    db.session.flush()
    # Cenário MENSAL: o período é o próprio mês (F6.3).
    for _periodo in range(1, 13):
        db.session.add(ProjecaoValor(
            seq_projecao_versao=_versao_dfc.seq_projecao_versao,
            seq_qualificador=_q_dfc.seq_qualificador,
            cod_tipo='C', ano=2034, num_periodo=_periodo,
            val_projetado=Decimal("200.00"),
        ))
    db.session.commit()

# ---------------------------------------------------------------------------
# Massa da publicação com ressalva (publicacao_ressalva.spec.ts, previsao R38):
# cenário com um RASCUNHO com 1 lacuna e 1 distribuição pendente. A cada
# subida o rascunho é refeito (o teste o publica).
# ---------------------------------------------------------------------------
import json as _json  # noqa: E402

_cen_ressalva = SimuladorCenario.query.filter_by(nom_cenario='Cenário E2E Ressalva').first()
if _cen_ressalva is None:
    _cen_ressalva = SimuladorCenario(
        nom_cenario='Cenário E2E Ressalva', dsc_cenario='Cenário do E2E da publicação com ressalva',
        ano_base=2035, num_periodos=12, cod_periodicidade='MENSAL', ind_status='A',
    )
    db.session.add(_cen_ressalva)
    db.session.commit()
_versoes_ressalva = [v.seq_projecao_versao for v in ProjecaoVersao.query.filter_by(
    seq_simulador_cenario=_cen_ressalva.seq_simulador_cenario)]
if _versoes_ressalva:
    ProjecaoValor.query.filter(ProjecaoValor.seq_projecao_versao.in_(_versoes_ressalva)).delete(
        synchronize_session=False)
    from fluxocaixa.models import ProjecaoSerie as _ProjecaoSerie  # noqa: E402

    _ProjecaoSerie.query.filter(_ProjecaoSerie.seq_projecao_versao.in_(_versoes_ressalva)).delete(
        synchronize_session=False)
    ProjecaoVersao.query.filter(ProjecaoVersao.seq_projecao_versao.in_(_versoes_ressalva)).delete(
        synchronize_session=False)
    db.session.commit()
db.session.add(ProjecaoVersao(
    seq_simulador_cenario=_cen_ressalva.seq_simulador_cenario, nom_versao='Rascunho E2E com lacuna',
    ind_publicado='N', num_ano_base=2035, cod_periodicidade='MENSAL', dsc_motivo='Rascunho do E2E',
    json_resumo=_json.dumps({'lacunas': 1, 'rubricas_sem_projecao': ['1.8.3'],
                             'distribuicoes_pendentes': 1, 'rubricas_distribuicao_pendente': ['1.8.4']}),
))
db.session.commit()

# Série de entrada congelada (serie_congelada.spec.ts, previsao R39): rascunho
# sem lacuna com a série de 1.8.3 gravada (jan e mar de 2034; fev = zero).
from fluxocaixa.models import ProjecaoSerie  # noqa: E402

_q_serie = Qualificador.query.filter_by(num_qualificador='1.8.3').first()
_versao_serie = ProjecaoVersao(
    seq_simulador_cenario=_cen_ressalva.seq_simulador_cenario, nom_versao='Versão E2E com série',
    ind_publicado='N', num_ano_base=2035, cod_periodicidade='MENSAL',
    json_resumo=_json.dumps({'lacunas': 0, 'serie': {'pontos': 3, 'ano_inicial': 2031, 'ano_final': 2034,
                                                     'corte': '2034-03'}}),
)
db.session.add(_versao_serie)
db.session.flush()
for _mes, _valor, _estimado in ((1, '150.00', 'N'), (2, '0.00', 'N'), (3, '75.50', 'S')):
    db.session.add(ProjecaoSerie(
        seq_projecao_versao=_versao_serie.seq_projecao_versao, cod_tipo='C',
        cod_rubrica_raiz=_q_serie.cod_rubrica_raiz or _q_serie.seq_qualificador,
        seq_qualificador=_q_serie.seq_qualificador, ano=2034, mes=_mes,
        val_serie=Decimal(_valor), ind_estimado=_estimado))
db.session.commit()

# ---------------------------------------------------------------------------
# Massa do Previsão × Realizado (previsao_realizado.spec.ts, relatorios R32):
# ano de referência = ano ANTERIOR ao corrente (todos os meses encerrados).
# Rubrica 1.8.7 com realizado de 80,00 em janeiro; cenário com versão
# publicada COM RESSALVA prevendo 100,00 em janeiro → desvio +25,0%
# desfavorável. Refeito a cada subida.
# ---------------------------------------------------------------------------
_ano_pxr = relogio.hoje().year - 1
_q_pxr = _qualificador_com_pais('1.8.7', dsc_prefixo='Rubrica E2E PxR')
Movimento.query.filter_by(seq_qualificador=_q_pxr.seq_qualificador).delete(synchronize_session=False)
db.session.add(Movimento(
    dat_lancamento=date(_ano_pxr, 1, 10), seq_qualificador=_q_pxr.seq_qualificador,
    val_lancamento=Decimal("80.00"),
    cod_tipo_lancamento=TipoLancamento.query.filter_by(dsc_tipo_lancamento='Entrada').first().cod_tipo_lancamento,
    cod_origem_lancamento=OrigemLancamento.query.filter_by(dsc_origem_lancamento='Manual').first().cod_origem_lancamento,
    cod_pessoa_inclusao=1, ind_status='A'))
_cen_pxr = SimuladorCenario.query.filter_by(nom_cenario='Cenário E2E PxR').first()
if _cen_pxr is None:
    _cen_pxr = SimuladorCenario(nom_cenario='Cenário E2E PxR', dsc_cenario='Cenário do E2E do Previsão × Realizado',
                                ano_base=_ano_pxr, num_periodos=12, cod_periodicidade='MENSAL', ind_status='A')
    db.session.add(_cen_pxr)
    db.session.commit()
elif _cen_pxr.ano_base != _ano_pxr:  # banco E2E que atravessou a virada do ano
    _cen_pxr.ano_base = _ano_pxr
    db.session.commit()
_versoes_pxr = [v.seq_projecao_versao for v in ProjecaoVersao.query.filter_by(
    seq_simulador_cenario=_cen_pxr.seq_simulador_cenario)]
if _versoes_pxr:
    ProjecaoValor.query.filter(ProjecaoValor.seq_projecao_versao.in_(_versoes_pxr)).delete(synchronize_session=False)
    ProjecaoVersao.query.filter(ProjecaoVersao.seq_projecao_versao.in_(_versoes_pxr)).delete(synchronize_session=False)
_versao_pxr = ProjecaoVersao(
    seq_simulador_cenario=_cen_pxr.seq_simulador_cenario, nom_versao='Versão E2E PxR', ind_publicado='S',
    num_ano_base=_ano_pxr, cod_periodicidade='MENSAL', dat_publicacao=datetime(_ano_pxr, 1, 5, 10, 0),
    json_resumo=_json.dumps({'publicacao': {'justificativa': 'Rubrica nova sem histórico no exercício.',
                                            'lacunas': 1, 'pendentes': 0, 'rubricas_aceitas': ['1.8.7']}}))
db.session.add(_versao_pxr)
db.session.flush()
db.session.add(ProjecaoValor(seq_projecao_versao=_versao_pxr.seq_projecao_versao,
                             seq_qualificador=_q_pxr.seq_qualificador, cod_tipo='C', ano=_ano_pxr,
                             num_periodo=1, val_projetado=Decimal('100.00')))
db.session.commit()

# ---------------------------------------------------------------------------
# Massa da série treinada (serie_treinada.spec.ts, F10.2): cenário SEM versão
# publicada com despesa MEDIA_HISTORICA sobre 2.8.1 (lançamento de 2031 acima)
# — abrir a página executa ao vivo e o bloco `info-serie-treinada` declara o
# treino (1 mês, ano 2031).
# ---------------------------------------------------------------------------
import json  # noqa: E402

from fluxocaixa.models.simulador_cenario import CenarioDefinicao  # noqa: E402

_cen_serie = SimuladorCenario.query.filter_by(
    nom_cenario='Cenário E2E Série').first()
if _cen_serie is None:
    _q_serie = Qualificador.query.filter_by(num_qualificador='2.8.1').first()
    _cen_serie = SimuladorCenario(
        nom_cenario='Cenário E2E Série',
        dsc_cenario='Cenário do E2E da série treinada (F10.2)',
        ano_base=2032, num_periodos=12, cod_periodicidade='MENSAL',
        ind_status='A',
    )
    db.session.add(_cen_serie)
    db.session.flush()
    db.session.add(CenarioDefinicao(
        seq_simulador_cenario=_cen_serie.seq_simulador_cenario,
        cod_tipo_lancamento='D', cod_tipo_modelo='MEDIA_HISTORICA',
        json_configuracao=json.dumps(
            {'seq_qualificador': _q_serie.seq_qualificador}),
    ))
    db.session.commit()

# ---------------------------------------------------------------------------
# Plano-ilha 2078 (telas_por_exercicio.spec.ts, F10.4): um segundo exercício
# com raiz e folha próprias — o combo da tela de qualificadores troca o plano
# exibido. Descrições distintivas para os asserts.
# ---------------------------------------------------------------------------
if not Qualificador.query.filter_by(num_ano_exercicio=2078).first():
    _raiz_2078 = Qualificador(
        num_qualificador='1', dsc_qualificador='Receita Ilha 2078',
        ind_status='A', num_ano_exercicio=2078,
    )
    db.session.add(_raiz_2078)
    db.session.commit()
    db.session.add(Qualificador(
        num_qualificador='1.1', dsc_qualificador='Rubrica Ilha 2078',
        ind_status='A', num_ano_exercicio=2078,
        cod_qualificador_pai=_raiz_2078.seq_qualificador,
    ))
    db.session.commit()

# Árvore PROFUNDA para a F6.4: 6 níveis sob 1.6, com um lançamento na folha
# "1.6.1.1.1.1.1" — é ela que prova, na tela, que folha em qualquer nível
# recebe lançamento e que transformá-la em pai pede confirmação.
_RAMO_PROFUNDO = '1.6'
if not Qualificador.query.filter_by(num_qualificador='1.6.1.1.1.1.1').first():
    _pai_prof = None
    _num_prof = _RAMO_PROFUNDO
    for _passo in range(6):
        _existente = Qualificador.query.filter_by(num_qualificador=_num_prof).first()
        if _existente is None:
            _existente = Qualificador(
                num_qualificador=_num_prof,
                dsc_qualificador=f"Rubrica Profunda N{_passo + 1}",
                cod_qualificador_pai=_pai_prof.seq_qualificador if _pai_prof else None,
                ind_status='A',
            )
            db.session.add(_existente)
            db.session.commit()
        _pai_prof = _existente
        _num_prof = f"{_num_prof}.1"

    _tipo_prof = TipoLancamento.query.filter_by(dsc_tipo_lancamento='Entrada').first()
    _origem_prof = OrigemLancamento.query.filter_by(dsc_origem_lancamento='Manual').first()
    db.session.add(Movimento(
        dat_lancamento=date(2016, 5, 12),
        seq_qualificador=_pai_prof.seq_qualificador,
        val_lancamento=Decimal("1234.56"),
        cod_tipo_lancamento=_tipo_prof.cod_tipo_lancamento,
        cod_origem_lancamento=_origem_prof.cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A',
    ))
    db.session.commit()

# F6.5: bloco de despesa MARCADO como EDUCACAO, com folhas herdando. As folhas
# não têm "educação" na descrição de propósito — é o caso que a heurística
# antiga zerava (bloco casaria a palavra mas não é folha; folhas são folhas mas
# não casam a palavra).
from fluxocaixa.models import CategoriaFiscal  # noqa: E402

_cat_edu = CategoriaFiscal.query.filter_by(txt_sigla='EDUCACAO').first()
if _cat_edu is not None and not Qualificador.query.filter_by(
        num_qualificador='2.9').first():
    _bloco = Qualificador(
        num_qualificador='2.9', dsc_qualificador='Bloco E2E Categoria',
        ind_status='A', cod_categoria_fiscal=_cat_edu.seq_categoria_fiscal)
    db.session.add(_bloco)
    db.session.commit()

    _tipo_s = TipoLancamento.query.filter_by(dsc_tipo_lancamento='Saída').first()
    _origem_c = OrigemLancamento.query.filter_by(dsc_origem_lancamento='Manual').first()
    for _sufixo, _nome, _valor in (('1', 'Ensino Fundamental E2E', '3000.00'),
                                   ('2', 'Merenda Escolar E2E', '2000.00')):
        _folha = Qualificador(
            num_qualificador=f'2.9.{_sufixo}', dsc_qualificador=_nome,
            ind_status='A', cod_qualificador_pai=_bloco.seq_qualificador)
        db.session.add(_folha)
        db.session.commit()
        db.session.add(Movimento(
            dat_lancamento=date(2018, 6, 15),
            seq_qualificador=_folha.seq_qualificador,
            val_lancamento=Decimal(_valor),
            cod_tipo_lancamento=_tipo_s.cod_tipo_lancamento,
            cod_origem_lancamento=_origem_c.cod_origem_lancamento,
            cod_pessoa_inclusao=1, ind_status='A',
        ))
    db.session.commit()

# ---------------------------------------------------------------------------
# F9.1 (fontes_recurso.spec.ts): fundo SEM fonte para o teste de classificação.
# As fontes vêm do seed_dominio (1.500 livre etc.). Dados fictícios.
# ---------------------------------------------------------------------------
if not FundoInvestimento.query.filter_by(cod_fundo='9931').first():
    criar_fundo('9931', 'Fundo Sem Fonte E2E')

# ---------------------------------------------------------------------------
# F7.1a (liberacoes.spec.ts): órgão ativo para o modal de liberação e um
# qualificador folha de DESPESA (raiz '2'). Dados fictícios.
# ---------------------------------------------------------------------------
from fluxocaixa.models import Orgao  # noqa: E402

if Orgao.query.get(70001) is None:
    db.session.add(Orgao(cod_orgao=70001, nom_orgao='Secretaria E2E Educação',
                         ind_status='A'))
    db.session.commit()

if not Qualificador.query.filter_by(num_qualificador='2.8.9').first():
    _raiz_desp = Qualificador.query.filter_by(num_qualificador='2').first()
    if _raiz_desp is None:
        _raiz_desp = Qualificador(num_qualificador='2', dsc_qualificador='Despesas E2E',
                                  ind_status='A')
        db.session.add(_raiz_desp)
        db.session.commit()
    db.session.add(Qualificador(num_qualificador='2.8.9',
                                dsc_qualificador='Custeio E2E Liberável',
                                cod_qualificador_pai=_raiz_desp.seq_qualificador,
                                ind_status='A'))
    db.session.commit()

# ---------------------------------------------------------------------------
# Previsão por qualificador (metodos-qualificador.spec.ts): bloco de receita
# com duas folhas no plano corrente e um cenário SEM padrão nas pernas.
# Dados fictícios.
# ---------------------------------------------------------------------------
if not Qualificador.query.filter_by(num_qualificador='1.986.60').first():
    _raiz_rec = Qualificador.query.filter_by(num_qualificador='1').first()
    _bloco_mq = Qualificador(num_qualificador='1.986.60',
                             dsc_qualificador='Bloco métodos E2E',
                             cod_qualificador_pai=_raiz_rec.seq_qualificador if _raiz_rec else None,
                             ind_status='A')
    db.session.add(_bloco_mq)
    db.session.commit()
    for _n in (1, 2):
        db.session.add(Qualificador(num_qualificador=f'1.986.60.{_n}',
                                    dsc_qualificador=f'Folha métodos E2E {_n}',
                                    cod_qualificador_pai=_bloco_mq.seq_qualificador,
                                    ind_status='A'))
    db.session.commit()

if not SimuladorCenario.query.filter_by(nom_cenario='Cenário métodos E2E').first():

    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    criar_simulador_cenario(
        nom_cenario='Cenário métodos E2E', dsc_cenario='E2E', ano_base=relogio.hoje().year,
        num_periodos=12, tipo_cenario_receita='', config_receita={},
        tipo_cenario_despesa='', config_despesa={}, user_id=1)

# ---------------------------------------------------------------------------
# Backtest com reprojeção intra-ano (backtest_intra_ano.spec.ts, change
# corrigir-motores-de-previsao): folha de receita sob o bloco 1.989 com
# 100.00/mês em 2082 e 150.00/mês em 2083 (ilha própria). Dados fictícios.
# ---------------------------------------------------------------------------
if not Qualificador.query.filter_by(num_qualificador='1.989.1').first():
    from datetime import date as _date_bt

    _raiz_bt = Qualificador.query.filter_by(num_qualificador='1').first()
    _bloco_bt = Qualificador(num_qualificador='1.989', dsc_qualificador='Bloco backtest E2E',
                             cod_qualificador_pai=_raiz_bt.seq_qualificador if _raiz_bt else None,
                             ind_status='A')
    db.session.add(_bloco_bt)
    db.session.commit()
    _folha_bt = Qualificador(num_qualificador='1.989.1', dsc_qualificador='Folha backtest E2E',
                             cod_qualificador_pai=_bloco_bt.seq_qualificador, ind_status='A')
    db.session.add(_folha_bt)
    db.session.commit()
    _tipo_bt = TipoLancamento.query.filter_by(dsc_tipo_lancamento='Entrada').first()
    _origem_bt = OrigemLancamento.query.filter_by(dsc_origem_lancamento='Manual').first()
    # 2024/2025: anos ENCERRADOS — o pedido de backtest recusa ano de teste
    # sem mês encerrado (previsao R44)
    for _ano_bt, _valor_bt in ((2024, '100.00'), (2025, '150.00'),
                               (2082, '100.00'), (2083, '150.00')):
        for _mes_bt in range(1, 13):
            db.session.add(Movimento(
                dat_lancamento=_date_bt(_ano_bt, _mes_bt, 15),
                seq_qualificador=_folha_bt.seq_qualificador,
                val_lancamento=Decimal(_valor_bt),
                cod_tipo_lancamento=_tipo_bt.cod_tipo_lancamento,
                cod_origem_lancamento=_origem_bt.cod_origem_lancamento,
                cod_pessoa_inclusao=1, ind_status='A'))
    db.session.commit()

# ---------------------------------------------------------------------------
# De/Para de rubricas (correspondencia_rubricas.spec.ts, change
# correspondencia-rubricas-entre-exercicios): origem "1.988.1" no plano-ilha
# 2095 e destinos "1.988.2"/"1.988.3" no plano-ilha 2096, com realizado em
# 2096 de 300,00 e 700,00 (a sugestão de rateio sai 30/70). Dados fictícios.
# ---------------------------------------------------------------------------
if not Qualificador.query.filter_by(num_qualificador='1.988.1', num_ano_exercicio=2095).first():
    from datetime import date as _date_dp

    _tipo_dp = TipoLancamento.query.filter_by(dsc_tipo_lancamento='Entrada').first()
    _origem_dp = OrigemLancamento.query.filter_by(dsc_origem_lancamento='Manual').first()

    def _rubrica_dp(codigo, dsc, ano, pai=None):
        _q = Qualificador(num_qualificador=codigo, dsc_qualificador=dsc, ind_status='A',
                          num_ano_exercicio=ano,
                          cod_qualificador_pai=pai.seq_qualificador if pai else None)
        db.session.add(_q)
        db.session.commit()
        return _q

    _bloco_95 = _rubrica_dp('1.988', 'Bloco De/Para E2E', 2095)
    _origem_95 = _rubrica_dp('1.988.1', 'Origem De/Para E2E', 2095, _bloco_95)
    _bloco_96 = _rubrica_dp('1.988', 'Bloco De/Para E2E', 2096)
    _destinos_96 = [_rubrica_dp('1.988.2', 'Destino A De/Para E2E', 2096, _bloco_96),
                    _rubrica_dp('1.988.3', 'Destino B De/Para E2E', 2096, _bloco_96)]
    for _q_dp, _valor_dp, _ano_dp in ((_origem_95, '1000.00', 2095),
                                      (_destinos_96[0], '300.00', 2096),
                                      (_destinos_96[1], '700.00', 2096)):
        db.session.add(Movimento(
            dat_lancamento=_date_dp(_ano_dp, 3, 15), seq_qualificador=_q_dp.seq_qualificador,
            val_lancamento=Decimal(_valor_dp), cod_tipo_lancamento=_tipo_dp.cod_tipo_lancamento,
            cod_origem_lancamento=_origem_dp.cod_origem_lancamento,
            cod_pessoa_inclusao=1, ind_status='A'))
    db.session.commit()

# ---------------------------------------------------------------------------
# Exercícios (exercicios.spec.ts, change exercicio-aberto-fechado): plano-ilha
# 2131 com uma rubrica — o exercício aparece aberto na tela /exercicios.
# ---------------------------------------------------------------------------
if not Qualificador.query.filter_by(num_qualificador='1.991', num_ano_exercicio=2131).first():
    _bloco_ex = Qualificador(num_qualificador='1.991', dsc_qualificador='Bloco Exercício E2E',
                             ind_status='A', num_ano_exercicio=2131)
    db.session.add(_bloco_ex)
    db.session.commit()
    db.session.add(Qualificador(num_qualificador='1.991.1', dsc_qualificador='Rubrica Exercício E2E',
                                ind_status='A', num_ano_exercicio=2131,
                                cod_qualificador_pai=_bloco_ex.seq_qualificador))
    db.session.commit()

print("usuarios e2e prontos")

# ---------------------------------------------------------------------------
# Saldo AUTOMATIZADO para a edição pela tela (change
# preservar-origem-na-edicao-de-saldo, saldo-por-fundo R23): editar o valor
# não pode transformar a origem em manual. Conta e fundo próprios
# (995/0001/F02-E2E, fundo 9903) para não disputar linhas com outros specs.
# Valores fictícios.
# ---------------------------------------------------------------------------
from fluxocaixa.services.fundo_service import criar_fundo as _criar_fundo_f02  # noqa: E402
from fluxocaixa.services.saldo_fundo_service import gravar_saldo as _gravar_f02  # noqa: E402

_conta_f02 = DomicilioBancario.query.filter_by(cod_banco="995", num_agencia="0001",
                                           num_conta="F02-E2E").first()
if _conta_f02 is None:
    _conta_f02 = DomicilioBancario(cod_banco="995", num_agencia="0001", num_conta="F02-E2E",
                               dsc_conta="Conta F02 E2E", ind_status="A")
    db.session.add(_conta_f02)
    db.session.commit()
_fundo_f02 = FundoInvestimento.query.filter_by(cod_fundo="9903").first() or _criar_fundo_f02(
    "9903", "Fundo F02 E2E")
if PosicaoFundo.query.filter_by(seq_conta=_conta_f02.seq_conta, seq_fundo=_fundo_f02.seq_fundo,
                                   dat_saldo=date(2025, 6, 20), ind_status="A").first() is None:
    _gravar_f02(_conta_f02.seq_conta, _fundo_f02.seq_fundo, date(2025, 6, 20), Decimal("777.77"),
                sigla_tipo_origem="AUTOMATIZADO", sigla_sistema_origem="SIS_E2E")

# ---------------------------------------------------------------------------
# Conta para a inativação com data (change
# inativar-conta-com-data-preservando-historico, cadastros-nucleo R22): saldo
# no DIA CORRENTE, para a inativação de hoje pedir confirmação. Fictícia.
# ---------------------------------------------------------------------------
_conta_inat = DomicilioBancario.query.filter_by(cod_banco="992", num_agencia="0001",
                                            num_conta="INAT-E2E").first()
if _conta_inat is None:
    _conta_inat = DomicilioBancario(cod_banco="992", num_agencia="0001", num_conta="INAT-E2E",
                                dsc_conta="Conta inativação E2E", ind_status="A")
    db.session.add(_conta_inat)
    db.session.commit()
    _gravar_f02(_conta_inat.seq_conta, _fundo_f02.seq_fundo, relogio.hoje(), Decimal("10.00"))

# Conta com número HOSTIL para o teste de edição (achado da revisão da change
# inativar-conta-com-data-preservando-historico): o número da conta aceita
# texto livre e já foi parar dentro de JS inline na listagem.
_HOSTIL = "x onfocus=alert(7) autofocus"
if DomicilioBancario.query.filter_by(cod_banco="991", num_agencia="0001",
                                 num_conta=_HOSTIL).first() is None:
    db.session.add(DomicilioBancario(cod_banco="991", num_agencia="0001", num_conta=_HOSTIL,
                                 dsc_conta='Conta "hostil" E2E', ind_status="A"))
    db.session.commit()

# Conta para a tela de tipos e grupos (change classificar-contas-por-tipo-e-grupo)
if DomicilioBancario.query.filter_by(cod_banco="988", num_agencia="0001",
                                 num_conta="12345-6").first() is None:
    db.session.add(DomicilioBancario(cod_banco="988", num_agencia="0001", num_conta="12345-6",
                                 dsc_conta="Conta classificação E2E", ind_status="A"))
    db.session.commit()

# Transferência de vínculos (change transferir-vinculos-de-qualificador): a
# origem 9.9.7 tem um lançamento no exercício; o destino 9.9.6 é folha da
# mesma natureza, sem item de mapeamento.
if not Qualificador.query.filter_by(num_qualificador='9.9.7').first():
    _origem = Qualificador(num_qualificador='9.9.7', dsc_qualificador='Rubrica E2E Transferir',
                           ind_status='A')
    _destino = Qualificador(num_qualificador='9.9.6', dsc_qualificador='Rubrica E2E Destino',
                            ind_status='A')
    db.session.add_all([_origem, _destino])
    db.session.commit()
    db.session.add(Movimento(
        dat_lancamento=relogio.hoje(), seq_qualificador=_origem.seq_qualificador,
        val_lancamento=Decimal("45.00"),
        cod_tipo_lancamento=TipoLancamento.query.filter_by(
            dsc_tipo_lancamento='Entrada').first().cod_tipo_lancamento,
        cod_origem_lancamento=OrigemLancamento.query.filter_by(
            dsc_origem_lancamento='Manual').first().cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    db.session.commit()

# Reativação (change reativar-qualificador): 9.9.5 sem vínculos — o spec a
# inativa e reativa pela tela.
if not Qualificador.query.filter_by(num_qualificador='9.9.5').first():
    db.session.add(Qualificador(num_qualificador='9.9.5', dsc_qualificador='Rubrica E2E Reativar',
                                ind_status='A'))
    db.session.commit()

# Ordem numérica e busca (change ajustar-cadastro-e-listagem-de-qualificador)
if not Qualificador.query.filter_by(num_qualificador='9.8').first():
    _pai98 = Qualificador(num_qualificador='9.8', dsc_qualificador='Ordem E2E raiz', ind_status='A')
    db.session.add(_pai98)
    db.session.commit()
    for _cod in ('9.8.10', '9.8.2'):
        db.session.add(Qualificador(num_qualificador=_cod, dsc_qualificador=f'Ordem E2E {_cod}',
                                    ind_status='A', cod_qualificador_pai=_pai98.seq_qualificador))
    db.session.commit()

# Lançamento IMPORTADO para a visualização em modo leitura (change
# endurecer-lancamento-manual-e-consulta)
if not Qualificador.query.filter_by(num_qualificador='9.9.4').first():
    _q994 = Qualificador(num_qualificador='9.9.4', dsc_qualificador='Rubrica E2E Importada',
                         ind_status='A')
    db.session.add(_q994)
    db.session.commit()
    db.session.add(Movimento(
        dat_lancamento=relogio.hoje(), seq_qualificador=_q994.seq_qualificador,
        val_lancamento=Decimal("2345.67"),
        cod_tipo_lancamento=TipoLancamento.query.filter_by(
            dsc_tipo_lancamento='Entrada').first().cod_tipo_lancamento,
        cod_origem_lancamento=OrigemLancamento.query.filter_by(
            dsc_origem_lancamento='Importado').first().cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    db.session.commit()

# ---------------------------------------------------------------------------
# Base × projetado (base_projetado.spec.ts, change
# grafico-base-projetado-e-cor-da-grade, previsao R49): cenário com base de
# valor fixo (1.200/ano = 100/mês) e as folhas 1.989.1 (receita) e 2.8.9
# (despesa) marcadas com "sem projeção" — projetado zero, sem depender de
# realizado. Dados fictícios.
# ---------------------------------------------------------------------------
if not SimuladorCenario.query.filter_by(nom_cenario='Cenário base E2E').first():
    import json as _json_bp

    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao as _marcar_bp
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario as _criar_bp

    _cen_bp = _criar_bp(
        nom_cenario='Cenário base E2E', dsc_cenario='E2E', ano_base=relogio.hoje().year,
        num_periodos=12, tipo_cenario_receita='', config_receita={},
        tipo_cenario_despesa='', config_despesa={}, user_id=1,
        cod_metodo_base='VALOR_FIXO', json_config_base=_json_bp.dumps({'valor': 1200}))
    for _num_bp in ('1.989.1', '2.8.9'):
        _q_bp = Qualificador.query.filter_by(num_qualificador=_num_bp).first()
        if _q_bp is not None:
            _marcar_bp(_cen_bp.seq_simulador_cenario, _q_bp.seq_qualificador, 'SEM_PROJECAO',
                       {'motivo': 'E2E'}, user_id=1)

# ---------------------------------------------------------------------------
# Lista de cenários com situação e reativar (lista-cenarios.spec.ts, change
# faixa-da-versao-lida-e-lista-de-cenarios, previsao R51): cenário próprio,
# que o spec inativa e reativa (o estado final volta a ativo). Dados fictícios.
# ---------------------------------------------------------------------------
_cen_lista = SimuladorCenario.query.filter_by(nom_cenario='Cenário lista E2E').first()
if _cen_lista is None:
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario as _criar_lista

    _criar_lista(
        nom_cenario='Cenário lista E2E', dsc_cenario='E2E', ano_base=relogio.hoje().year,
        num_periodos=12, tipo_cenario_receita='', config_receita={},
        tipo_cenario_despesa='', config_despesa={}, user_id=1)
elif _cen_lista.ind_status != 'A':   # rodada anterior interrompida no meio
    _cen_lista.ind_status = 'A'
    db.session.commit()

# ---------------------------------------------------------------------------
# Fila de documentos a pagar (fila-documentos.spec.ts, change
# consultar-fila-de-documentos-a-pagar): posição de HOJE (fuso da aplicação)
# com dois documentos na Conta Única e um de outra conta. Órgão 974461 e
# documentos fictícios.
# ---------------------------------------------------------------------------
from fluxocaixa.auth.contexto import definir_usuario_corrente as _definir_usuario_fila  # noqa: E402
from fluxocaixa.models import DocumentoPagar as _DocFila  # noqa: E402
from fluxocaixa.models import Orgao as _OrgaoFila  # noqa: E402
from fluxocaixa.services.documento_pagar_service import LinhaDocumento as _LinhaFila  # noqa: E402
from fluxocaixa.services.documento_pagar_service import importar_posicao as _importar_fila  # noqa: E402

_hoje_fila = relogio.hoje()
if db.session.get(_OrgaoFila, 974461) is None:
    db.session.add(_OrgaoFila(cod_orgao=974461, nom_orgao="Órgão Fila E2E", ind_status='A'))
    db.session.commit()
# lote-documentos.spec.ts (change registrar-e-editar-lote-de-documentos): órgão
# próprio, para o "Lote N" dos lotes registrados não mexer na fila-documentos.spec
if db.session.get(_OrgaoFila, 974462) is None:
    db.session.add(_OrgaoFila(cod_orgao=974462, nom_orgao="Órgão Lote E2E", ind_status='A'))
    db.session.commit()
if not _DocFila.query.filter_by(dat_posicao=_hoje_fila, cod_orgao=974461).first():
    _definir_usuario_fila(1)

    def _item_fila(documento, fonte, natureza, valor, conta="999001", agencia="0999", orgao="974461"):
        return _LinhaFila(cod_orgao=orgao, cod_documento=documento, cod_fonte=fonte, cod_natureza=natureza,
                          cod_credor="12345678000199", nom_credor="Credor Fila E2E", dat_emissao=_hoje_fila,
                          dat_programacao=_hoje_fila, val_documento=valor, cod_situacao="D",
                          num_agencia=agencia, num_conta=conta)

    _importar_fila(_hoje_fila, [
        _item_fila("E2EFILA01", "500", "339039", "100.00"),
        _item_fila("E2EFILA01", "501", "319011", "50.25"),
        _item_fila("E2EFILA02", "501", "339030", "30.00"),
        _item_fila("E2EFILA03", "500", "339039", "12.00", conta="777001", agencia="0777"),
        _item_fila("E2ELOTE01", "500", "339039", "40.00", orgao="974462"),
        _item_fila("E2ELOTE02", "501", "339030", "25.50", orgao="974462"),
        _item_fila("E2ELOTE03", "500", "339039", "10.00", orgao="974462"),
        _item_fila("E2ELOTE04", "500", "339039", "5.00", orgao="974462"),
        _item_fila("E2ELOTE05", "500", "339039", "21.00", orgao="974462"),
        _item_fila("E2ELOTE06", "500", "339039", "40.00", orgao="974462"),   # apropriacao-documento.spec.ts
        _item_fila("E2ELOTE07", "500", "339039", "33.00", orgao="974462"),   # resumo-liberacoes.spec.ts
        _item_fila("E2ELOTE08", "500", "339039", "44.00", orgao="974462"),   # remessa-lote.spec.ts
    ])

# Natureza → rubrica (aprovacao-lote.spec.ts, change aprovar-e-anular-lote-de-documentos):
# 3390 → 2.8.9 (folha de despesa do seed), para o lote E2E poder ser aprovado.
from fluxocaixa.models import NaturezaRubrica as _NatRub  # noqa: E402

if not _NatRub.query.filter_by(txt_mascara_natureza='3390', ind_status='A').first():
    from fluxocaixa.services.natureza_rubrica_service import criar as _criar_natrub

    _criar_natrub({'txt_mascara_natureza': '3390', 'num_rubrica': '2.8.9', 'num_ordem_avaliacao': '50'})

# Trava do lote pelo caixa (change travar-lote-pelo-caixa): o ambiente E2E não
# tem saldo bancário da véspera, e o caixa zero recusaria todo lote; a trava
# fica DESLIGADA (só calcula e mostra). A recusa é testada no pytest.
from fluxocaixa.services import trava_lote_service as _trava_e2e  # noqa: E402

if _trava_e2e.trava_ligada():
    _trava_e2e.definir_trava(False)

# Segregação entre registrar e aprovar o lote (change fortalecer-segregacao-do-lote):
# sem parâmetro gravado ela VALE; os specs aprovam com o admin que registrou, então
# a massa E2E grava DESLIGADA (o spec segregacao-lote.spec.ts liga e desliga).
from fluxocaixa.services import lote_documento_service as _lotes_e2e  # noqa: E402

if _lotes_e2e._parametro_segregacao() is None:
    _lotes_e2e.definir_segregacao(False)
