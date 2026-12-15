from fastapi.testclient import TestClient

from tests.apoio_conta import conta_de_teste as _conta_teste


def test_add_lancamento_flow(client: TestClient):
    from fluxocaixa.models import (
        Movimento,
        OrigemLancamento,
        Qualificador,
        TipoLancamento,
        db,
    )

    # initial count
    initial = db.session.query(Movimento).count()
    # Regra da F1.4: lançamento só em qualificador FOLHA ativa
    qual = next(q for q in Qualificador.query.filter_by(ind_status='A') if q.is_folha())
    tipo = TipoLancamento.query.first()
    origem = OrigemLancamento.query.first()
    resp = client.post(
        '/saldos/add',
        data={
            'dat_lancamento': '2025-01-01',
            'seq_qualificador': qual.seq_qualificador,
            'val_lancamento': '123.45',
            'cod_tipo_lancamento': tipo.cod_tipo_lancamento,
            'cod_origem_lancamento': origem.cod_origem_lancamento,
            'seq_conta': _conta_teste(),
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert db.session.query(Movimento).count() == initial + 1


def test_add_pagamento_flow(client: TestClient):
    from fluxocaixa.models import Orgao, Pagamento, Qualificador, db

    initial = db.session.query(Pagamento).count()
    orgao = Orgao.query.first()
    qualificador = Qualificador.query.first()
    resp = client.post(
        '/pagamentos/add',
        data={
            'dat_pagamento': '2025-02-01',
            'cod_orgao': orgao.cod_orgao,
            'seq_qualificador': qualificador.seq_qualificador,
            'val_pagamento': '200.00',
            'dsc_pagamento': 'Teste de pagamento',
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert db.session.query(Pagamento).count() == initial + 1
    
    # Verify the payment was created with qualifier
    last_payment = db.session.query(Pagamento).order_by(Pagamento.seq_pagamento.desc()).first()
    assert last_payment.seq_qualificador == qualificador.seq_qualificador


def test_relatorio_resumo_page(client: TestClient):
    resp = client.get('/relatorios/resumo')
    assert resp.status_code == 200
    assert 'Resumo do Fluxo de Caixa' in resp.text

def _indicador(codigo):
    from fluxocaixa.models import AlertaMetrica

    return AlertaMetrica.query.filter_by(cod_indicador=codigo).one().seq_indicador_alerta


def test_criar_alerta_flow(client: TestClient):
    from fluxocaixa.models import AlertaCriterio, db

    initial = db.session.query(AlertaCriterio).count()
    resp = client.post('/alertas/novo', data={
        'nom_regra': 'Fluxo teste fundos', 'seq_indicador_alerta': str(_indicador('FUNDO_PEND')),
        'cod_operador': 'MAIOR', 'cod_forma_comparacao': 'V', 'val_referencia': '3',
        'cod_periodicidade': 'D', 'num_severidade': '2'}, follow_redirects=False)
    assert resp.status_code == 303
    assert db.session.query(AlertaCriterio).count() == initial + 1


def test_editar_e_inativar_alerta_flow(client: TestClient):
    from fluxocaixa.models import AlertaCriterio, db

    client.post('/alertas/novo', data={
        'nom_regra': 'Fluxo editar', 'seq_indicador_alerta': str(_indicador('FUNDO_PEND')),
        'cod_operador': 'MAIOR', 'cod_forma_comparacao': 'V', 'val_referencia': '3',
        'cod_periodicidade': 'D', 'num_severidade': '2'}, follow_redirects=False)
    regra = AlertaCriterio.query.filter_by(nom_regra='Fluxo editar', ind_status='A').one()
    resp = client.post(f'/alertas/edit/{regra.seq_regra_alerta}', data={
        'nom_regra': 'Fluxo editado', 'seq_indicador_alerta': str(_indicador('FUNDO_PEND')),
        'cod_operador': 'MAIOR_IGUAL', 'cod_forma_comparacao': 'V', 'val_referencia': '5',
        'cod_periodicidade': 'M', 'num_dia_periodicidade': '5', 'num_severidade': '3'},
        follow_redirects=False)
    assert resp.status_code == 303
    db.session.refresh(regra)
    assert (regra.nom_regra, regra.cod_operador, regra.num_dia_periodicidade) == ('Fluxo editado', 'MAIOR_IGUAL', 5)

    resp = client.post(f'/alertas/{regra.seq_regra_alerta}/inativar', data={'justificativa': 'fim do teste'},
                       follow_redirects=False)
    assert resp.status_code == 303
    db.session.refresh(regra)
    assert regra.ind_status == 'I' and regra.dsc_justificativa_inativacao == 'fim do teste'
