"""Qualificador exibido no top-5 agrupado pela raiz (relatorios R6, CH-35a)."""
from types import SimpleNamespace

from fluxocaixa.services.relatorio import kpis_service


def _q(seq, raiz, ano, status='A'):
    return SimpleNamespace(seq_qualificador=seq, cod_rubrica_raiz=raiz,
                           num_ano_exercicio=ano, ind_status=status)


def _exibir(monkeypatch, linhas, plano, ano_fim=2030):
    pedidos = []
    monkeypatch.setattr(kpis_service.kpis_repository, 'qualificadores_da_raiz', lambda raizes: list(linhas))
    monkeypatch.setattr(kpis_service, 'resolver_exercicio_do_plano', lambda ano: pedidos.append(ano) or plano)
    escolhido = kpis_service._qualificador_de_exibicao([10], ano_fim)
    assert pedidos == [ano_fim]
    return escolhido


def test_duplicidade_no_plano_vale_o_menor_seq(monkeypatch):
    escolhido = _exibir(monkeypatch, [_q(30, 10, 2030), _q(20, 10, 2030), _q(10, 10, 2029)], 2030)
    assert escolhido[10].seq_qualificador == 20


def test_sem_ativo_no_plano_prefere_ativo_ao_exercicio_maior(monkeypatch):
    escolhido = _exibir(monkeypatch, [_q(10, 10, 2028), _q(11, 10, 2029, 'I')], 2030)
    assert escolhido[10].seq_qualificador == 10


def test_sem_ativo_no_plano_entre_ativos_vale_o_maior_exercicio(monkeypatch):
    escolhido = _exibir(monkeypatch, [_q(10, 10, 2027), _q(12, 10, 2029), _q(11, 10, 2028)], 2030)
    assert escolhido[10].seq_qualificador == 12


def test_legado_sem_raiz_vale_pela_propria_linha(monkeypatch):
    escolhido = _exibir(monkeypatch, [_q(10, None, 2030)], 2030)
    assert escolhido[10].seq_qualificador == 10


def test_usa_o_plano_resolvido_e_nao_o_ano_do_fim(monkeypatch):
    # fim em 2030 sem plano próprio: o resolvido é 2029, mesmo havendo linha em 2031
    escolhido = _exibir(monkeypatch, [_q(10, 10, 2029), _q(11, 10, 2031)], 2029)
    assert escolhido[10].seq_qualificador == 10


def test_fora_do_plano_empate_de_exercicio_vale_o_menor_seq(monkeypatch):
    escolhido = _exibir(monkeypatch, [_q(15, 10, 2028), _q(12, 10, 2028)], 2030)
    assert escolhido[10].seq_qualificador == 12
