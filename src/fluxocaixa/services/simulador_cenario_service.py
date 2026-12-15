"""Service layer for Simulador de Cenários."""
import json
from collections import Counter
from datetime import date

from ..auth.contexto import cod_pessoa_atual
from ..models import (
    CenarioCorrecao,
    CenarioDefinicao,
    ModeloEconomicoParametro,
    SimuladorCenario,
    SimuladorCenarioHistorico,
)
from ..repositories import simulador_cenario_repository as repo
from ..repositories.simulador_cenario_historico_repository import (
    SimuladorCenarioHistoricoRepository,
)
from . import periodo_resolver
from ..utils import relogio

# ==================== CRUD Operations ====================

def list_simuladores() -> list[SimuladorCenario]:
    """Lista todos os cenários simuladores."""
    return repo.get_all_simuladores()


def list_active_simuladores() -> list[SimuladorCenario]:
    """Lista apenas cenários ativos."""
    return repo.get_active_simuladores()


SITUACOES_DA_LISTA = ('ativo', 'inativo', 'todos')
MSG_REATIVADO = "Cenário de previsão reativado com sucesso."


def listar_por_situacao(situacao: str | None) -> tuple[str, list[SimuladorCenario]]:
    """R51: cenários por situação (`ativo` padrão; valor inválido vira ativo)."""
    situacao = situacao if situacao in SITUACOES_DA_LISTA else 'ativo'
    if situacao == 'ativo':
        return situacao, list_active_simuladores()
    consulta = SimuladorCenario.query
    if situacao == 'inativo':
        consulta = consulta.filter(SimuladorCenario.ind_status != 'A')
    return situacao, consulta.order_by(SimuladorCenario.dat_criacao.desc()).all()


def get_simulador(seq_simulador_cenario: int) -> SimuladorCenario | None:
    """Busca um cenário simulador por ID."""
    return repo.get_simulador_by_id(seq_simulador_cenario)


MSG_CENARIO_NAO_ENCONTRADO = "Cenário de previsão não encontrado."
MSG_CENARIO_INATIVO = "Cenário inativo: reative para alterar."
MSG_JA_ATIVO = "O cenário já está ativo."
MSG_INTERPRETACAO_TRAVADA = (
    "O cenário tem versão publicada: o ano-base e a periodicidade não podem mudar, porque a "
    "versão publicada é interpretada com eles. Copie o cenário para projetar outro ano ou "
    "outra periodicidade.")


def _consulta_cenario(seq_simulador_cenario: int, travar: bool = False):
    consulta = SimuladorCenario.query.filter_by(seq_simulador_cenario=seq_simulador_cenario)
    # trava a LINHA do cenário (PostgreSQL): publicar e mudar o ano-base/a
    # periodicidade não intercalam a checagem com a escrita
    # `populate_existing`: o objeto já na sessão é RELIDO sob a trava (sem
    # isso o FOR UPDATE trava a linha, mas compara com valores velhos)
    return consulta.with_for_update().populate_existing() if travar else consulta


def cenario_ativo(seq_simulador_cenario: int, travar: bool = False) -> SimuladorCenario:
    """Origem única de "cenário que aceita escrita" (previsao R37): inativo é
    somente leitura em toda escrita, salvo inativar e reativar."""
    from .validacao import RegraNegocioError

    cenario = _consulta_cenario(seq_simulador_cenario, travar).first()
    if cenario is None:
        raise RegraNegocioError(MSG_CENARIO_NAO_ENCONTRADO)
    if cenario.ind_status != 'A':
        raise RegraNegocioError(MSG_CENARIO_INATIVO)
    return cenario


def _exigir_interpretacao_preservada(cenario, ano_base, cod_periodicidade) -> None:
    """R37: com versão publicada, o ano-base e a periodicidade não mudam — a
    versão publicada é interpretada com eles. `num_periodos` pode mudar."""
    from ..repositories.projecao_versao_repository import tem_versao_publicada
    from .validacao import RegraNegocioError

    mudou_ano = int(ano_base) != int(cenario.ano_base)
    mudou_periodicidade = (periodo_resolver.normalizar(cod_periodicidade or periodo_resolver.MENSAL)
                           != periodo_resolver.normalizar(cenario.cod_periodicidade or periodo_resolver.MENSAL))
    if (mudou_ano or mudou_periodicidade) and tem_versao_publicada(cenario.seq_simulador_cenario):
        raise RegraNegocioError(MSG_INTERPRETACAO_TRAVADA)


def reativar_simulador(seq_simulador_cenario: int, user_id: int | None = None) -> SimuladorCenario:
    """Reativa um cenário inativo (R37). Sem snapshot de histórico; o nome não
    pode colidir com outro cenário ativo."""
    from ..models.base import db
    from .validacao import RegraNegocioError

    cenario = _consulta_cenario(seq_simulador_cenario, travar=True).first()
    if cenario is None:
        raise RegraNegocioError(MSG_CENARIO_NAO_ENCONTRADO)
    if cenario.ind_status == 'A':
        raise RegraNegocioError(MSG_JA_ATIVO)
    repetido = SimuladorCenario.query.filter(
        SimuladorCenario.ind_status == 'A', SimuladorCenario.nom_cenario == cenario.nom_cenario,
        SimuladorCenario.seq_simulador_cenario != seq_simulador_cenario).first()
    if repetido is not None:
        raise RegraNegocioError(f"Já existe cenário ativo chamado '{cenario.nom_cenario}'")
    cenario.ind_status = 'A'
    cenario.dat_alteracao = relogio.hoje()
    cenario.cod_pessoa_alteracao = user_id or cod_pessoa_atual()
    db.session.commit()
    return cenario


def delete_simulador(seq_simulador_cenario: int, user_id: int | None = None) -> SimuladorCenario | None:
    """Inativa logicamente um cenário simulador."""
    return repo.delete_simulador_logical(seq_simulador_cenario, user_id or cod_pessoa_atual())


# ==================== Criar Cenário Completo ====================

def criar_simulador_cenario(
    nom_cenario: str,
    dsc_cenario: str,
    ano_base: int,
    num_periodos: int,
    tipo_cenario_receita: str,
    config_receita: dict,
    tipo_cenario_despesa: str,
    config_despesa: dict,
    ajustes_receita: dict | None = None,
    ajustes_despesa: dict | None = None,
    user_id: int | None = None,
    cod_periodicidade: str = 'MENSAL',
    cod_metodo_base: str = 'MEDIA_SIMPLES',
    json_config_base: str | None = None,
    marcacoes: dict | None = None,
) -> SimuladorCenario:
    """
    Cria um cenário simulador completo com receita e despesa.

    `marcacoes` (modo "por qualificador" do formulário): {seq: (método,
    config)} gravadas na MESMA transação — marcação inválida desfaz o cenário
    inteiro (previsao R13).
    
    Args:
        nom_cenario: Nome do cenário
        dsc_cenario: Descrição
        ano_base: Ano base para projeção
        num_periodos: Número de meses a projetar
        tipo_cenario_receita: 'MANUAL', 'HOLT_WINTERS', 'ARIMA', 'SARIMA', 'REGRESSAO'
        config_receita: Dicionário com configuração específica do modelo
        ajustes_receita: Ajustes mensais para cenário manual (dict)
        tipo_cenario_despesa: 'MANUAL', 'LOA', 'MEDIA_HISTORICA'
        config_despesa: Dicionário com configuração específica
        ajustes_despesa: Ajustes mensais para cenário manual (dict)
        user_id: ID do usuário criando o cenário
        cod_periodicidade: 'ANUAL', 'MENSAL', 'QUINZENAL', 'SEMANAL'
        cod_metodo_base: 'MEDIA_SIMPLES', 'MEDIA_PONDERADA', 'VALOR_FIXO'
        json_config_base: JSON com config da base histórica
    
    Returns:
        SimuladorCenario criado
    """
    # TRANSAÇÃO ÚNICA (previsao R13): cabeçalho + configs + ajustes comitam
    # juntos — antes o cabeçalho já estava commitado quando a config falhava
    # (modelo não aplicável à perna) e sobrava um cenário órfão.
    from ..models.base import db
    from ..models.lancamento import TIPO_CREDITO, TIPO_DEBITO

    try:
        simulador = SimuladorCenario(
            nom_cenario=nom_cenario,
            dsc_cenario=dsc_cenario,
            ano_base=ano_base,
            num_periodos=num_periodos,
            cod_periodicidade=cod_periodicidade,
            cod_metodo_base=cod_metodo_base,
            json_config_base=json_config_base,
            ind_status='A',
            cod_pessoa_inclusao=user_id or cod_pessoa_atual(),
        )
        repo.create_simulador(simulador, commit=False)

        for perna, modelo, cfg, ajustes, prefixo in (
            (TIPO_CREDITO, tipo_cenario_receita, config_receita, ajustes_receita, ''),
            (TIPO_DEBITO, tipo_cenario_despesa, config_despesa, ajustes_despesa, 'desp_'),
        ):
            if not modelo:
                continue
            _validar_configuracao_da_perna(modelo, cfg, ano_base, json_config_base)
            config = criar_config(
                simulador.seq_simulador_cenario, perna, modelo, cfg or {},
                commit=False)
            # R43: o ajuste vale sobre QUALQUER método (como atualizar já gravava)
            if ajustes:
                _criar_ajustes(config.seq_cenario_config, ajustes, ano_base,
                               prefixo, commit=False)
        if marcacoes:
            from .metodo_qualificador_service import aplicar_marcacoes_do_formulario

            aplicar_marcacoes_do_formulario(simulador.seq_simulador_cenario,
                                            marcacoes, user_id)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    return simulador


def atualizar_cenario_por_qualificador(
    seq_simulador_cenario: int,
    nom_cenario: str,
    dsc_cenario: str,
    ano_base: int,
    num_periodos: int,
    marcacoes: dict,
    user_id: int | None = None,
    cod_periodicidade: str = 'MENSAL',
    cod_metodo_base: str = 'MEDIA_SIMPLES',
    json_config_base: str | None = None,
) -> SimuladorCenario | None:
    """Atualização do formulário no modo "por qualificador": cabeçalho +
    sincronização das marcações, numa transação única. A configuração das
    pernas (padrão) NÃO é tocada — segue valendo para as rubricas sem método.
    """
    from ..models.base import db
    from .metodo_qualificador_service import aplicar_marcacoes_do_formulario

    simulador = repo.get_simulador_by_id(seq_simulador_cenario)
    if not simulador:
        return None
    cenario_ativo(seq_simulador_cenario, travar=True)  # R37
    _exigir_interpretacao_preservada(simulador, ano_base, cod_periodicidade)
    try:
        criar_snapshot_cenario(seq_simulador_cenario, user_id)
    except Exception:  # snapshot é auditoria; não bloqueia a edição
        pass
    # R41: a perna continua valendo para as rubricas sem método — a base e o
    # ano mudam aqui, então o crescimento da perna é revalidado
    for config in repo.get_configs_by_simulador(seq_simulador_cenario):
        try:
            cfg = json.loads(config.json_configuracao or '{}')
        except (json.JSONDecodeError, TypeError):
            cfg = {}
        _validar_configuracao_da_perna(config.cod_tipo_modelo, cfg, ano_base, json_config_base)
    try:
        simulador.nom_cenario = nom_cenario
        simulador.dsc_cenario = dsc_cenario
        simulador.ano_base = ano_base
        simulador.num_periodos = num_periodos
        simulador.cod_periodicidade = cod_periodicidade
        simulador.cod_metodo_base = cod_metodo_base
        simulador.json_config_base = json_config_base
        simulador.dat_alteracao = relogio.hoje()
        simulador.cod_pessoa_alteracao = user_id or cod_pessoa_atual()
        db.session.flush()
        aplicar_marcacoes_do_formulario(seq_simulador_cenario, marcacoes, user_id)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return simulador


MSG_PERNA_ANOS_CRESCIMENTO = ("Os anos da Base Histórica (referência do crescimento na "
                              "perna) devem estar entre {primeiro} e {ultimo}.")
MSG_PERNA_MEDIA_SEM_ANOS = ("Escolha pelo menos um ano na Base Histórica para a média de "
                            "crescimento da perna.")


def _crescimento_da_perna(modelo: str, cfg: dict, ano_base: int,
                          json_config_base: str | None) -> dict:
    """Crescimento da perna normalizado (R41). Na perna os anos de
    referência são os da Base Histórica do cenário — as mensagens citam a
    Base Histórica, o campo que o usuário vê (divergência de texto)."""
    from .formula_engine import (
        JANELA_ANOS_REFERENCIA, MSG_ANOS_REFERENCIA, MSG_MEDIA_SEM_ANOS, normalizar_crescimento,
    )
    from .validacao import RegraNegocioError

    try:
        anos = (json.loads(json_config_base or '{}') or {}).get('anos') or []
    except (json.JSONDecodeError, TypeError, AttributeError):
        anos = []
    try:
        return normalizar_crescimento(
            modelo, {'mes_referencia': (cfg or {}).get('mes_referencia'),
                     'anos_referencia': anos}, ano_base)
    except RegraNegocioError as exc:
        primeiro, ultimo = ano_base - JANELA_ANOS_REFERENCIA, ano_base - 1
        if str(exc) == MSG_ANOS_REFERENCIA.format(primeiro=primeiro, ultimo=ultimo):
            raise RegraNegocioError(MSG_PERNA_ANOS_CRESCIMENTO.format(
                primeiro=primeiro, ultimo=ultimo)) from None
        if str(exc) == MSG_MEDIA_SEM_ANOS:
            raise RegraNegocioError(MSG_PERNA_MEDIA_SEM_ANOS) from None
        raise


def _validar_configuracao_da_perna(modelo: str, cfg: dict | None, ano_base: int,
                                   json_config_base: str | None) -> None:
    """R41: parâmetros do modelo nas faixas da referência; crescimento com
    mês 1..12 e anos da Base Histórica de ano−10 a ano−1 — a média exige ao
    menos um."""
    from .modelos_economicos_service import validar_parametros_do_modelo

    validar_parametros_do_modelo(modelo, cfg or {})
    if modelo in ('CRESCIMENTO_ANO', 'MEDIA_CRESCIMENTO'):
        _crescimento_da_perna(modelo, cfg or {}, ano_base, json_config_base)


def _validar_modelo_na_perna(cod_tipo_modelo: str, cod_tipo_lancamento: str) -> None:
    """Catálogo: o modelo serve a esta perna? (R2)"""
    from ..models.simulador_cenario import pernas_do_modelo
    from .validacao import RegraNegocioError

    from .previsao_programacao_service import MSG_PADRAO_DA_PERNA, PROGRAMACAO

    if cod_tipo_modelo == PROGRAMACAO:
        # R47: a programação não cobre toda a despesa — só em marcação
        raise RegraNegocioError(MSG_PADRAO_DA_PERNA)
    pernas = pernas_do_modelo(cod_tipo_modelo)
    if not pernas:
        raise RegraNegocioError(
            f"Tipo de modelo '{cod_tipo_modelo}' não está disponível")
    if cod_tipo_lancamento not in pernas:
        raise RegraNegocioError(
            f"O modelo '{cod_tipo_modelo}' não se aplica a essa perna "
            f"({cod_tipo_lancamento}) — aceita apenas {', '.join(pernas)}")
    # R45: a perna primeiro, a situação depois (como a referência)
    from .catalogo_metodos_service import exigir_metodo_ativo

    exigir_metodo_ativo(cod_tipo_modelo)


def criar_config(seq_simulador_cenario: int, cod_tipo_lancamento: str,
                 cod_tipo_modelo: str, configuracao: dict,
                 commit: bool = True) -> CenarioDefinicao:
    """Cria a configuração de UMA perna, validando catálogo e unicidade (R1/R2)."""
    from .validacao import RegraNegocioError

    _validar_modelo_na_perna(cod_tipo_modelo, cod_tipo_lancamento)
    if repo.get_config_by_perna(seq_simulador_cenario, cod_tipo_lancamento):
        raise RegraNegocioError(
            f"A perna {cod_tipo_lancamento} já está configurada neste cenário")

    return repo.create_config(CenarioDefinicao(
        seq_simulador_cenario=seq_simulador_cenario,
        cod_tipo_lancamento=cod_tipo_lancamento,
        cod_tipo_modelo=cod_tipo_modelo,
        json_configuracao=json.dumps(configuracao or {}),
    ), commit=commit)


def _validar_qualificador_folha(seq_qualificador: int) -> None:
    """Ajuste só aponta para folha (spec cadastros-nucleo R14).

    Fecha o terceiro verbo do plano ("lançamento/ajuste/mapeamento só em
    folha"): `lancamento_service` e `mapeamento_service` já validavam, o ajuste
    não. Mesma origem única — `Qualificador.is_folha()`.
    """
    from ..models import Qualificador
    from .validacao import RegraNegocioError

    qualificador = Qualificador.query.get(seq_qualificador)
    if qualificador is None or qualificador.ind_status != 'A':
        raise RegraNegocioError("Qualificador do ajuste inexistente ou inativo")
    if not qualificador.is_folha():
        raise RegraNegocioError(
            f"Ajustes só podem apontar para qualificadores folha — "
            f"{qualificador.num_qualificador} possui filhos ativos"
        )


def _criar_ajustes(seq_cenario_config: int, ajustes_data: dict, ano_base: int,
                   prefixo: str = '', commit: bool = True):
    """Ajustes de UMA perna. `prefixo='desp_'` para débito — o formato achatado
    do form web separa as pernas pelo prefixo da chave."""
    marca = f'val_ajuste_{prefixo}'
    for chave, valor in (ajustes_data or {}).items():
        if not chave.startswith(marca) or not valor:
            continue
        if not prefixo and chave.startswith('val_ajuste_desp_'):
            continue  # chave da outra perna
        try:
            partes = chave[len(marca):].split('_')
            mes, seq_qualificador = int(partes[0]), int(partes[1])
            tipo = ajustes_data.get(
                f'cod_tipo_ajuste_{prefixo}{mes}_{seq_qualificador}', 'P')
            val_ajuste = float(valor)
        except (ValueError, IndexError):
            continue  # chave malformada do form — ignorar é deliberado

        # ⚠️ A validação fica FORA do try acima. Lá dentro, o `except
        # (ValueError, IndexError)` engoliria qualquer coisa que casasse — e a
        # regra de negócio passaria a depender de qual exceção o parser resolve
        # tolerar. `RegraNegocioError` herda de Exception e escaparia hoje, mas
        # essa é a espécie de sutileza que quebra na próxima edição.
        _validar_qualificador_folha(seq_qualificador)
        # F10.1 (R25): ajuste aponta para o qualificador do exercício-alvo —
        # regra de transição, terceira porta ao lado de manual e importação.
        from ..models import Qualificador
        from .qualificador_service import validar_qualificador_do_exercicio

        validar_qualificador_do_exercicio(
            Qualificador.query.get(seq_qualificador), ano_base)

        repo.create_ajuste(CenarioCorrecao(
            seq_cenario_config=seq_cenario_config,
            seq_qualificador=seq_qualificador, ano=ano_base, mes=mes,
            cod_tipo_ajuste=tipo, val_ajuste=val_ajuste,
        ), commit=commit)


def _criar_parametros_economicos(seq_cenario_config: int, parametros: list[dict]):
    """Helper para criar parâmetros de modelos econômicos."""
    for param in parametros:
        modelo_param = ModeloEconomicoParametro(
            seq_cenario_config=seq_cenario_config,
            nom_variavel=param['nome'],
            val_coeficiente=param['coeficiente'],
            json_valores_historicos=json.dumps(param.get('valores_historicos', [])),
        )
        repo.create_parametro_economico(modelo_param)


# ==================== Atualizar Cenário ====================

def atualizar_simulador_cenario(
    seq_simulador_cenario: int,
    nom_cenario: str,
    dsc_cenario: str,
    ano_base: int,
    num_periodos: int,
    tipo_cenario_receita: str,
    config_receita: dict,
    tipo_cenario_despesa: str,
    config_despesa: dict,
    ajustes_receita: dict | None = None,
    ajustes_despesa: dict | None = None,
    user_id: int | None = None,
    cod_periodicidade: str = 'MENSAL',
    cod_metodo_base: str = 'MEDIA_SIMPLES',
    json_config_base: str | None = None,
) -> SimuladorCenario | None:
    """Atualiza um cenário simulador existente."""
    simulador = repo.get_simulador_by_id(seq_simulador_cenario)
    if not simulador:
        return None
    cenario_ativo(seq_simulador_cenario, travar=True)  # R37
    _exigir_interpretacao_preservada(simulador, ano_base, cod_periodicidade)
    
    # Criar snapshot do estado atual ANTES de atualizar
    try:
        criar_snapshot_cenario(seq_simulador_cenario, user_id)
    except Exception as e:
        # Log error but continue with update
        print(f"Erro ao criar snapshot: {e}")
    
    # Atualizar dados principais
    simulador.nom_cenario = nom_cenario
    simulador.dsc_cenario = dsc_cenario
    simulador.ano_base = ano_base
    simulador.num_periodos = num_periodos
    simulador.cod_periodicidade = cod_periodicidade
    simulador.cod_metodo_base = cod_metodo_base
    simulador.json_config_base = json_config_base
    simulador.dat_alteracao = relogio.hoje()
    simulador.cod_pessoa_alteracao = user_id or cod_pessoa_atual()
    
    # Atualização por perna — sem os dois blocos espelhados de antes
    from ..models.lancamento import TIPO_CREDITO, TIPO_DEBITO

    # TRANSAÇÃO ÚNICA (previsao R13): a exclusão dos ajustes antigos fica
    # PENDENTE até o commit final — se os novos falharem no meio, o rollback
    # devolve os antigos (antes: exclusão commitada + novos parciais).
    from ..models.base import db

    try:
        for perna, modelo, cfg, ajustes, prefixo in (
            (TIPO_CREDITO, tipo_cenario_receita, config_receita, ajustes_receita, ''),
            (TIPO_DEBITO, tipo_cenario_despesa, config_despesa, ajustes_despesa, 'desp_'),
        ):
            config = repo.get_config_by_perna(seq_simulador_cenario, perna)
            if modelo:
                _validar_configuracao_da_perna(modelo, cfg, ano_base,
                                               simulador.json_config_base)
            if config is None:
                if modelo:
                    config = criar_config(seq_simulador_cenario, perna, modelo,
                                          cfg or {}, commit=False)
                else:
                    continue
            elif modelo:
                _validar_modelo_na_perna(modelo, perna)
                config.cod_tipo_modelo = modelo
                config.json_configuracao = json.dumps(cfg) if cfg else None

            repo.delete_ajustes_by_config_ano(config.seq_cenario_config,
                                              ano_base, commit=False)
            if ajustes:
                _criar_ajustes(config.seq_cenario_config, ajustes, ano_base,
                               prefixo, commit=False)

            if perna == TIPO_CREDITO and modelo == 'REGRESSAO' and (cfg or {}).get('parametros'):
                repo.delete_parametros_by_config(config.seq_cenario_config,
                                                 commit=False)
                _criar_parametros_economicos(config.seq_cenario_config,
                                             cfg['parametros'])

        repo.commit()
    except Exception:
        db.session.rollback()
        raise
    return simulador


# ==================== Duplicar Cenário (previsao RN19–RN21) ====================

def duplicar_cenario(seq_simulador_cenario: int, nom_cenario: str,
                     congelar_formulas: bool = False,
                     user_id: int | None = None) -> SimuladorCenario:
    """Cópia PROFUNDA e independente do cenário, numa transação única.

    Leva cabeçalho, configuração das pernas, ajustes, parâmetros econômicos,
    valores de parâmetro de fórmula, marcações por qualificador e fórmulas
    próprias. NÃO leva versões: a cópia nasce sem histórico (versão é
    registro de quem publicou). `seq_cenario_origem` guarda o rastro.

    `congelar_formulas` transforma as fórmulas da biblioteca que o cenário
    usa por referência em fórmulas PRÓPRIAS da cópia (RN20) — blindagem contra
    mudança futura da biblioteca.
    """
    from ..models import (
        CenarioExpressao,
        CenarioTecnica,
        CenarioPremissa,
    )
    from ..models.base import db
    from .validacao import RegraNegocioError

    origem = repo.get_simulador_by_id(seq_simulador_cenario)
    if origem is None or origem.ind_status != 'A':
        raise RegraNegocioError("Cenário de origem inexistente ou inativo")
    nom_cenario = (nom_cenario or '').strip()
    if not nom_cenario:
        raise RegraNegocioError("Informe o nome da cópia")
    if len(nom_cenario) > 100:
        raise RegraNegocioError("O nome do cenário tem até 100 caracteres")
    repetido = SimuladorCenario.query.filter(
        SimuladorCenario.ind_status == 'A',
        SimuladorCenario.nom_cenario == nom_cenario).first()
    if repetido is not None:
        raise RegraNegocioError(f"Já existe cenário ativo chamado '{nom_cenario}'")

    autor = user_id or cod_pessoa_atual()
    try:
        copia = SimuladorCenario(
            nom_cenario=nom_cenario,
            dsc_cenario=origem.dsc_cenario,
            ano_base=origem.ano_base,
            num_periodos=origem.num_periodos,
            cod_periodicidade=origem.cod_periodicidade,
            cod_metodo_base=origem.cod_metodo_base,
            json_config_base=origem.json_config_base,
            seq_cenario_origem=origem.seq_simulador_cenario,
            seq_setor_previsao=origem.seq_setor_previsao,
            ind_status='A',
            cod_pessoa_inclusao=autor,
        )
        repo.create_simulador(copia, commit=False)
        novo_id = copia.seq_simulador_cenario

        for config in list(origem.configs):
            nova = CenarioDefinicao(
                seq_simulador_cenario=novo_id,
                cod_tipo_lancamento=config.cod_tipo_lancamento,
                cod_tipo_modelo=config.cod_tipo_modelo,
                json_configuracao=config.json_configuracao,
            )
            db.session.add(nova)
            db.session.flush()
            for ajuste in list(config.ajustes):
                db.session.add(CenarioCorrecao(
                    seq_cenario_config=nova.seq_cenario_config,
                    seq_qualificador=ajuste.seq_qualificador,
                    ano=ajuste.ano, mes=ajuste.mes,
                    cod_tipo_ajuste=ajuste.cod_tipo_ajuste,
                    val_ajuste=ajuste.val_ajuste,
                    dsc_ajuste=ajuste.dsc_ajuste,
                ))
            for parametro in list(config.parametros_economicos):
                db.session.add(ModeloEconomicoParametro(
                    seq_cenario_config=nova.seq_cenario_config,
                    nom_variavel=parametro.nom_variavel,
                    val_coeficiente=parametro.val_coeficiente,
                    json_valores_historicos=parametro.json_valores_historicos,
                ))

        for valor in CenarioPremissa.query.filter_by(
                seq_simulador_cenario=seq_simulador_cenario).all():
            db.session.add(CenarioPremissa(
                seq_simulador_cenario=novo_id,
                nom_parametro=valor.nom_parametro,
                val_parametro=valor.val_parametro,
            ))

        for marcacao in CenarioTecnica.query.filter_by(
                seq_simulador_cenario=seq_simulador_cenario).all():
            db.session.add(CenarioTecnica(
                seq_simulador_cenario=novo_id,
                seq_qualificador=marcacao.seq_qualificador,
                cod_metodo=marcacao.cod_metodo,
                json_configuracao=marcacao.json_configuracao,
                cod_pessoa_inclusao=autor,
            ))

        proprias = {}
        for formula in CenarioExpressao.query.filter_by(
                seq_simulador_cenario=seq_simulador_cenario).all():
            proprias[formula.seq_qualificador] = formula.dsc_formula_expressao
        if congelar_formulas:
            from .formula_engine import expressoes_do_cenario

            for folha, expressao in expressoes_do_cenario(seq_simulador_cenario):
                proprias.setdefault(folha.seq_qualificador, expressao)
        for seq_qualificador, expressao in proprias.items():
            db.session.add(CenarioExpressao(
                seq_simulador_cenario=novo_id,
                seq_qualificador=seq_qualificador,
                dsc_formula_expressao=expressao,
                cod_pessoa_inclusao=autor,
            ))

        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return copia


# ==================== Obter Dados Completos ====================

def obter_simulador_completo(seq_simulador_cenario: int) -> dict | None:
    """Cenário com as configs por perna.

    O shape mantém as chaves 'receita'/'despesa' por compatibilidade — quem
    consome (web, snapshot, `executar_simulacao`) fala essa língua. O que
    unificou foi o ARMAZENAMENTO e o despacho; o DTO é fachada.
    """
    from ..models.lancamento import TIPO_CREDITO, TIPO_DEBITO

    simulador = repo.get_simulador_by_id(seq_simulador_cenario)
    if not simulador:
        return None

    resultado = {'simulador': simulador, 'receita': {}, 'despesa': {}}
    for perna, chave in ((TIPO_CREDITO, 'receita'), (TIPO_DEBITO, 'despesa')):
        config = repo.get_config_by_perna(seq_simulador_cenario, perna)
        if config is None:
            continue
        resultado[chave]['config'] = config
        resultado[chave]['ajustes'] = repo.get_ajustes_by_config(config.seq_cenario_config)
        if perna == TIPO_CREDITO:
            resultado[chave]['parametros'] = repo.get_parametros_by_config(
                config.seq_cenario_config)
    return resultado


# ==================== Histórico de Cenários ====================

def criar_snapshot_cenario(seq_simulador_cenario: int, user_id: int | None = None) -> SimuladorCenarioHistorico:
    """
    Cria um snapshot do estado atual do cenário.
    
    Args:
        seq_simulador_cenario: ID do cenário
        user_id: ID do usuário criando o snapshot
    
    Returns:
        SimuladorCenarioHistorico criado
    """
    # Obter estado completo do cenário
    cenario_completo = obter_simulador_completo(seq_simulador_cenario)
    
    if not cenario_completo:
        raise ValueError(f"Cenário {seq_simulador_cenario} não encontrado")
    
    # Serializar para JSON
    snapshot_data = {
        'simulador': {
            'seq_simulador_cenario': cenario_completo['simulador'].seq_simulador_cenario,
            'nom_cenario': cenario_completo['simulador'].nom_cenario,
            'dsc_cenario': cenario_completo['simulador'].dsc_cenario,
            'ano_base': cenario_completo['simulador'].ano_base,
            'num_periodos': cenario_completo['simulador'].num_periodos,
        },
        'receita': {
            'config': {
                'cod_tipo_cenario': cenario_completo['receita']['config'].cod_tipo_modelo if cenario_completo['receita'].get('config') else None,
                'json_configuracao': cenario_completo['receita']['config'].json_configuracao if cenario_completo['receita'].get('config') else None,
            },
            'ajustes': [
                {
                    'seq_qualificador': a.seq_qualificador,
                    'ano': a.ano,
                    'mes': a.mes,
                    'cod_tipo_ajuste': a.cod_tipo_ajuste,
                    'val_ajuste': float(a.val_ajuste) if a.val_ajuste else 0
                }
                for a in cenario_completo['receita'].get('ajustes', [])
            ]
        },
        'despesa': {
            'config': {
                'cod_tipo_cenario': cenario_completo['despesa']['config'].cod_tipo_modelo if cenario_completo['despesa'].get('config') else None,
                'json_configuracao': cenario_completo['despesa']['config'].json_configuracao if cenario_completo['despesa'].get('config') else None,
            },
            'ajustes': [
                {
                    'seq_qualificador': a.seq_qualificador,
                    'ano': a.ano,
                    'mes': a.mes,
                    'cod_tipo_ajuste': a.cod_tipo_ajuste,
                    'val_ajuste': float(a.val_ajuste) if a.val_ajuste else 0
                }
                for a in cenario_completo['despesa'].get('ajustes', [])
            ]
        }
    }
    
    # Criar snapshot
    historico_repo = SimuladorCenarioHistoricoRepository()
    snapshot = SimuladorCenarioHistorico(
        seq_simulador_cenario=seq_simulador_cenario,
        cod_pessoa_snapshot=user_id or cod_pessoa_atual(),
        json_snapshot=json.dumps(snapshot_data)
    )
    
    return historico_repo.create_snapshot(snapshot)


# ==================== Executar Simulação ====================

def _projetar_perna(perna: str, config, ajustes, simulador, modelos, pd):
    """Despacha UMA perna para o motor do seu `cod_tipo_modelo`.

    Substitui os dois blocos espelhados de ~200 linhas que existiam aqui: os
    ramos de receita e de despesa eram cópia literal um do outro salvo o nome
    (as duas funções MANUAL diferiam em UMA linha funcional). Devolve
    `(projecao, detalhada)`.

    ⚠️ Convenção de sinal (D7/R6): todo motor devolve MAGNITUDE. O sinal do
    fluxo vem da perna na leitura — a mesma regra que a F6.1b deu ao lançamento.
    """


    from ..models.lancamento import TIPO_CREDITO
    from .formula_engine import (
        projetar_cenario_formula,
        projetar_crescimento_ultimo_ano,
        projetar_media_crescimento_anos,
    )

    vazio = pd.DataFrame({'data': [], 'valor_projetado': []})
    if config is None:
        return vazio, None

    def _por_folha(projecao):
        """Saída por folha dos modelos AGREGADOS (previsao RN05/RN14): o
        total treinado é distribuído aos qualificadores do modelo pela
        participação no realizado do ano anterior. Antes a detalhada era
        `None` (ou uma cópia sem qualificador) e os relatórios que leem por
        rubrica mostravam previsão zero; a receita sem qualificador caía no
        grupo "não classificado" da simulação de disponibilidade."""
        from .metodo_qualificador_service import distribuir_projecao_agregada

        quals = cfg.get('seq_qualificadores') or (
            [cfg['seq_qualificador']] if cfg.get('seq_qualificador') else [])
        return distribuir_projecao_agregada(projecao, quals, ano_base)

    modelo = config.cod_tipo_modelo
    periodicidade = periodo_resolver.normalizar(simulador.cod_periodicidade or 'MENSAL')
    ano_base = simulador.ano_base
    periodos = simulador.num_periodos
    # ⚠️ Motores mensais recebem MESES, nunca a quantidade de períodos (R22):
    # 24 quinzenas viravam 24 meses (dois anos, total dobrado), 52 semanas 52
    # meses e o ANUAL (1 período) projetava UM mês — 1/12 do ano.
    meses = _meses_do_horizonte(periodicidade, ano_base, periodos)
    cfg = json.loads(config.json_configuracao or '{}')
    tipo_fluxo = 'receita' if perna == TIPO_CREDITO else 'despesa'

    def _na_periodicidade(projecao):
        return _converter_para_periodicidade(projecao, periodicidade, ano_base, periodos)

    def _historico(anos_atras: int, minimo: int | None = None):
        """Série histórica da perna EM MAGNITUDE, no recorte do modelo.

        ⚠️ A magnitude vale para a entrada, não só para a saída (R6). Os
        motores foram escritos assumindo série positiva — `projetar_media_
        historica` aplica um piso `max(valor, 0)` — e com a despesa chegando
        negativa ele projetava ZERO para toda despesa, sempre. Bug anterior a
        esta fase, mascarado por um tempo pelo resíduo da F6.1b. Com uma
        convenção só (valor positivo, sinal na perna) o piso volta a fazer o
        que pretendia: barrar projeção negativa.
        """
        quals = cfg.get('seq_qualificadores', [])
        # Lista com UM qualificador é o caso comum da tela; antes caía no
        # `elif um` (chave ausente) e a série vinha VAZIA — modelo sem treino.
        um = cfg.get('seq_qualificador') or (quals[0] if len(quals) == 1 else None)
        seqs = quals if quals and len(quals) > 1 else ([um] if um else [])
        if not seqs:
            return pd.DataFrame(columns=['data', 'valor'])
        # janela de 1º de janeiro, série regular (previsao R18) e magnitude
        # (R20) — as três vêm da origem única
        return modelos.obter_serie_do_ano_base(seqs, ano_base, anos_atras, minimo=minimo,
                                               perna=perna)

    def _com_serie_info(projecao, historico):
        """F10.2 (previsao R17): a projeção declara com quanto treinou —
        anexado DEPOIS de `_magnitude` (cópias podem perder attrs)."""
        try:
            projecao.attrs['serie_info'] = {
                'pontos': int(len(historico)),
                # meses com valor ≠ 0: a série cobre o período carregado da
                # perna (R40) e a "série curta" do R30 é medida por eles
                'meses_com_valor': int((historico['valor'] != 0).sum()) if len(historico) else 0,
                'anos': sorted({d.year for d in historico['data']}),
            }
        except Exception:  # cosmético — nunca derruba a projeção
            pass
        return projecao

    if modelo == 'MANUAL':
        projecao = _executar_cenario_manual(ajustes, ano_base, periodos, periodicidade)
        return projecao, projecao.copy()

    if modelo in ('HOLT_WINTERS', 'ARIMA', 'SARIMA', 'XGBOOST', 'LIGHTGBM'):
        motor = {
            'HOLT_WINTERS': modelos.projetar_holt_winters,
            'ARIMA': modelos.projetar_arima,
            'SARIMA': modelos.projetar_sarima,
            'XGBOOST': modelos.projetar_xgboost,
            'LIGHTGBM': modelos.projetar_lightgbm,
        }[modelo]
        # janela da origem única (R26) — a perna usava 3 anos para todo modelo
        historico = _historico(modelos.JANELA_EM_ANOS[modelo], modelos.MINIMO_DE_MESES[modelo])
        projecao = (modelos.projetar_com_memoria(modelo, motor, historico, meses, cfg, ano_base)
                    if len(historico) >= modelos.MINIMO_DE_MESES[modelo] else vazio)
        projecao = _com_serie_info(_magnitude(_na_periodicidade(projecao)), historico)
        return projecao, _por_folha(projecao)

    if modelo == 'REGRESSAO':
        return _magnitude(_na_periodicidade(
            modelos.projetar_regressao_multipla(meses, cfg, ano_base))), None

    if modelo == 'LOA':
        # Datado pelo ANO-BASE, não pelo relógio: `date.today()` deslocava a
        # projeção um mês a cada mês que passava (e quebrava a golden).
        return _magnitude(_na_periodicidade(
            modelos.projetar_loa(meses, cfg, ano_base=ano_base))), None

    if modelo == 'MEDIA_HISTORICA':
        historico = _historico(modelos.JANELA_EM_ANOS[modelo])
        projecao = (modelos.projetar_media_historica(historico, meses, cfg, ano_base)
                    if len(historico) > 0 else vazio)
        projecao = _com_serie_info(_magnitude(_na_periodicidade(projecao)), historico)
        return projecao, _por_folha(projecao)

    if modelo == 'FORMULA':
        config_base = {}
        if simulador.json_config_base:
            try:
                config_base = json.loads(simulador.json_config_base)
            except (json.JSONDecodeError, TypeError):
                pass
        projecao = projetar_cenario_formula(
            seq_simulador_cenario=simulador.seq_simulador_cenario,
            ano_base=ano_base, periodos=periodos, tipo_fluxo=tipo_fluxo,
            periodicidade=simulador.cod_periodicidade or 'ANUAL',
            metodo_base=simulador.cod_metodo_base or 'MEDIA_SIMPLES',
            config_base=config_base,
        )
        # aviso da base (R40: ano descartado, rubrica sem realizado) viaja em
        # attrs — `_magnitude` devolve cópia e pode perdê-lo
        degradacao = projecao.attrs.get('degradacao')
        projecao = _magnitude(projecao)
        if degradacao:
            projecao.attrs['degradacao'] = degradacao
        return projecao, (projecao.copy() if len(projecao) > 0 else None)

    if modelo in ('CRESCIMENTO_ANO', 'MEDIA_CRESCIMENTO'):
        from .validacao import RegraNegocioError

        quals = cfg.get('seq_qualificadores', [])
        try:
            # R41: a configuração gravada é revalidada no cálculo (o ano-base
            # ou a base podem ter mudado depois); erro de negócio vira aviso
            # e projeção vazia, como o ano sem mês encerrado
            normalizada = _crescimento_da_perna(modelo, cfg, ano_base,
                                                simulador.json_config_base)
            anos = normalizada['anos_referencia']
            # sem mês informado vale o último encerrado (antes, 6 fixo)
            mes_ref = normalizada.get('mes_referencia')
            if modelo == 'CRESCIMENTO_ANO':
                projecao = projetar_crescimento_ultimo_ano(
                    seq_qualificadores=quals, ano_projecao=ano_base,
                    ano_referencia=max(anos) if anos else ano_base - 1,
                    mes_referencia=mes_ref, num_periodos=meses)
            else:
                projecao = projetar_media_crescimento_anos(
                    seq_qualificadores=quals, ano_projecao=ano_base,
                    anos_referencia=anos, mes_referencia=mes_ref, num_periodos=meses)
        except RegraNegocioError as exc:
            # a perna não tem lacuna por folha: projeção vazia + aviso
            sem_mes = vazio.copy()
            sem_mes.attrs['degradacao'] = str(exc)
            return sem_mes, None
        aviso = projecao.attrs.get('degradacao')
        projecao = _magnitude(_na_periodicidade(projecao))
        if aviso:
            projecao.attrs['degradacao'] = aviso
        return projecao, _por_folha(projecao)

    return vazio, None


def _meses_do_horizonte(periodicidade: str, ano_base: int, periodos: int) -> int:
    """Meses de jan/ano-base até o mês da última data do cenário (R22) —
    o horizonte dos motores MENSAIS. ANUAL cobre até dezembro do último ano."""
    datas = periodo_resolver.serie_de_datas(periodicidade, ano_base, periodos or 1)
    ultima = max(datas)
    mes_final = 12 if periodicidade == periodo_resolver.ANUAL else ultima.month
    return max(1, (ultima.year - ano_base) * 12 + mes_final)


def _converter_para_periodicidade(projecao, periodicidade: str, ano_base: int,
                                  periodos: int):
    """Projeção MENSAL → periodicidade do cenário, preservando o total (R22).

    ANUAL soma os meses do ano na data do período; QUINZENAL/SEMANAL rateiam o
    mês pela quota de períodos que ele tem NESTA série — a mesma regra do
    MANUAL e do `emitir_mensal` (R15). MENSAL volta inalterado. Coluna
    `seq_qualificador` (quando existe) e `attrs` são preservados.
    """
    import pandas as pd

    if (projecao is None or len(projecao) == 0
            or periodicidade == periodo_resolver.MENSAL):
        return projecao
    datas = periodo_resolver.serie_de_datas(periodicidade, ano_base, periodos or 1)
    tem_seq = 'seq_qualificador' in projecao.columns
    por_mes: dict = {}
    for _, linha in projecao.iterrows():
        dia = pd.Timestamp(linha['data'])
        seq = linha['seq_qualificador'] if tem_seq else None
        chave = (seq, dia.year, dia.month)
        por_mes[chave] = por_mes.get(chave, 0.0) + float(linha['valor_projetado'] or 0)
    seqs = sorted({seq for seq, _a, _m in por_mes}, key=lambda s: (s is None, s))
    quota = Counter((d.year, d.month) for d in datas)
    linhas = []
    for seq in seqs:
        for dia in datas:
            if periodicidade == periodo_resolver.ANUAL:
                valor = sum(por_mes.get((seq, dia.year, m), 0.0) for m in range(1, 13))
            else:
                valor = (por_mes.get((seq, dia.year, dia.month), 0.0)
                         / (quota[(dia.year, dia.month)] or 1))
            linha = {'data': dia, 'valor_projetado': valor}
            if tem_seq:
                linha['seq_qualificador'] = seq
            linhas.append(linha)
    convertida = pd.DataFrame(linhas)
    convertida.attrs = dict(getattr(projecao, 'attrs', {}))
    return convertida


def _magnitude(projecao):
    """Garante a convenção do R6: valor projetado sempre positivo."""
    if projecao is None or len(projecao) == 0:
        return projecao
    projecao = projecao.copy()
    projecao['valor_projetado'] = projecao['valor_projetado'].abs()
    return projecao


def executar_simulacao(seq_simulador_cenario: int) -> dict | None:
    """Executa a simulação com a versão do De/Para FIXADA (previsao R33):
    todas as séries da execução leem a mesma versão, e ela vai no resultado
    (`versao_de_para`) — a versão salva a grava no resumo."""
    from .serie_historica import versao_fixada

    with versao_fixada() as versao:
        resultado = _executar_simulacao(seq_simulador_cenario)
    if resultado is not None:
        resultado['versao_de_para'] = versao
    return resultado


def _executar_simulacao(seq_simulador_cenario: int) -> dict | None:
    """Executa a simulação do cenário, uma perna por configuração.

    O shape de retorno é o mesmo de antes da unificação — `projecao_receita`,
    `projecao_despesa`, `_detalhada`, `cenario_total` e `resumo` —, porque
    `projecao_versao_service._montar_linhas_valor` e `dfc_projecao._mapa_ao_vivo`
    dependem dele.
    """
    import pandas as pd

    from ..models.lancamento import TIPO_CREDITO, TIPO_DEBITO
    from . import modelos_economicos_service as modelos

    cenario_completo = obter_simulador_completo(seq_simulador_cenario)
    if not cenario_completo:
        return None

    simulador = cenario_completo['simulador']
    pernas = {}
    for perna, chave in ((TIPO_CREDITO, 'receita'), (TIPO_DEBITO, 'despesa')):
        secao = cenario_completo.get(chave) or {}
        projecao, detalhada = _projetar_perna(
            perna, secao.get('config'), secao.get('ajustes', []),
            simulador, modelos, pd)
        config = secao.get('config')
        if (detalhada is not None and len(detalhada) and config is not None
                and 'cod_metodo' not in detalhada.columns):
            # Rastro do número (RN14): a configuração da perna é o "padrão"
            detalhada = detalhada.copy()
            detalhada['cod_metodo'] = config.cod_tipo_modelo
        pernas[chave] = (projecao, detalhada)

    # Marcações por qualificador (RN01–RN17): SÓ quando o cenário tem alguma —
    # sem marcação o resultado é exatamente o de antes. A marcação vence o
    # padrão da perna nas folhas que cobre.
    execucao_marcacoes = None
    from .metodo_qualificador_service import carregar_marcacoes, combinar

    marcacoes = carregar_marcacoes(seq_simulador_cenario)
    if marcacoes:
        combinadas, execucao_marcacoes = combinar(pernas, simulador, marcacoes)
        for chave, (projecao, detalhada) in combinadas.items():
            projecao.attrs = dict(getattr(pernas[chave][0], 'attrs', {}))
            pernas[chave] = (projecao, detalhada)

    # R43: o ajuste da configuração da perna vale DEPOIS de qualquer método,
    # inclusive sobre folhas marcadas
    status_marcacoes = (execucao_marcacoes or {}).get('status') or {}
    for chave in ('receita', 'despesa'):
        secao = cenario_completo.get(chave) or {}
        projecao, detalhada = pernas[chave]
        projecao, detalhada, com_valor = _aplicar_ajustes_pos_metodo(
            chave, projecao, detalhada, secao.get('config'), secao.get('ajustes') or [],
            simulador, pd, status_marcacoes)
        pernas[chave] = (projecao, detalhada)
        # folha que estava em lacuna e ganhou valor só pelo ajuste é projetada
        for seq in com_valor:
            info = status_marcacoes.get(seq)
            if info and info.get('status') == 'LACUNA':
                info.update(status='PROJETADA', nota='Valor vem do ajuste da perna.')

    projecao_receita, projecao_receita_detalhada = pernas['receita']
    projecao_despesa, projecao_despesa_detalhada = pernas['despesa']

    cenario_total = _calcular_cenario_total(projecao_receita, projecao_despesa)

    # Degradação NUNCA silenciosa (previsao R12): quando um motor caiu para o
    # fallback, a mensagem viaja em attrs['degradacao'] — agregada aqui para
    # qualquer consumidor (padrão `projecao_origem.ao_vivo` da F5.2).
    degradacoes = _degradacoes_das_pernas(pernas)

    # F10.2 (previsao R17): o resultado declara com quanto cada perna treinou
    # (attrs['serie_info'] dos modelos treináveis). Chave aditiva; a versão
    # publicada reconstruída não a tem — consumidores tratam ausência.
    series_info = {}
    for chave, (projecao, _detalhada) in pernas.items():
        info = getattr(projecao, 'attrs', {}).get('serie_info')
        if info:
            series_info[chave] = info

    resumo = {
        'total_receita': projecao_receita['valor_projetado'].sum() if len(projecao_receita) > 0 else 0,
        'total_despesa': projecao_despesa['valor_projetado'].sum() if len(projecao_despesa) > 0 else 0,
        'saldo_final': 0,
    }
    resumo['saldo_final'] = resumo['total_receita'] - abs(resumo['total_despesa'])

    return {
        'simulador': simulador,
        'projecao_receita': projecao_receita,
        'projecao_despesa': projecao_despesa,
        'projecao_receita_detalhada': projecao_receita_detalhada,
        'projecao_despesa_detalhada': projecao_despesa_detalhada,
        'cenario_total': cenario_total,
        'resumo': resumo,
        'degradacoes': degradacoes,
        'series_info': series_info,
        # Status por folha e avisos das marcações (None sem marcação) — a
        # cobertura (`metodo_qualificador_service.cobertura`) os consome.
        'execucao_marcacoes': execucao_marcacoes,
    }


SEM_AJUSTE_POS_METODO = ('MANUAL', 'SEM_PROJECAO')


def _centavos(valor: float) -> float:
    from decimal import ROUND_HALF_UP, Decimal

    return float(Decimal(str(valor)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def _com_aviso(projecao, aviso: str):
    attrs = dict(getattr(projecao, 'attrs', {}) or {})
    avisos = list(attrs.get('avisos') or ([attrs['degradacao']] if attrs.get('degradacao') else []))
    avisos.append(aviso)
    attrs['avisos'] = avisos
    attrs['degradacao'] = '; '.join(avisos)
    projecao.attrs = attrs
    return projecao


def _aplicar_ajustes_pos_metodo(chave: str, projecao, detalhada, config, ajustes: list,
                                simulador, pd, status_marcacoes: dict | None = None):
    """R43 — ajuste da configuração da perna aplicado DEPOIS do método da folha.

    - 'P' = valor × (1 + p/100); 'V' = valor + v; centavos meio para cima;
    - casa pelo MÊS (como o Manual e a referência, que não têm ano): ajustes
      de anos diferentes no mesmo mês → vale o do ano-base, senão o mais
      recente; vale em todo período daquele mês no horizonte;
    - folha projetada por MANUAL ou SEM_PROJECAO não é tocada; linha sem
      rubrica (grupo pendente) também não;
    - folha COM método (linha, marcação ou padrão da perna) e sem linha no
      mês: 'V' cria a linha sobre zero; 'V' rateado em centavos pelos
      períodos do mês, criando os que faltam;
    - ANUAL: soma os 'V' dos 12 meses e aplica a MÉDIA dos 'P' dos 12 meses;
    - resultado negativo fica em ZERO, com aviso (magnitude, R6);
    - o tipo da data de cada perna é preservado (date × Timestamp).
    Devolve `(projecao, detalhada, folhas_com_valor)`.
    """
    from .metodo_qualificador_service import _ratear_em_centavos

    status_marcacoes = status_marcacoes or {}
    if config is None or not ajustes:
        return projecao, detalhada, set()
    modelo_padrao = config.cod_tipo_modelo
    try:
        cfg = json.loads(config.json_configuracao or '{}') or {}
    except (json.JSONDecodeError, TypeError):
        cfg = {}
    quals_padrao = {int(q) for q in (cfg.get('seq_qualificadores') or (
        [cfg['seq_qualificador']] if cfg.get('seq_qualificador') else []))}
    if modelo_padrao in ('REGRESSAO', 'LOA') and not status_marcacoes and (
            detalhada is None or not len(detalhada)
            or 'seq_qualificador' not in detalhada.columns):
        return _com_aviso(projecao, (
            f"Ajustes da {chave} não aplicados: o método {modelo_padrao} não projeta por "
            "rubrica.")), detalhada, set()
    colunas = ['data', 'seq_qualificador', 'valor_projetado', 'cod_metodo']
    if detalhada is None or not len(detalhada) or 'seq_qualificador' not in detalhada.columns:
        det = pd.DataFrame(columns=colunas)
    else:
        det = detalhada.copy().reset_index(drop=True)
    if 'cod_metodo' not in det.columns:
        det['cod_metodo'] = modelo_padrao

    periodicidade = periodo_resolver.normalizar(simulador.cod_periodicidade or 'MENSAL')
    datas = periodo_resolver.serie_de_datas(periodicidade, simulador.ano_base,
                                            simulador.num_periodos or 12)
    usa_timestamp = len(det) > 0 and isinstance(det['data'].iloc[0], pd.Timestamp)

    def _data(d):
        return pd.Timestamp(d) if usa_timestamp else (d.date() if hasattr(d, 'date') else d)

    chave_mes = pd.to_datetime(det['data']) if len(det) else pd.Series([], dtype='datetime64[ns]')

    def _metodo(seq):
        linhas = det[det['seq_qualificador'] == seq]
        if len(linhas):
            return linhas['cod_metodo'].iloc[0]
        info = status_marcacoes.get(seq)
        if info and info.get('cod_metodo'):
            return info['cod_metodo']
        return modelo_padrao if seq in quals_padrao else None

    # um ajuste por (folha, mês): o do ano-base, senão o mais recente
    escolhidos: dict = {}
    for ajuste in ajustes:
        k = (int(ajuste.seq_qualificador), int(ajuste.mes))
        atual = escolhidos.get(k)
        prioridade = (int(ajuste.ano) == simulador.ano_base, int(ajuste.ano))
        if atual is None or prioridade > atual[0]:
            escolhidos[k] = (prioridade, ajuste)
    if periodicidade == periodo_resolver.ANUAL:
        por_folha: dict = {}
        for (seq, _mes), (_p, ajuste) in escolhidos.items():
            alvo = por_folha.setdefault(seq, {'P': 0.0, 'V': 0.0})
            alvo['P' if ajuste.cod_tipo_ajuste == 'P' else 'V'] += float(ajuste.val_ajuste)
        pedidos = [(seq, None, 'P', v['P'] / 12) for seq, v in por_folha.items() if v['P']] + \
                  [(seq, None, 'V', v['V']) for seq, v in por_folha.items() if v['V']]
    else:
        pedidos = [(seq, mes, a.cod_tipo_ajuste, float(a.val_ajuste))
                   for (seq, mes), (_p, a) in escolhidos.items()]

    novas, aplicados, sem_efeito, zerados = [], set(), 0, 0
    for seq, mes, tipo, valor in pedidos:
        sigla = _metodo(seq)
        if sigla is None or sigla in SEM_AJUSTE_POS_METODO:
            sem_efeito += 1
            continue
        datas_mes = [d for d in datas if mes is None or d.month == mes]
        if not datas_mes:
            sem_efeito += 1
            continue
        da_folha = det['seq_qualificador'] == seq
        if tipo == 'P':
            mascara = da_folha & (chave_mes.dt.month == mes if mes is not None else True)
            if not mascara.any():
                sem_efeito += 1
                continue
            det.loc[mascara, 'valor_projetado'] = [
                _centavos(float(v) * (100 + valor) / 100) for v in det.loc[mascara, 'valor_projetado']]
        else:
            partes = _ratear_em_centavos(valor, {i: 1 / len(datas_mes) for i in range(len(datas_mes))})
            modelo_linha = det[da_folha].iloc[0].to_dict() if da_folha.any() else {}
            for i, d in enumerate(datas_mes):
                mascara = da_folha & (chave_mes == pd.Timestamp(d))
                if mascara.any():
                    det.loc[mascara, 'valor_projetado'] = [
                        _centavos(float(v) + partes[i]) for v in det.loc[mascara, 'valor_projetado']]
                else:
                    nova = {k: modelo_linha.get(k) for k in det.columns}
                    nova.update({'data': _data(d), 'seq_qualificador': seq,
                                 'valor_projetado': partes[i], 'cod_metodo': sigla})
                    novas.append(nova)
        aplicados.add(sigla)
    if novas:
        det = pd.concat([det, pd.DataFrame(novas, columns=det.columns)], ignore_index=True)
    negativos = det['valor_projetado'].astype(float) < 0
    if negativos.any():
        zerados = int(negativos.sum())
        det.loc[negativos, 'valor_projetado'] = 0.0
    if not aplicados:
        if sem_efeito:
            projecao = _com_aviso(projecao, f"{sem_efeito} ajuste(s) da {chave} sem efeito: "
                                            "rubrica sem método no cenário ou mês fora do horizonte.")
        return projecao, detalhada, set()
    total = (det.groupby('data', as_index=False)['valor_projetado'].sum()
             .sort_values('data').reset_index(drop=True))
    total.attrs = dict(getattr(projecao, 'attrs', {}) or {})
    # D4: ajustes antes gravados sem efeito passam a valer — o fato é declarado
    total = _com_aviso(total, f"Ajustes da {chave} aplicados sobre o método "
                              f"{', '.join(sorted(aplicados))}.")
    if sem_efeito:
        total = _com_aviso(total, f"{sem_efeito} ajuste(s) da {chave} sem efeito: rubrica sem "
                                  "método no cenário ou mês fora do horizonte.")
    if zerados:
        total = _com_aviso(total, f"Ajustes da {chave} levariam {zerados} valor(es) abaixo de "
                                  "zero: ficaram em zero.")
    soma = det.groupby('seq_qualificador')['valor_projetado'].sum()
    com_valor = {int(s) for s, v in soma.items() if pd.notna(s) and float(v) > 0}
    return total, det, com_valor


def _degradacoes_das_pernas(pernas: dict) -> list[dict]:
    """Degradação NUNCA silenciosa (R12): um aviso por linha (R42 — os
    textos da queda têm `;` interno, a lista vem em `attrs['avisos']`)."""
    degradacoes = []
    for chave, (projecao, _detalhada) in pernas.items():
        attrs = getattr(projecao, 'attrs', {})
        for mensagem in attrs.get('avisos') or ([attrs['degradacao']] if attrs.get('degradacao') else []):
            degradacoes.append({'perna': chave, 'mensagem': mensagem})
    return degradacoes


def _executar_cenario_manual(ajustes: list, ano_base: int, num_periodos: int,
                             periodicidade: str = 'MENSAL') -> 'pd.DataFrame':  # noqa: F821 - import tardio de pandas, anotação-string
    """Cenário manual a partir dos ajustes — uma função para as DUAS pernas.

    Antes havia `_receita` e `_despesa`, 69 e 67 linhas, diferindo em UMA linha
    funcional: a de despesa aplicava `abs()`. Com o R6 (todo motor devolve
    magnitude) o `abs()` vale para as duas, e a cópia deixou de ter razão.
    """
    import pandas as pd

    from . import modelos_economicos_service as modelos

    # Criar lista de todos os meses e qualificadores
    records = []
    
    # Agrupar ajustes por (mes, qualificador)
    ajustes_map = {}
    qualificadores = set()
    
    for ajuste in ajustes:
        ajustes_map[(ajuste.mes, ajuste.seq_qualificador)] = {
            'tipo': ajuste.cod_tipo_ajuste,
            'valor': float(ajuste.val_ajuste)
        }
        qualificadores.add(ajuste.seq_qualificador)
        
    # Buscar dados históricos do ano anterior para base de cálculo de porcentagem
    ano_ref = ano_base - 1
    data_inicio_ref = date(ano_ref, 1, 1)
    data_fim_ref = date(ano_ref, 12, 31)
    valores_ref = {} # (seq, mes) -> valor
    
    if qualificadores:
        # Otimização: buscar dados apenas se houver ajustes percentuais?
        # Por simplicidade, buscamos para todos os qualificadores envolvidos
        for seq in qualificadores:
            df_hist = modelos.obter_dados_historicos(seq, data_inicio_ref, data_fim_ref)
            for _, row in df_hist.iterrows():
                valores_ref[(seq, row['data'].month)] = row['valor']
    
    # F6.3 (R9): as datas vêm do resolver, na granularidade da periodicidade.
    # Antes eram sempre `relativedelta(months=i)`, então 52 "semanas" viravam
    # 52 meses. O ajuste continua indexado pelo MÊS da data — é o grão em que o
    # usuário preenche a tela.
    datas = periodo_resolver.serie_de_datas(periodicidade, ano_base, num_periodos)

    # R15 (L8): o ajuste é MENSAL; em quinzenal/semanal o mês tem 2/4-5
    # períodos e emitir o valor cheio em cada um multiplicava o mês
    # (R$ 120 mil viravam R$ 240–600 mil). O valor do mês é RATEADO pela
    # quota de períodos que o mês tem NESTA série — MENSAL/ANUAL têm quota 1,
    # mecanismo único e inerte onde já estava certo.
    from collections import Counter
    periodos_no_mes = Counter((d.year, d.month) for d in datas)

    for i, data_mes in enumerate(datas):
        mes = data_mes.month
        quota = periodos_no_mes[(data_mes.year, data_mes.month)] or 1

        for seq_qualificador in qualificadores:
            ajuste = ajustes_map.get((mes, seq_qualificador))
            
            if not ajuste:
                valor_projetado = 0
            else:
                tipo = ajuste['tipo']
                val_ajuste = ajuste['valor']
                
                if tipo == 'V':
                    # Valor fixo MENSAL rateado pelos períodos do mês
                    valor_projetado = val_ajuste / quota
                else:
                    # Porcentagem sobre o total MENSAL do ano anterior, rateada
                    valor_ref = valores_ref.get((seq_qualificador, mes), 0)
                    valor_projetado = valor_ref * (1 + val_ajuste / 100) / quota
            
            records.append({
                'data': data_mes,
                'seq_qualificador': seq_qualificador,
                'valor_projetado': abs(valor_projetado)
            })
            
    if not records:
        return pd.DataFrame(columns=['data', 'seq_qualificador', 'valor_projetado'])
        
    return pd.DataFrame(records)


def _calcular_cenario_total(projecao_receita: 'pd.DataFrame', projecao_despesa: 'pd.DataFrame') -> 'pd.DataFrame':  # noqa: F821 - import tardio de pandas, anotação-string
    """Combina projeções de receita e despesa em um cenário total."""
    import pandas as pd
    
    # Agregar por data se houver detalhamento por qualificador
    if 'seq_qualificador' in projecao_receita.columns:
        df_receita = projecao_receita.groupby('data')['valor_projetado'].sum().reset_index()
    else:
        df_receita = projecao_receita.copy() if len(projecao_receita) > 0 else pd.DataFrame({'data': [], 'valor_projetado': []})
        
    if 'seq_qualificador' in projecao_despesa.columns:
        df_despesa = projecao_despesa.groupby('data')['valor_projetado'].sum().reset_index()
    else:
        df_despesa = projecao_despesa.copy() if len(projecao_despesa) > 0 else pd.DataFrame({'data': [], 'valor_projetado': []})
    
    # Renomear colunas
    df_receita = df_receita.rename(columns={'valor_projetado': 'receita'})
    df_despesa = df_despesa.rename(columns={'valor_projetado': 'despesa'})
    
    # Merge
    if len(df_receita) == 0 and len(df_despesa) == 0:
        return pd.DataFrame(columns=['data', 'receita', 'despesa', 'saldo'])
        
    # pernas com tipos de data diferentes (date × Timestamp — uma perna
    # ajustada/combinada e a outra não) não casam no merge: iguala só quando
    # divergem, para não mudar a forma do caso comum
    if len(df_receita) and len(df_despesa) and \
            (df_receita['data'].dtype != df_despesa['data'].dtype):
        df_receita = df_receita.assign(data=pd.to_datetime(df_receita['data']))
        df_despesa = df_despesa.assign(data=pd.to_datetime(df_despesa['data']))
    cenario_total = pd.merge(df_receita, df_despesa, on='data', how='outer').fillna(0)
    
    # Calcular saldo
    cenario_total['saldo'] = cenario_total['receita'] - cenario_total['despesa']
    
    return cenario_total.sort_values('data')
