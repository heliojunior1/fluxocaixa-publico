"""Catálogo de permissões <recurso>.<acao> e matriz default de perfis.

Modelo verbo+recurso (padrão corporativo de controle de acesso). O catálogo
cresce a cada feature que criar novos recursos (ex.: fundo.aprovar na
F2.2). A matriz é o DEFAULT de fábrica — customizações por instalação são
feitas via banco e preservadas pelo seed (ver seed_dominio).
"""

# (cod, descrição)
PERMISSOES = [
    # Dashboard
    ("dashboard.exibir", "Exibir o dashboard inicial"),
    # Lançamentos
    ("lancamento.visualizar", "Visualizar o detalhe de lançamento (modo leitura)"),
    ("lancamento.consultar", "Consultar lançamentos"),
    ("lancamento.incluir", "Incluir lançamento"),
    ("lancamento.alterar", "Alterar lançamento"),
    ("lancamento.excluir", "Excluir lançamento"),
    ("lancamento.importar", "Importar lançamentos (CSV/XLSX)"),
    # Saldos bancários
    ("saldo_bancario.consultar", "Consultar saldos bancários"),
    ("saldo_bancario.incluir", "Incluir saldo bancário"),
    ("saldo_bancario.alterar", "Alterar saldo bancário"),
    ("saldo_bancario.excluir", "Excluir saldo bancário"),
    ("saldo_bancario.importar", "Importar saldos bancários (CSV/XLSX)"),
    # Contas bancárias
    ("conta.consultar", "Consultar contas bancárias"),
    ("conta.incluir", "Incluir conta bancária"),
    ("conta.alterar", "Alterar conta bancária"),
    ("conta.excluir", "Inativar conta bancária"),
    ("conta.reativar", "Reativar conta bancária inativa"),
    # Qualificadores
    ("qualificador.consultar", "Consultar qualificadores"),
    ("qualificador.incluir", "Incluir qualificador"),
    ("qualificador.alterar", "Alterar qualificador"),
    ("qualificador.excluir", "Excluir qualificador"),
    ("qualificador.reativar", "Reativar qualificador inativo"),
    # F10.3 (R29): abrir exercício é ato distinto de manter qualificadores —
    # como confirmar liberação é distinto de mantê-la.
    ("exercicio.abrir", "Abrir exercício (copiar o plano de qualificadores)"),
    # Mapeamentos
    ("mapeamento.consultar", "Consultar mapeamentos"),
    ("mapeamento.incluir", "Incluir mapeamento"),
    ("mapeamento.alterar", "Alterar mapeamento"),
    ("mapeamento.excluir", "Excluir mapeamento"),
    ("mapeamento.reativar", "Reativar mapeamento"),
    # Dicionário de termos de regra (motor de classificação)
    ("termo_regra.consultar", "Consultar termos de regra"),
    ("termo_regra.manter", "Cadastrar/alterar/inativar termo de regra"),
    ("filtro.consultar", "Consultar filtros de regra"),
    ("filtro.incluir", "Cadastrar filtro de regra"),
    ("filtro.alterar", "Alterar filtro de regra"),
    ("filtro.excluir", "Inativar filtro de regra"),
    ("filtro.reativar", "Reativar filtro de regra"),
    # Processamento da automação de lançamentos
    ("execucao_mapeamento.consultar", "Consultar execuções de processamento de mapeamento"),
    ("mapeamento.executar", "Processar mapeamento (gerar lançamentos automáticos)"),
    ("reconstrucao_mapeamento.executar", "Reconstruir os lançamentos automáticos de um exercício"),
    # LOA
    ("loa.consultar", "Consultar LOA"),
    ("loa.incluir", "Incluir/atualizar LOA"),
    ("loa.excluir", "Excluir LOA"),
    ("loa.importar", "Importar LOA (CSV/XLSX)"),
    # Alertas
    ("alerta.consultar", "Consultar alertas"),
    ("alerta.incluir", "Incluir alerta"),
    ("alerta.alterar", "Alterar e inativar regra de alerta"),
    ("alerta.excluir", "Excluir alerta"),
    ("alerta.reativar", "Reativar regra de alerta inativa"),
    ("valor_indic.informar", "Informar valor e manter indicador de alerta do gestor"),
    ("alerta.executar", "Executar regra de alerta na hora e conferir as regras agora"),
    ("ocorr_alerta.reconhecer", "Reconhecer ocorrência de alerta com providência"),
    ("saude_carga.consultar", "Consultar a saúde das cargas (frescor pela data do dado)"),
    ("regra_obrigacao.consultar", "Consultar as regras de classificação dos documentos a pagar"),
    ("regra_obrigacao.manter", "Incluir, alterar e inativar regras de classificação dos documentos a pagar"),
    ("documento_pagar.consultar", "Consultar a fila de documentos a pagar"),
    ("lote_documento.consultar", "Consultar os lotes de documentos a pagar"),
    ("lote_documento.incluir", "Registrar lote de documentos a pagar"),
    ("lote_documento.alterar", "Incluir e retirar documentos do lote pendente"),
    ("lote_documento.aprovar", "Aprovar ou recusar lote de documentos a pagar"),
    ("segregacao_lote.manter", "Ligar ou desligar a segregação entre registrar e aprovar lote"),
    ("lote_documento.anular", "Anular lote de documentos liberado ou documento dele"),
    ("remessa_lote.exportar", "Exportar o arquivo de remessa do lote liberado"),
    ("layout_remessa.consultar", "Consultar o layout do arquivo de remessa"),
    ("layout_remessa.manter", "Incluir, alterar e inativar o layout do arquivo de remessa"),
    ("liberacao_origem.desconsiderar", "Desconsiderar registro de liberação da origem estornado"),
    ("repasse.consultar", "Consultar o painel de repasses e os beneficiários"),
    ("beneficiario_repasse.manter", "Incluir, alterar e inativar beneficiário de repasse"),
    ("repasse.importar", "Importar repasses por planilha CSV"),
    ("natureza_rubrica.consultar", "Consultar a correspondência natureza da despesa → rubrica"),
    ("natureza_rubrica.manter", "Incluir, alterar e inativar a correspondência natureza → rubrica"),
    # Fórmulas e parâmetros globais
    ("formula.consultar", "Consultar fórmulas e parâmetros globais"),
    ("formula.incluir", "Incluir fórmula ou parâmetro global"),
    ("formula.alterar", "Alterar fórmula ou parâmetro global"),
    ("formula.excluir", "Excluir fórmula ou parâmetro global"),
    # Previsão (simulador de cenários)
    ("previsao.consultar", "Consultar/executar cenários de previsão"),
    ("previsao.incluir", "Criar cenário / salvar versão de projeção"),
    ("previsao.alterar", "Alterar cenário de previsão"),
    ("previsao.excluir", "Excluir cenário ou versão"),
    ("previsao.publicar", "Publicar versão da previsão"),
    ("previsao.reativar", "Reativar cenário de previsão inativo"),
    # Previsão setorial (opcional): setores, recorte na árvore e avaliação das
    # propostas — avaliar é ato distinto de manter, como confirmar liberação.
    ("setor_previsao.manter", "Cadastrar setores da previsão e marcar o recorte de cada um"),
    ("proposta.avaliar", "Aceitar ou devolver proposta de previsão de setor"),
    # Correspondência de rubricas entre exercícios (De/Para): a ESTRUTURA é
    # mudança de classificação (exige ato); o RATEIO é estimativa para a
    # previsão — responsabilidades separadas.
    # Exercício aberto/fechado: fechar e reabrir são atos distintos de abrir
    ("exercicio.consultar", "Consultar exercícios (situação, pendências e histórico)"),
    ("exercicio.fechar", "Fechar exercício (trava plano, mapeamentos, lançamentos e automação do ano)"),
    ("exercicio.reabrir", "Reabrir exercício fechado"),
    ("correspondencia_rubrica.consultar", "Consultar correspondências de rubricas entre exercícios"),
    ("correspondencia_rubrica.manter", "Cadastrar e inativar fusão/desdobramento de rubricas"),
    ("rateio_correspondencia.definir", "Definir o rateio de desdobramento para a previsão"),
    # Repartição da projeção por fonte (percentuais-fallback)
    ("reparticao_fonte.consultar", "Consultar repartição de qualificadores por fonte"),
    ("reparticao_fonte.manter", "Definir repartição de qualificadores por fonte"),
    # Fontes de recurso (catálogo STN + classificação de fundos)
    ("fonte_recurso.consultar", "Consultar fontes de recurso e disponibilidade por grupo"),
    ("fonte_recurso.manter", "Cadastrar/alterar/inativar fonte de recurso e classificar fundos"),
    ("fonte_recurso.importar", "Importar tabela oficial de fontes (CSV/XLSX)"),
    # Fundos de investimento
    ("fundo.consultar", "Consultar fundos"),
    ("fundo.incluir", "Cadastrar fundo"),
    ("fundo.alterar", "Alterar descrição de fundo"),
    ("fundo.excluir", "Inativar fundo"),
    ("fundo.aprovar", "Aprovar fundo auto-cadastrado"),
    ("fundo.reativar", "Reativar fundo inativo"),
    ("saldo_fundo.importar", "Importar saldos por fundo em lote (API/extração)"),
    # Extração embutida
    ("fonte_extracao.consultar", "Consultar fontes de extração"),
    ("fonte_extracao.manter", "Cadastrar/alterar/inativar fonte de extração"),
    ("extracao.executar", "Executar fonte de extração manualmente"),
    ("execucao_extracao.consultar", "Consultar histórico de execuções de extração"),
    # Pagamentos e conferência
    ("pagamento.consultar", "Consultar pagamentos"),
    ("pagamento.incluir", "Incluir pagamento"),
    ("pagamento.alterar", "Alterar pagamento"),
    ("pagamento.excluir", "Excluir (inativar) pagamento"),
    ("pagamento.apropriar", "Apropriar/estornar pagamento em liberações"),
    ("conferencia.consultar", "Consultar conferência de caixa"),
    ("conferencia.manter", "Informar apurado externo da conferência"),
    # Simulação de disponibilidade do desembolso
    ("simulacao_desembolso.executar", "Executar a simulação de disponibilidade"),
    ("param_desembolso.manter", "Definir parâmetros do desembolso (colchão mínimo por grupo e colchão mínimo de liquidez)"),
    # Liberações do desembolso
    ("liberacao.consultar", "Consultar liberações do desembolso"),
    ("liberacao.manter", "Criar/cancelar liberação (rascunho)"),
    ("liberacao.confirmar", "Confirmar liberação (ato distinto de manter)"),
    # Transferências internas (registro de controle)
    ("transferencia.consultar", "Consultar transferências internas"),
    ("transferencia.manter", "Registrar/inativar transferência interna"),
    # Reservas financeiras e bloqueios judiciais
    ("reserva.consultar", "Consultar reservas financeiras e bloqueios"),
    ("reserva.manter", "Constituir/movimentar reserva financeira ou bloqueio"),
    # Programação de desembolso (cotas do decreto)
    ("programacao.consultar", "Consultar programação de desembolso"),
    ("programacao.manter", "Registrar cotas da programação de desembolso"),
    ("programacao.importar", "Importar programação de desembolso (CSV/XLSX)"),
    ("dotacao.consultar", "Consultar dotações e créditos adicionais"),
    ("dotacao.manter", "Manter dotações e registrar créditos adicionais"),
    ("dotacao.importar", "Importar dotação inicial (CSV/XLSX)"),
    ("execucao_orcamentaria.consultar", "Consultar execução orçamentária (E/L/P)"),
    ("execucao_orcamentaria.importar", "Importar execução orçamentária (CSV/XLSX)"),
    ("relatorio_funil.emitir", "Relatório do funil LOA→caixa e conciliação orçamento × financeiro"),
    ("relatorio_conciliacao_fonte.emitir", "Conciliação da disponibilidade operacional × contábil por fonte"),
    ("relatorio_analitico_desembolso.emitir", "Painel analítico do desembolso (liberado × pago × pendente)"),
    ("disponibilidade_contabil.importar", "Importar disponibilidade contábil por fonte (CSV/XLSX)"),
    # Posição contábil por conta (saldo-por-fundo R28)
    ("posicao_contabil.consultar", "Consultar a posição contábil por conta"),
    ("posicao_contabil.importar", "Importar a posição contábil por conta (CSV)"),
    ("relatorio_conciliacao_conta.emitir", "Conciliação contábil × bancária por conta"),
    # Calendário bancário (cadastros-nucleo R33)
    ("feriado.consultar", "Consultar feriados do calendário bancário"),
    ("feriado.manter", "Incluir/inativar/reativar feriado"),
    ("feriado.importar", "Importar feriados (CSV/XLSX)"),
    ("recuperacao_exercicio.executar", "Executar a recuperação de exercício reaberto (reextrai as fontes)"),
    # Tipo e grupo de conta bancária (cadastros-nucleo R35)
    ("classificacao_conta.consultar", "Consultar tipos e grupos de conta bancária"),
    ("classificacao_conta.manter", "Manter tipos e grupos de conta e associar contas"),
    # Órgãos (dimensão do desembolso)
    ("orgao.consultar", "Consultar órgãos"),
    ("orgao.manter", "Cadastrar/alterar/inativar órgão"),
    # Backtest
    ("relatorio_backtest.emitir", "Visualizar resultados de backtest"),
    ("backtest.incluir", "Executar backtest e salvar recomendações"),
    # Relatórios (um evento por relatório)
    ("relatorio_resumo.emitir", "Relatório resumo de fluxo de caixa"),
    ("relatorio_indicadores.emitir", "Relatório de indicadores"),
    ("relatorio_analise_comparativa.emitir", "Relatório de análise comparativa"),
    ("relatorio_saldos_diarios.emitir", "Relatório de saldos diários"),
    ("relatorio_dfc.emitir", "Demonstração do Fluxo de Caixa (DFC)"),
    ("relatorio_previsao_receita.emitir", "Relatório de previsão de receita"),
    ("relatorio_controle_despesa.emitir", "Relatório de controle de despesa"),
    ("relatorio_ldo_orcamento.emitir", "Relatório LDO & Orçamento"),
    ("relatorio_previsao_realizado.emitir", "Relatório previsão × realizado"),
    ("relatorio_kpis.emitir", "Relatório de KPIs (dashboard gerencial)"),
    ("relatorio_execucao_desembolso.emitir", "Relatório de execução do desembolso (previsto × liberado × pago)"),
    # Administração
    ("banco.administrar", "Inicializar/recriar o banco de dados (/init-db, /recreate-db)"),
]

_TODAS = {cod for cod, _ in PERMISSOES}
_CONS = {cod for cod in _TODAS if cod.endswith(".consultar")}
_REL = {cod for cod in _TODAS if cod.startswith("relatorio_") and cod.endswith(".emitir")}
# Módulo de extração é operacional — fora do perfil somente-leitura (spec
# extracao-configuravel R8); OPERADOR mantém as consultas via _CONS.
_CONS_EXTRACAO = {"fonte_extracao.consultar", "execucao_extracao.consultar"}

# Matriz default: perfil -> permissões
MATRIZ_PERFIS = {
    "ADMINISTRADOR": _TODAS,
    "GESTOR_FINANCEIRO": _TODAS - {"banco.administrar", "segregacao_lote.manter"},
    "OPERADOR": (
        {"dashboard.exibir"}
        | _CONS
        | _REL
        | {
            "lancamento.incluir", "lancamento.alterar", "lancamento.importar", "lancamento.visualizar",
            "saldo_bancario.incluir", "saldo_bancario.alterar", "saldo_bancario.importar",
            "pagamento.incluir", "pagamento.alterar", "pagamento.apropriar",
            "liberacao.manter", "lote_documento.incluir", "lote_documento.alterar", "remessa_lote.exportar",
            "repasse.importar",
            "loa.incluir", "loa.importar",
        }
    ),
    "CONSULTA": {"dashboard.exibir", "lancamento.visualizar"} | (_CONS - _CONS_EXTRACAO) | _REL,
    "EXTRACAO": {
        "lancamento.importar",
        "saldo_bancario.importar",
        "saldo_fundo.importar",
        "lancamento.consultar",
        "lancamento.visualizar",
        "saldo_bancario.consultar",
        "fundo.consultar",
        "conta.consultar",
        "extracao.executar",
        "fonte_extracao.consultar",
        "execucao_extracao.consultar",
    },
}

DESCRICAO_PERFIS = {
    "ADMINISTRADOR": "Acesso total, incluindo administração do banco de dados",
    "GESTOR_FINANCEIRO": "Acesso total ao negócio, sem administração do banco",
    "OPERADOR": "Operação diária: lançamentos, saldos, pagamentos, LOA e relatórios",
    "CONSULTA": "Somente leitura e relatórios",
    "EXTRACAO": "Conta de serviço para importações automatizadas",
}
