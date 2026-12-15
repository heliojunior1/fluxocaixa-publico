"""Telas do motor de alertas (alertas R4–R9, CH-41a) — os testes do CRUD antigo
(`fluxo_alerta`) saíram com ele."""


def test_alertas_page(client):
    response = client.get('/alertas')
    assert response.status_code == 200
    assert 'Regras de alerta' in response.text
    assert 'data-testid="filtro-situacao-regras"' in response.text


def test_alertas_novo_oferece_os_indicadores(client):
    resp = client.get('/alertas/novo')
    assert resp.status_code == 200
    assert 'Saldo de conta' in resp.text and 'IPCA acumulado em 12 meses' in resp.text
    assert 'Testar antes de salvar' in resp.text
    # as métricas que só existiam na tela saíram
    assert 'Comparativo Realizado vs Projetado' not in resp.text
