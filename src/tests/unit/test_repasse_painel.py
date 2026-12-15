"""Unitários — repasses fora do pago e do previsto do painel (desembolso R102; CH-49e).

Ilha: ano 2109 (relógio em 20/03/2109; plano próprio por monkeypatch),
órgão 975651, rubricas "AL49F …" (2.940.x). Caixa da trava por monkeypatch.
Dados fictícios.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
ORGAO = 975651


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (BeneficiarioRepasse, DevolucaoPagamento, Orgao, Pagamento, ProgramacaoDesembolso,
                                   Qualificador)

    sessao = _db().session
    sessao.rollback()
    DevolucaoPagamento.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
    Pagamento.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
    ProgramacaoDesembolso.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
    BeneficiarioRepasse.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
    Orgao.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    for q in quals:
        q.cod_qualificador_pai = None
    sessao.flush()
    for q in quals:
        sessao.delete(q)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import BeneficiarioRepasse, Orgao, Qualificador
    from fluxocaixa.services import qualificador_service, trava_lote_service

    definir_usuario_corrente(1)
    _limpar()
    # beneficiários ativos de outra origem não podem interferir: inativados e devolvidos no fim
    outros = [b.seq_beneficiario_repasse for b in BeneficiarioRepasse.query.filter_by(ind_status='A')]
    BeneficiarioRepasse.query.filter(BeneficiarioRepasse.seq_beneficiario_repasse.in_(outros or [-1])).update(
        {'ind_status': 'I'})
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(trava_lote_service, '_caixa', lambda dia: (Decimal("1000.00"), "TESTE", []))
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.940", dsc_qualificador="AL49F despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    folhas = {}
    for n in (1, 2):
        q = Qualificador(num_qualificador=f"2.940.{n}", dsc_qualificador=f"AL49F {n}", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=desp.seq_qualificador)
        sessao.add(q)
        sessao.flush()
        folhas[n] = q.seq_qualificador
    # nó de OUTRO plano com a mesma raiz da rubrica de repasse
    outro = Qualificador(num_qualificador="2.940.1", dsc_qualificador="AL49F outro plano", num_ano_exercicio=ANO,
                         ind_status='I', cod_rubrica_raiz=folhas[1])
    sessao.add(outro)
    sessao.add(Orgao(cod_orgao=ORGAO, nom_orgao="Órgão do repasse", ind_status='A'))
    sessao.commit()
    yield {**folhas, 'outro': outro.seq_qualificador}
    _limpar()
    BeneficiarioRepasse.query.filter(BeneficiarioRepasse.seq_beneficiario_repasse.in_(outros or [-1])).update(
        {'ind_status': 'A'})
    _db().session.commit()


def _beneficiario():
    from fluxocaixa.services import beneficiario_repasse_service as bs

    return bs.criar({'nom_beneficiario': "Poder", 'cod_orgao': str(ORGAO), 'num_rubrica': "2.940.1",
                     'cod_grupo': "P", 'ind_referencia': "S"})


def _dados(ilha):
    from fluxocaixa.models import DevolucaoPagamento, Pagamento, ProgramacaoDesembolso

    def pag(numero, valor, qual):
        return Pagamento(dat_pagamento=date(2109, 3, 5), cod_orgao=ORGAO, val_pagamento=Decimal(valor),
                         cod_documento=numero, seq_qualificador=qual, cod_origem='M', ind_status='A')

    _db().session.add_all([
        pag("PR1", "100", ilha[1]), pag("PR2", "40", ilha['outro']), pag("PO1", "30", ilha[2]),
        pag("PS1", "5", None),
        DevolucaoPagamento(cod_orgao=ORGAO, cod_documento="DR1", cod_documento_pagamento="PR1",
                           dat_devolucao=date(2109, 3, 6), val_devolucao=Decimal("10"), ind_status='A',
                           dat_inclusao=date(2109, 3, 6)),
        ProgramacaoDesembolso(num_ano=ANO, num_mes=3, cod_orgao=ORGAO, seq_qualificador=ilha[1],
                              val_cota=Decimal("500"), dsc_referencia_ato="Ato", ind_status='A'),
        ProgramacaoDesembolso(num_ano=ANO, num_mes=3, cod_orgao=ORGAO, seq_qualificador=ilha[2],
                              val_cota=Decimal("200"), dsc_referencia_ato="Ato", ind_status='A'),
        ProgramacaoDesembolso(num_ano=ANO, num_mes=3, cod_orgao=ORGAO, val_cota=Decimal("7"),
                              dsc_referencia_ato="Ato", ind_status='A')])
    _db().session.commit()


def test_sem_beneficiario_nada_muda(ilha):
    """R102: sem raízes, nenhuma exclusão (nada de NOT IN vazio)."""
    from fluxocaixa.services.painel_programacao_service import (pago_no_mes, previsto_por_orgao_fonte,
                                                                sem_repasse)
    from fluxocaixa.models import Pagamento

    _dados(ilha)
    assert sem_repasse(Pagamento.seq_qualificador, set()) is None
    assert pago_no_mes(date(2109, 3, 1), date(2109, 3, 19), set()) == pago_no_mes(date(2109, 3, 1), date(2109, 3, 19))
    previsto = previsto_por_orgao_fonte(ANO, 3)
    assert sum(v for (o, _f), v in previsto.items() if o == ORGAO) == Decimal("707.00")


def test_repasse_sai_do_pago_e_do_previsto(ilha):
    """R102: pela raiz (inclusive nó de outro plano); devolução segue o pagamento;
    sem rubrica continua."""
    from fluxocaixa.services.beneficiario_repasse_service import raizes_de_repasse
    from fluxocaixa.services.painel_programacao_service import (pago_no_mes, pago_por_orgao_fonte, painel,
                                                                previsto_por_orgao_fonte)

    _dados(ilha)
    antes = pago_no_mes(date(2109, 3, 1), date(2109, 3, 19))
    _beneficiario()
    raizes = raizes_de_repasse()
    depois = pago_no_mes(date(2109, 3, 1), date(2109, 3, 19), raizes)
    assert antes - depois == Decimal("130.00")   # 100 + 40 − 10 de devolução
    assert sum(v for (o, _f), v in pago_por_orgao_fonte(date(2109, 3, 1), date(2109, 3, 19), raizes).items()
               if o == ORGAO) == Decimal("35.00")
    assert sum(v for (o, _f), v in previsto_por_orgao_fonte(ANO, 3, raizes).items() if o == ORGAO) == Decimal("207.00")
    p = painel("2109-03")
    assert p.aviso_repasses == "Pago e previsto não incluem os repasses a beneficiários cadastrados (R$ 130,00 pago no mês)."
    linha = next(l for l in p.detalhe if l.cod_orgao == ORGAO)
    assert (linha.pago, linha.previsto) == (Decimal("35.00"), Decimal("207.00"))


def test_aviso_na_tela(ilha, client):
    _dados(ilha)
    pagina = client.get('/programacao-financeira/analise', params={'mes': '2109-03'}).text
    assert 'data-testid="aviso-repasses"' not in pagina
    _beneficiario()
    pagina = client.get('/programacao-financeira/analise', params={'mes': '2109-03'}).text
    assert 'data-testid="aviso-repasses"' in pagina and 'href="/programacao-financeira/repasses"' in pagina


def _posicao():
    from fluxocaixa.services import classificacao_obrigacao_service
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    importar_posicao(date(2109, 3, 10), [LinhaDocumento(
        cod_orgao=str(ORGAO), cod_documento="NEP", cod_fonte="500", cod_natureza="33903900",
        dat_emissao="2109-03-01", dat_programacao="2109-03-25", val_documento="50")])
    _ = classificacao_obrigacao_service


def test_projecao_sem_os_repasses(ilha, monkeypatch):
    """Revisão 1 da 49e: a projeção (R82) usa previsto e pago sem os repasses."""
    from fluxocaixa.models import DocumentoPagar, PosicaoDocumento
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service
    from fluxocaixa.services.painel_programacao_service import painel

    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    _dados(ilha)
    _beneficiario()
    try:
        _posicao()
        p = painel("2109-03")
        assert (p.projecao.previsto, p.projecao.pago) == (Decimal("207.00"), Decimal("35.00"))
        assert p.projecao.restante == Decimal("172.00")
    finally:
        DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
        PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
        _db().session.commit()


def test_mes_so_com_cota_de_repasse_e_sem_programacao(ilha, monkeypatch):
    """Revisão 2 da 49e: sem cota fora dos repasses, a projeção não é calculada."""
    from fluxocaixa.models import DocumentoPagar, PosicaoDocumento, ProgramacaoDesembolso
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service
    from fluxocaixa.services.painel_programacao_service import painel

    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    _db().session.add(ProgramacaoDesembolso(num_ano=ANO, num_mes=3, cod_orgao=ORGAO, seq_qualificador=ilha[1],
                                            val_cota=Decimal("500"), dsc_referencia_ato="Ato", ind_status='A'))
    _db().session.commit()
    _beneficiario()
    try:
        _posicao()
        p = painel("2109-03")
        assert p.projecao is None and p.aviso_projecao.startswith("Sem programação de desembolso cadastrada")
        assert p.aviso_repasses == ("Pago e previsto não incluem os repasses a beneficiários cadastrados "
                                    "(R$ 0,00 pago no mês).")
    finally:
        DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
        PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
        _db().session.commit()


def test_sem_exclusao_sem_aviso(ilha):
    """Revisão 3 da 49e: beneficiário ativo sem pago nem cota de repasse — sem aviso."""
    from fluxocaixa.services.painel_programacao_service import painel

    _beneficiario()
    assert painel("2109-03").aviso_repasses is None
