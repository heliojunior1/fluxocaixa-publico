"""Service para o histórico de projeções (versões salvas)."""
import json
from datetime import date

import pandas as pd
from sqlalchemy import func

from ..auth.contexto import cod_pessoa_atual
from ..models import Movimento, ProjecaoValor, ProjecaoVersao, SimuladorCenario, db
from ..repositories import projecao_versao_repository as repo

# ⚠️ Import do MÓDULO, não dos nomes: `from ... import executar_simulacao`
# congela a função no momento do import, e um teste que faz stub no simulador
# ANTES deste módulo ser importado deixava o stub grudado para o resto da
# suíte (ordem de coleta virava resultado de teste).
from . import periodo_resolver, simulador_cenario_service
from .simulador_cenario_service import obter_simulador_completo
from ..utils import relogio


def _tipo_lancamento_para_projecao() -> dict:
    """Mapa cod_tipo_lancamento → cod_tipo de `fluxo_projecao_valor` ('C'/'D').

    Resolvido em runtime pela DESCRIÇÃO (`dominio_lancamento`), nunca pelo
    código: o antigo `{1: 'R', 2: 'D'}` presumia a ordem do seed, que é
    incidental, e ia quebrar em silêncio na F6.1b — chave inexistente vira
    `None`, o laço faz `continue` e TODOS os realizados iriam a zero sem erro.
    Funciona com os inteiros de hoje e com 'C'/'D' depois, sem nova edição.
    """
    from .dominio_lancamento import TIPO_ENTRADA, TIPO_SAIDA, resolver_tipo

    return {
        resolver_tipo(TIPO_ENTRADA).cod_tipo_lancamento: 'C',
        resolver_tipo(TIPO_SAIDA).cod_tipo_lancamento: 'D',
    }


def _periodicidade_do_cenario(simulador) -> str:
    """Periodicidade do cenário, normalizada. Sem cenário, MENSAL."""
    return periodo_resolver.normalizar(
        getattr(simulador, 'cod_periodicidade', None) or periodo_resolver.MENSAL)


MSG_SEM_METADADOS = ("A versão não tem metadados de interpretação (ano-base e periodicidade "
                     "do cálculo).")
MSG_JA_PUBLICADA = "A versão já está publicada."
MSG_VERSAO_NAO_ENCONTRADA = "Versão do cenário de previsão não encontrada."


def interpretavel(versao) -> bool:
    """A versão tem os metadados do CÁLCULO (previsao R37)?"""
    return versao.num_ano_base is not None and bool(versao.cod_periodicidade)


def _periodicidade_da_versao(versao) -> str:
    """Periodicidade DO CÁLCULO da versão (previsao R37) — o par (ano,
    período) só tem sentido junto dela, e o cenário pode ter mudado depois.
    Sem metadados a versão não é lida."""
    from .validacao import RegraNegocioError

    if not interpretavel(versao):
        raise RegraNegocioError(MSG_SEM_METADADOS)
    return periodo_resolver.normalizar(versao.cod_periodicidade)


def aviso_sem_metadados(versao, cenario=None, onde: str = "do DFC") -> str:
    """Aviso de versão publicada omitida por falta de metadados (R37)."""
    do_cenario = f' do cenário "{cenario.nom_cenario}"' if cenario is not None else ""
    return (f'Versão sem metadados de interpretação: "{versao.nom_versao}"{do_cenario} ficou fora '
            f"{onde} (o cálculo não registrou o ano-base e a periodicidade).")


def ultima_publicada_interpretavel(seq_simulador_cenario: int):
    """`(versão, omitidas)`: a publicada mais recente PELA PUBLICAÇÃO que tem
    metadados, e as mais recentes que ela puladas por não ter (R37)."""
    omitidas = []
    for versao in repo.publicadas_mais_recentes_primeiro(seq_simulador_cenario):
        if interpretavel(versao):
            return versao, omitidas
        omitidas.append(versao)
    return None, omitidas


# ==================== Salvar nova versão ====================

def _cobertura_do_resultado(simulador, resultado: dict) -> dict:
    """Resumo de cobertura (RN11/RN12) gravado no `json_resumo` da versão."""
    from .metodo_qualificador_service import cobertura, resumo_cobertura

    if simulador is None or getattr(simulador, 'seq_simulador_cenario', None) is None:
        return {'lacunas': 0, 'rubricas_sem_projecao': []}
    return resumo_cobertura(cobertura(simulador, resultado))


MIN_JUSTIFICATIVA = 20
MAX_JUSTIFICATIVA = 1000
MSG_JUSTIFICATIVA_CURTA = ("A justificativa da publicação deve ter pelo menos 20 caracteres e dizer por que "
                           "as lacunas foram aceitas.")
MSG_JUSTIFICATIVA_LONGA = "A justificativa da publicação deve ter no máximo 1000 caracteres."
MSG_JUSTIFICATIVA_CONTROLE = "A justificativa da publicação não pode ter caractere de controle."
MSG_JUSTIFICATIVA_E_MOTIVO = ("O motivo do rascunho não substitui a justificativa da publicação: diga por que "
                              "as lacunas foram aceitas.")


def _rubricas_a_confirmar(resumo: dict) -> list[str]:
    """TODAS as rubricas aceitas (o registro guarda a lista inteira; o
    corte é só na exibição — `_lista_curta`)."""
    return (list(resumo.get('rubricas_sem_projecao') or [])
            + list(resumo.get('rubricas_distribuicao_pendente') or []))


def _lista_curta(rubricas: list[str], limite: int = 8) -> str:
    if not rubricas:
        return ""
    texto = ', '.join(rubricas[:limite])
    if len(rubricas) > limite:
        texto += f" e mais {len(rubricas) - limite}"
    return f" ({texto})"


def _comparavel(texto: str) -> str:
    return ' '.join(texto.split()).casefold()


def _exigir_justificativa(resumo: dict, justificativa: str | None, dsc_motivo: str | None,
                          user_id: int | None, agora=None) -> dict | None:
    """RN12/R32 e previsao R38: lacuna e distribuição pendente não são zero.
    Publicar com elas exige uma JUSTIFICATIVA escrita (não basta confirmar),
    gravada com quem, quando e o que foi aceito. Sem lacuna, nada a registrar."""
    import unicodedata

    from .validacao import RegraNegocioError

    lacunas = int(resumo.get('lacunas') or 0)
    pendentes = int(resumo.get('distribuicoes_pendentes') or 0)
    if not lacunas and not pendentes:
        return None
    rubricas = _rubricas_a_confirmar(resumo)
    # o navegador envia a quebra de linha como \r\n e a conta como 1 no maxlength
    texto = (justificativa or '').replace('\r\n', '\n').replace('\r', '\n').strip()
    if not texto:
        lista = _lista_curta(rubricas)
        raise RegraNegocioError(
            f"A versão tem {lacunas} rubrica(s) com lacuna e {pendentes} com distribuição pendente{lista}. "
            "Resolva no cenário ou publique com uma justificativa específica para as lacunas aceitas.")
    if len(texto) < MIN_JUSTIFICATIVA:
        raise RegraNegocioError(MSG_JUSTIFICATIVA_CURTA)
    if len(texto) > MAX_JUSTIFICATIVA:
        raise RegraNegocioError(MSG_JUSTIFICATIVA_LONGA)
    if any(unicodedata.category(c) in ('Cc', 'Cf') and c not in '\n\t' for c in texto):
        raise RegraNegocioError(MSG_JUSTIFICATIVA_CONTROLE)
    if dsc_motivo and _comparavel(texto) == _comparavel(dsc_motivo):
        raise RegraNegocioError(MSG_JUSTIFICATIVA_E_MOTIVO)
    return {
        'justificativa': texto,
        'cod_pessoa': user_id or cod_pessoa_atual(),
        'data': (agora or relogio.agora()).isoformat(timespec='seconds'),
        'lacunas': lacunas,
        'pendentes': pendentes,
        'rubricas_aceitas': rubricas,
    }


def ressalva_da_versao(versao) -> dict | None:
    """Registro da publicação com ressalva (R38) gravado na versão, ou `None`."""
    try:
        publicacao = json.loads(versao.json_resumo or '{}').get('publicacao')
    except (json.JSONDecodeError, TypeError, AttributeError):
        return None
    return publicacao if isinstance(publicacao, dict) else None


def aviso_ressalva(versao) -> str | None:
    """Aviso da versão publicada com ressalva (R38), para o DFC e relatórios."""
    publicacao = ressalva_da_versao(versao)
    if publicacao is None:
        return None
    lista = _lista_curta(list(publicacao.get('rubricas_aceitas') or []))
    return (f'Versão "{versao.nom_versao}" publicada com ressalva: {publicacao.get("lacunas", 0)} rubrica(s) '
            f'com lacuna e {publicacao.get("pendentes", 0)} com distribuição pendente aceitas{lista}. '
            f'Justificativa: {publicacao.get("justificativa", "")}')


def salvar_projecao_como_versao(
    seq_simulador_cenario: int,
    nom_versao: str,
    dsc_motivo: str | None = None,
    user_id: int | None = None,
    publicar: bool = False,
    justificativa: str | None = None,
) -> ProjecaoVersao:
    """Executa a simulação atual do cenário e persiste como uma versão.

    Cria header em fluxo_projecao_versao + linhas em fluxo_projecao_valor numa
    única transação. Se algo falhar, faz rollback. A cobertura da execução
    (lacunas) vai para o `json_resumo`; publicar com lacuna exige
    justificativa escrita (RN12, previsao R38). Versão publicada de cenário SETORIAL nasce como
    proposta ENVIADA (RN26).
    """
    if not nom_versao or not nom_versao.strip():
        raise ValueError("nom_versao é obrigatório")

    from .simulador_cenario_service import cenario_ativo

    cenario_ativo(seq_simulador_cenario)  # R37: inativo é somente leitura (antes do cálculo)
    resultado = simulador_cenario_service.executar_simulacao(seq_simulador_cenario)
    if resultado is None:
        raise ValueError(f"Simulação não pôde ser executada para cenário {seq_simulador_cenario}")

    cenario_completo = obter_simulador_completo(seq_simulador_cenario)
    simulador = cenario_completo.get('simulador')
    periodicidade = _periodicidade_do_cenario(simulador)
    json_inputs = _serializar_inputs(cenario_completo)
    cobertura = _cobertura_do_resultado(simulador, resultado)
    # R39: a série que alimentou o cálculo, com a MESMA versão do De/Para
    from .serie_congelada_service import gravar_serie, montar_serie

    linhas_serie, marcador_serie = montar_serie(simulador, resultado.get('versao_de_para'))
    json_resumo = json.dumps({
        'total_receita': float(resultado['resumo']['total_receita'] or 0),
        'total_despesa': float(resultado['resumo']['total_despesa'] or 0),
        'saldo_final': float(resultado['resumo']['saldo_final'] or 0),
        **cobertura,
        # R33: a versão do De/Para que montou as séries — mudar uma
        # correspondência depois não muda a explicação deste número.
        'versao_de_para': resultado.get('versao_de_para'),
        **({'serie': marcador_serie} if marcador_serie else {}),
        # R42: o recuo dos modelos viaja com a versão — a versão reconstruída
        # mostra o mesmo aviso que a execução ao vivo
        'degradacoes': list(resultado.get('degradacoes') or []),
        'avisos_marcacoes': list((resultado.get('execucao_marcacoes') or {}).get('avisos') or []),
        # R47: o cronograma lido pela programação de desembolso (ano, instante
        # e, por marcação, configuração e doze totais com o fator)
        **({'programacao': (resultado.get('execucao_marcacoes') or {})['programacao']}
           if (resultado.get('execucao_marcacoes') or {}).get('programacao') else {}),
    })

    try:
        versao = ProjecaoVersao(
            seq_simulador_cenario=seq_simulador_cenario,
            nom_versao=nom_versao.strip(),
            dsc_motivo=(dsc_motivo or '').strip() or None,
            dat_versao=relogio.agora(),
            cod_pessoa=user_id or cod_pessoa_atual(),
            ind_publicado='N',
            json_inputs=json_inputs,
            json_resumo=json_resumo,
            # R37: o par (ano, período) dos valores é interpretado com ESTES,
            # os do cálculo — não com os do cenário, que podem mudar depois
            num_ano_base=getattr(simulador, 'ano_base', None),
            cod_periodicidade=periodicidade,
        )
        repo.create_versao(versao)

        valores = _montar_linhas_valor(versao.seq_projecao_versao, resultado,
                                       periodicidade)
        repo.bulk_insert_valores(valores)
        gravar_serie(versao.seq_projecao_versao, linhas_serie)
        if publicar:  # o MESMO caminho do publicar (coerência, ressalva e marca)
            _marcar_publicada(versao, user_id, justificativa)

        repo.commit()
        return versao
    except Exception:
        repo.rollback()
        raise


def _situacao_ao_publicar(simulador) -> str | None:
    from .setor_previsao_service import situacao_inicial_da_versao

    if simulador is None or not hasattr(simulador, 'seq_setor_previsao'):
        return None
    return situacao_inicial_da_versao(simulador)


def _marcacoes_e_formulas(simulador) -> dict:
    """Congela no `json_inputs` o que produziu o número: marcações por
    qualificador e fórmulas próprias do cenário (auditoria — RN19/RN18)."""
    from ..models import CenarioExpressao, CenarioTecnica

    seq = getattr(simulador, 'seq_simulador_cenario', None)
    if seq is None:
        return {'marcacoes': [], 'formulas_proprias': []}
    return {
        'marcacoes': [
            {'seq_qualificador': m.seq_qualificador,
             'num_qualificador': m.qualificador.num_qualificador if m.qualificador else None,
             'cod_metodo': m.cod_metodo,
             'json_configuracao': m.json_configuracao}
            for m in CenarioTecnica.query.filter_by(seq_simulador_cenario=seq).all()],
        'formulas_proprias': [
            {'seq_qualificador': f.seq_qualificador,
             'expressao': f.dsc_formula_expressao}
            for f in CenarioExpressao.query.filter_by(seq_simulador_cenario=seq).all()],
    }


def _serializar_inputs(cenario_completo: dict | None) -> str:
    """Serializa config + ajustes do cenário para auditoria (json_inputs)."""
    if not cenario_completo:
        return json.dumps({})

    def _config(secao):
        cfg = secao.get('config') if secao else None
        if not cfg:
            return None
        return {
            'cod_tipo_modelo': cfg.cod_tipo_modelo,
            'cod_tipo_lancamento': cfg.cod_tipo_lancamento,
            'json_configuracao': cfg.json_configuracao,
        }

    def _ajustes(secao):
        return [
            {
                'seq_qualificador': a.seq_qualificador,
                'ano': a.ano,
                'mes': a.mes,
                'cod_tipo_ajuste': a.cod_tipo_ajuste,
                'val_ajuste': float(a.val_ajuste) if a.val_ajuste else 0,
            }
            for a in (secao.get('ajustes') or [])
        ]

    simulador = cenario_completo.get('simulador')
    return json.dumps({
        'simulador': {
            'nom_cenario': simulador.nom_cenario if simulador else None,
            'ano_base': simulador.ano_base if simulador else None,
            'num_periodos': simulador.num_periodos if simulador else None,
            'cod_periodicidade': getattr(simulador, 'cod_periodicidade', None),
            'cod_metodo_base': getattr(simulador, 'cod_metodo_base', None),
            'json_config_base': getattr(simulador, 'json_config_base', None),
        },
        'receita': {
            'config': _config(cenario_completo.get('receita')),
            'ajustes': _ajustes(cenario_completo.get('receita') or {}),
        },
        'despesa': {
            'config': _config(cenario_completo.get('despesa')),
            'ajustes': _ajustes(cenario_completo.get('despesa') or {}),
        },
        **_marcacoes_e_formulas(simulador),
    }, default=str)


def _montar_linhas_valor(seq_versao: int, resultado: dict,
                         periodicidade: str = 'MENSAL') -> list[dict]:
    """Constrói lista de dicts para bulk_insert em fluxo_projecao_valor.

    Prefere o DataFrame `_detalhada` (com seq_qualificador). Se não houver
    (modelos agregados como ARIMA/HOLT_WINTERS), persiste com
    seq_qualificador NULL — o total ainda é consultável.
    """
    linhas: list[dict] = []

    receita_df = resultado.get('projecao_receita_detalhada')
    if receita_df is None or len(receita_df) == 0:
        receita_df = resultado.get('projecao_receita')
    linhas.extend(_df_para_linhas(receita_df, seq_versao, 'C', periodicidade))

    despesa_df = resultado.get('projecao_despesa_detalhada')
    if despesa_df is None or len(despesa_df) == 0:
        despesa_df = resultado.get('projecao_despesa')
    linhas.extend(_df_para_linhas(despesa_df, seq_versao, 'D', periodicidade))

    return linhas


def _df_para_linhas(df, seq_versao: int, cod_tipo: str,
                    periodicidade: str = 'MENSAL') -> list[dict]:
    if df is None or len(df) == 0:
        return []
    out: list[dict] = []
    for _, row in df.iterrows():
        data = row.get('data')
        if pd.isna(data):
            continue
        # F6.3: o par (ano, período) vem do resolver. Para SEMANAL o ano é o
        # ano ISO — 29/12/2025 grava sob 2026, não 2025.
        ano, num_periodo = periodo_resolver.resolver(
            data.date() if hasattr(data, 'date') else data, periodicidade)
        seq_q = row.get('seq_qualificador') if 'seq_qualificador' in df.columns else None
        if pd.isna(seq_q):
            seq_q = None
        elif seq_q is not None:
            seq_q = int(seq_q)
        valor = row.get('valor_projetado', 0)
        if pd.isna(valor):
            valor = 0
        linha = {
            'seq_projecao_versao': seq_versao,
            'seq_qualificador': seq_q,
            'cod_tipo': cod_tipo,
            'ano': ano,
            'num_periodo': num_periodo,
            'val_projetado': float(valor),
        }
        # Rastro do número (RN14): método e nó de cálculo, quando a execução
        # os declara. Ausentes (versões antigas, stubs) ficam nulos.
        metodo = row.get('cod_metodo') if 'cod_metodo' in df.columns else None
        if metodo is not None and not pd.isna(metodo):
            linha['cod_metodo'] = str(metodo)
        calculo = (row.get('seq_qualificador_calculo')
                   if 'seq_qualificador_calculo' in df.columns else None)
        if calculo is not None and not pd.isna(calculo):
            linha['seq_qualificador_calculo'] = int(calculo)
        # R32: valor do grupo com distribuição pendente (linha sem rubrica)
        grupo = (row.get('seq_correspondencia_rubrica')
                 if 'seq_correspondencia_rubrica' in df.columns else None)
        if grupo is not None and not pd.isna(grupo):
            linha['seq_correspondencia_rubrica'] = int(grupo)
        out.append(linha)
    return out


# ==================== Listagem / leitura ====================

FAIXA_PUBLICADA = ('O DFC projetado lê a versão "{nome}", publicada em {data}. O que você editar '
                   'aqui só chega ao DFC quando uma nova versão for publicada (Histórico).')
FAIXA_AO_VIVO = ('Este cenário não tem versão publicada: o DFC projetado calcula os valores ao '
                 'vivo e mostra o aviso "previsão não publicada". Salve um rascunho e publique '
                 'uma versão (Histórico) para fixar os números.')
FAIXA_INATIVO = "Cenário inativo: o DFC projetado não lê este cenário."
FAIXA_SEM_METADADOS = ('As versões publicadas deste cenário não têm metadados de interpretação: o '
                       'DFC projetado calcula os valores ao vivo. Publique uma nova versão '
                       '(Histórico) para fixar os números.')
TEXTO_TOPO_VERSOES = ("Rascunho pode ser apagado; versão publicada é imutável e não pode ser "
                      "apagada. O DFC projetado lê sempre a última publicada (pela data de "
                      "publicação).")


def _leitura_do_dfc(seq_simulador_cenario: int) -> tuple:
    """(simulador, versão lida, omitidas) — a mesma regra do DFC
    (`ultima_publicada_interpretavel`); cenário inativo não é lido."""
    simulador = db.session.get(SimuladorCenario, seq_simulador_cenario)
    if simulador is None or simulador.ind_status != 'A':
        return simulador, None, []
    versao, omitidas = ultima_publicada_interpretavel(seq_simulador_cenario)
    return simulador, versao, omitidas


def versao_lida_pelo_dfc(seq_simulador_cenario: int):
    """R50: a versão que o DFC projetado lê (None se nenhuma)."""
    return _leitura_do_dfc(seq_simulador_cenario)[1]


def faixa_versao_dfc(seq_simulador_cenario: int) -> dict | None:
    """R50: estado da faixa do topo das telas do cenário."""
    simulador, versao, omitidas = _leitura_do_dfc(seq_simulador_cenario)
    if simulador is None:
        return None
    if simulador.ind_status != 'A':
        return {'estado': 'INATIVO', 'texto': FAIXA_INATIVO}
    if versao is None:
        # publicadas só sem metadados: o DFC calcula ao vivo, mas há publicada
        texto = FAIXA_SEM_METADADOS if omitidas else FAIXA_AO_VIVO
        return {'estado': 'AO_VIVO', 'titulo': 'Previsão não publicada', 'texto': texto,
                'versao': None, 'versao_lida': None}
    data = (versao.dat_publicacao.strftime('%d/%m/%Y %H:%M') if versao.dat_publicacao
            else 'data não registrada')
    return {'estado': 'PUBLICADA', 'versao': versao.seq_projecao_versao, 'versao_lida': versao,
            'texto': FAIXA_PUBLICADA.format(nome=versao.nom_versao, data=data)}


def _nome_pessoa(cod_pessoa) -> str:
    from ..models import Usuario

    if isinstance(cod_pessoa, str) and cod_pessoa.isdigit():
        cod_pessoa = int(cod_pessoa)
    valido = isinstance(cod_pessoa, int) and not isinstance(cod_pessoa, bool)
    usuario = db.session.get(Usuario, cod_pessoa) if valido else None
    return (usuario.nom_completo or usuario.nom_usuario) if usuario else str(cod_pessoa or '-')


def texto_da_ressalva(publicacao: dict | None) -> str | None:
    """"Publicada com ressalva (N lacunas, M pendentes) por {pessoa} em {data}: {justificativa}"."""
    if not isinstance(publicacao, dict) or not publicacao:
        return None   # registro fora do formato não derruba a tela
    from datetime import datetime

    try:
        data = datetime.fromisoformat(str(publicacao.get('data') or '')).strftime('%d/%m/%Y %H:%M')
    except ValueError:   # str() acima garante texto
        data = str(publicacao.get('data') or '-')
    resumo = (f"{publicacao.get('lacunas', 0)} rubrica(s) com lacuna, "
              f"{publicacao.get('pendentes', 0)} com distribuição pendente")
    return (f"Publicada com ressalva ({resumo}) por {_nome_pessoa(publicacao.get('cod_pessoa'))} "
            f"em {data}: {publicacao.get('justificativa', '')}")


def list_versoes(seq_simulador_cenario: int, lida=...) -> list[dict]:
    """Lista versões com resumo expandido para a tela de histórico. `lida`
    (R50) pode vir da rota, que já a calculou para a faixa."""
    versoes = repo.list_versoes_by_simulador(seq_simulador_cenario)
    if lida is ...:
        lida = versao_lida_pelo_dfc(seq_simulador_cenario)
    out = []
    for v in versoes:
        resumo = {}
        if v.json_resumo:
            try:
                resumo = json.loads(v.json_resumo)
            except (json.JSONDecodeError, TypeError):
                resumo = {}
        out.append({
            'seq_projecao_versao': v.seq_projecao_versao,
            'nom_versao': v.nom_versao,
            'dsc_motivo': v.dsc_motivo,
            'dat_versao': v.dat_versao,
            'ind_publicado': v.ind_publicado,
            'cod_pessoa': v.cod_pessoa,
            'total_receita': resumo.get('total_receita', 0),
            'total_despesa': resumo.get('total_despesa', 0),
            'saldo_final': resumo.get('saldo_final', 0),
            # RN12: lacunas registradas na versão (0 em versões antigas)
            'lacunas': int(resumo.get('lacunas') or 0),
            'pendentes': int(resumo.get('distribuicoes_pendentes') or 0),
            'rubricas_sem_projecao': resumo.get('rubricas_sem_projecao', []),
            # R38: publicada com ressalva (justificativa gravada) — R37: sem metadados
            'ressalva': resumo.get('publicacao'),
            'ressalva_texto': texto_da_ressalva(resumo.get('publicacao')),
            'dat_publicacao': v.dat_publicacao,
            'lida_pelo_dfc': lida is not None and lida.seq_projecao_versao == v.seq_projecao_versao,
            'sem_metadados': not interpretavel(v),
            'cod_situacao_proposta': v.cod_situacao_proposta,
            'dsc_motivo_devolucao': v.dsc_motivo_devolucao,
        })
    return out


def get_versao_detalhe(seq_projecao_versao: int) -> dict | None:
    versao = repo.get_versao_by_id(seq_projecao_versao)
    if versao is None:
        return None
    valores = repo.get_valores_by_versao(seq_projecao_versao)
    resumo = {}
    if versao.json_resumo:
        try:
            resumo = json.loads(versao.json_resumo)
        except (json.JSONDecodeError, TypeError):
            resumo = {}

    periodicidade = _periodicidade_da_versao(versao)
    receita_linhas = []
    despesa_linhas = []
    por_rubrica: dict = {}
    for v in valores:
        if v.seq_qualificador is not None:   # R50: método e nó por rubrica
            chave = (v.cod_tipo, v.seq_qualificador)
            linha = por_rubrica.setdefault(chave, {
                'perna': 'Receita' if v.cod_tipo == 'C' else 'Despesa',
                'num_qualificador': v.qualificador.num_qualificador if v.qualificador else str(v.seq_qualificador),
                'dsc_qualificador': v.qualificador.dsc_qualificador if v.qualificador else '',
                'metodos': set(), 'nos': set(), 'total': 0.0})
            if v.cod_metodo:
                linha['metodos'].add(v.cod_metodo)
            if v.seq_qualificador_calculo:
                linha['nos'].add(v.seq_qualificador_calculo)
            linha['total'] += float(v.val_projetado or 0)
        item = {
            'seq_qualificador': v.seq_qualificador,
            'qualificador_desc': v.qualificador.dsc_qualificador if v.qualificador else None,
            'ano': v.ano,
            'num_periodo': v.num_periodo,
            # `mes` é DERIVADO (F6.3), não lido: a coluna não existe mais.
            'mes': periodo_resolver.mes_do_periodo(periodicidade, v.ano, v.num_periodo),
            'rotulo_periodo': periodo_resolver.rotulo_periodo(
                periodicidade, v.ano, v.num_periodo),
            'val_projetado': float(v.val_projetado or 0),
            'val_realizado': float(v.val_realizado) if v.val_realizado is not None else None,
        }
        if v.cod_tipo == 'C':
            receita_linhas.append(item)
        else:
            despesa_linhas.append(item)

    return {
        'versao': versao,
        'resumo': resumo,
        'receita': receita_linhas,
        'despesa': despesa_linhas,
        'insumos': _insumos(versao, resumo, por_rubrica),
    }


def _insumos(versao, resumo: dict, por_rubrica: dict) -> dict:
    """R50: o que foi gravado com a versão — De/Para, corte da série,
    publicação, ressalva, avisos, método e nó por rubrica e o JSON de insumos."""
    from ..models import Qualificador

    seqs_nos = {seq for linha in por_rubrica.values() for seq in linha['nos']}
    nos = {q.seq_qualificador: q.num_qualificador for q in
           Qualificador.query.filter(Qualificador.seq_qualificador.in_(seqs_nos))} if seqs_nos else {}
    rubricas = []
    for linha in sorted(por_rubrica.values(), key=lambda x: (x['perna'], x['num_qualificador'])):
        rubricas.append({**linha, 'metodos': ', '.join(sorted(linha['metodos'])) or '-',
                         'nos': ', '.join(sorted(nos.get(s, str(s)) for s in linha['nos'])),
                         'total': round(linha['total'], 2)})
    def _lista(valor) -> list:
        return valor if isinstance(valor, list) else []

    avisos = [d.get('mensagem') if isinstance(d, dict) else d for d in _lista(resumo.get('degradacoes'))]
    avisos += _lista(resumo.get('avisos_marcacoes'))
    avisos = [a for a in avisos if isinstance(a, str)]
    try:
        entradas = json.dumps(json.loads(versao.json_inputs or '{}'), ensure_ascii=False, indent=2)
    except (TypeError, ValueError):
        entradas = versao.json_inputs or ''
    return {
        'versao_de_para': resumo.get('versao_de_para'),
        'corte': (resumo.get('serie') or {}).get('corte') if isinstance(resumo.get('serie'), dict) else None,
        'publicada_em': versao.dat_publicacao,
        'publicada_por': _nome_pessoa(versao.cod_pessoa_publicacao) if versao.dat_publicacao else None,
        'ressalva': texto_da_ressalva(resumo.get('publicacao')),
        'avisos': [a for a in avisos if a],
        'rubricas': rubricas,
        'json_inputs': entradas,
    }


def comparar_versoes(seq_versao_a: int, seq_versao_b: int) -> dict | None:
    versao_a = repo.get_versao_by_id(seq_versao_a)
    versao_b = repo.get_versao_by_id(seq_versao_b)
    if versao_a is None or versao_b is None:
        return None
    # RN22: versões de cenários DIFERENTES são comparáveis (origem × cópia,
    # otimista × pessimista) — desde que o par (ano, período) signifique a
    # mesma coisa nas duas, isto é, mesma periodicidade DO CÁLCULO (R37).
    if _periodicidade_da_versao(versao_a) != _periodicidade_da_versao(versao_b):
        raise ValueError("Versões com periodicidades diferentes não são comparáveis")

    linhas = repo.get_comparativo(seq_versao_a, seq_versao_b)

    # Enriquecer com descrição do qualificador (consulta única em batch).
    seq_quals = {l['seq_qualificador'] for l in linhas if l['seq_qualificador']}
    desc_map = {}
    if seq_quals:
        from ..models import Qualificador
        for q in Qualificador.query.filter(Qualificador.seq_qualificador.in_(seq_quals)).all():
            desc_map[q.seq_qualificador] = q.dsc_qualificador

    periodicidade = _periodicidade_da_versao(versao_a)
    for l in linhas:
        l['qualificador_desc'] = desc_map.get(l['seq_qualificador'])
        l['mes'] = periodo_resolver.mes_do_periodo(
            periodicidade, l['ano'], l['num_periodo'])
        l['rotulo_periodo'] = periodo_resolver.rotulo_periodo(
            periodicidade, l['ano'], l['num_periodo'])

    total_a = sum(l['val_a'] for l in linhas)
    total_b = sum(l['val_b'] for l in linhas)
    return {
        'versao_a': versao_a,
        'versao_b': versao_b,
        'cenario_a': SimuladorCenario.query.get(versao_a.seq_simulador_cenario),
        'cenario_b': SimuladorCenario.query.get(versao_b.seq_simulador_cenario),
        'linhas': linhas,
        'total_a': total_a,
        'total_b': total_b,
        'delta_total': total_b - total_a,
    }


# ==================== Mutações administrativas ====================

def deletar_versao(seq_projecao_versao: int, seq_simulador_cenario: int | None = None) -> int:
    """Apaga um rascunho do cenário (R37: versão do cenário da URL, cenário
    ativo; publicada é imutável)."""
    from .simulador_cenario_service import cenario_ativo
    from .validacao import RegraNegocioError

    if seq_simulador_cenario is not None:
        cenario_ativo(seq_simulador_cenario)
        if repo.get_versao_do_cenario(seq_projecao_versao, seq_simulador_cenario) is None:
            raise RegraNegocioError(MSG_VERSAO_NAO_ENCONTRADA)
    return repo.delete_versao(seq_projecao_versao)


def _exigir_calculo_coerente(versao, cenario) -> None:
    """R37: publicar só o que foi calculado com o ano-base e a periodicidade
    ATUAIS do cenário — senão a versão seria lida com outra interpretação."""
    from .validacao import RegraNegocioError

    if not interpretavel(versao):
        raise RegraNegocioError(f"{MSG_SEM_METADADOS} Recalcule a versão (salve um novo rascunho) "
                                "antes de publicar.")
    mudancas = []
    if versao.num_ano_base != cenario.ano_base:
        mudancas.append(f"ano-base {versao.num_ano_base} → {cenario.ano_base}")
    atual = _periodicidade_do_cenario(cenario)
    if periodo_resolver.normalizar(versao.cod_periodicidade) != atual:
        mudancas.append(f"periodicidade {versao.cod_periodicidade} → {atual}")
    if mudancas:
        raise RegraNegocioError(
            f"O cenário mudou depois do cálculo da versão ({'; '.join(mudancas)}). Recalcule a versão "
            "(salve um novo rascunho) antes de publicar.")


def inspect_persistente(objeto) -> bool:
    """Já gravada (há linha a reler); a versão recém-criada no salvar ainda
    não foi confirmada, mas tem id após o flush — e é só desta transação."""
    from sqlalchemy import inspect

    estado = inspect(objeto)
    return estado.persistent and not estado.pending


def _marcar_publicada(versao, user_id, justificativa: str | None = None) -> None:
    """Regras de publicação (R37 e RN12/RN26) e a marca de quem e quando."""
    from .simulador_cenario_service import cenario_ativo
    from .validacao import RegraNegocioError

    cenario = cenario_ativo(versao.seq_simulador_cenario, travar=True)
    # relida SOB a trava: no PostgreSQL duas publicações simultâneas do mesmo
    # rascunho passariam ambas pelo "já publicada" com a leitura de antes
    from ..models.base import db

    if versao.seq_projecao_versao is not None and inspect_persistente(versao):
        db.session.refresh(versao, with_for_update=True)
    if versao.ind_publicado == 'S':
        raise RegraNegocioError(MSG_JA_PUBLICADA)
    _exigir_calculo_coerente(versao, cenario)
    resumo = {}
    try:
        resumo = json.loads(versao.json_resumo or '{}')
    except (json.JSONDecodeError, TypeError):
        pass
    agora = relogio.agora()
    publicacao = _exigir_justificativa(resumo, justificativa, versao.dsc_motivo, user_id, agora)
    if publicacao is not None:  # R38: a ressalva fica registrada na própria versão
        resumo['publicacao'] = publicacao
        versao.json_resumo = json.dumps(resumo)
    versao.cod_situacao_proposta = _situacao_ao_publicar(cenario)
    versao.ind_publicado = 'S'
    versao.dat_publicacao = agora
    versao.cod_pessoa_publicacao = user_id or cod_pessoa_atual()


def publicar_versao(seq_projecao_versao: int, justificativa: str | None = None,
                    seq_simulador_cenario: int | None = None,
                    user_id: int | None = None) -> ProjecaoVersao | None:
    """Publica um rascunho (previsao R37): a versão do cenário da URL, ainda
    não publicada, calculada com o ano-base e a periodicidade atuais; as
    lacunas exigem confirmação (RN12); setorial vira proposta (RN26)."""
    from .validacao import RegraNegocioError

    versao = (repo.get_versao_do_cenario(seq_projecao_versao, seq_simulador_cenario)
              if seq_simulador_cenario is not None else repo.get_versao_by_id(seq_projecao_versao))
    if versao is None:
        raise RegraNegocioError(MSG_VERSAO_NAO_ENCONTRADA)
    try:
        _marcar_publicada(versao, user_id, justificativa)
        repo.commit()
    except Exception:
        repo.rollback()
        raise
    return versao


# ==================== Frustração x Excesso (RF-24) ====================

def atualizar_realizados_de_lancamentos(
    seq_projecao_versao: int,
    ate_data: date | None = None,
) -> int:
    """Preenche val_realizado em ProjecaoValor agregando fluxo_movimento.

    Considera apenas os períodos já FECHADOS em relação a `ate_data` (default:
    hoje) — o período corrente é parcial e não deve sobrescrever o projetado.

    ⚠️ F6.3: o casamento é pelo PERÍODO da periodicidade do cenário, resolvido
    da data do lançamento — não mais pelo mês. É aqui que o resolver ganha
    função: antes, um cenário quinzenal recebia o realizado do mês inteiro na
    "quinzena" de mesmo número.

    A agregação em SQL vai só até o DIA (`GROUP BY` na data, portável
    SQLite/PostgreSQL); a dobra em períodos é Python, porque semana ISO não
    existe no SQLite (design D3). O grão diário mantém o round-trip único.

    Retorna a quantidade de linhas atualizadas.
    """
    versao = repo.get_versao_by_id(seq_projecao_versao)
    if versao is None:
        raise ValueError(f"Versão {seq_projecao_versao} não encontrada")
    from .simulador_cenario_service import cenario_ativo

    cenario_ativo(versao.seq_simulador_cenario)  # R37: escrita em inativo é recusada

    periodicidade = _periodicidade_da_versao(versao)
    ate = ate_data or relogio.hoje()
    periodo_corrente = periodo_resolver.resolver(ate, periodicidade)
    inicio_corrente = periodo_resolver.data_inicial_do_periodo(
        periodicidade, periodo_corrente.ano, periodo_corrente.periodo)

    # 1. Chaves (qualificador, tipo, ano, período) da versão, só nos períodos
    #    fechados. A ordem lexicográfica de (ano, período) é a ordem do tempo
    #    em todas as periodicidades — no SEMANAL o `ano` é o ano ISO, o mesmo
    #    que o resolver devolve para `ate`.
    linhas_versao = (
        db.session.query(
            ProjecaoValor.seq_qualificador,
            ProjecaoValor.cod_tipo,
            ProjecaoValor.ano,
            ProjecaoValor.num_periodo,
        )
        .filter(ProjecaoValor.seq_projecao_versao == seq_projecao_versao)
        .filter(ProjecaoValor.seq_qualificador.isnot(None))
        .all()
    )
    chaves_fechadas = [
        (sq, tipo, ano, periodo)
        for sq, tipo, ano, periodo in linhas_versao
        if (ano, periodo) < tuple(periodo_corrente)
    ]
    if not chaves_fechadas:
        return 0

    # 2. Agrega fluxo_movimento por (qualificador, tipo, DIA) e dobra em
    #    períodos no Python. O recorte por data vem do menor período fechado
    #    até o início do corrente — recortar por ANO CIVIL perderia as viradas
    #    de ano ISO do SEMANAL.
    seq_quals = {sq for sq, _, _, _ in chaves_fechadas}
    inicio = min(
        periodo_resolver.data_inicial_do_periodo(periodicidade, ano, periodo)
        for _, _, ano, periodo in chaves_fechadas
    )

    rows = (
        db.session.query(
            Movimento.seq_qualificador,
            Movimento.cod_tipo_lancamento,
            Movimento.dat_lancamento,
            func.sum(Movimento.valor_com_sinal).label('total'),
        )
        .filter(Movimento.ind_status == 'A')
        .filter(Movimento.seq_qualificador.in_(seq_quals))
        .filter(Movimento.dat_lancamento >= inicio)
        .filter(Movimento.dat_lancamento < inicio_corrente)
        .group_by(
            Movimento.seq_qualificador,
            Movimento.cod_tipo_lancamento,
            Movimento.dat_lancamento,
        )
        .all()
    )
    mapa_tipo = _tipo_lancamento_para_projecao()
    realizados_idx: dict[tuple[int, str, int, int], float] = {}
    for sq, cod_tipo_lanc, data_lanc, total in rows:
        tipo = mapa_tipo.get(cod_tipo_lanc)
        if tipo is None:
            continue
        ano, num_periodo = periodo_resolver.resolver(data_lanc, periodicidade)
        chave = (int(sq), tipo, ano, num_periodo)
        realizados_idx[chave] = realizados_idx.get(chave, 0.0) + float(total or 0)

    # 3. Períodos fechados sem lançamento ficam com 0 — "fechado e zerado".
    realizados: list[tuple[int, str, int, int, float]] = [
        (sq, tipo, ano, periodo, realizados_idx.get((sq, tipo, ano, periodo), 0.0))
        for sq, tipo, ano, periodo in chaves_fechadas
    ]

    return repo.atualizar_realizado(seq_projecao_versao, realizados)


def resultado_da_versao(seq_simulador_cenario: int):
    """Reconstrói o shape de `executar_simulacao` a partir da última versão
    PUBLICADA (previsao R14 — achado A7): abrir a página de um cenário não
    treina modelos. Devolve `(resultado, versao)` ou `(None, None)` quando
    não há versão publicada — aí o chamador executa ao vivo (não há o que
    servir; o Executar continua sendo a ação explícita).
    """
    versao = repo.get_ultima_publicada(seq_simulador_cenario)
    if versao is None:
        return None, None

    simulador = SimuladorCenario.query.get(seq_simulador_cenario)
    periodicidade = _periodicidade_da_versao(versao)  # R37: a do cálculo
    try:
        resumo = json.loads(versao.json_resumo or '{}') or {}
    except (TypeError, ValueError):
        resumo = {}
    valores = repo.get_valores_by_versao(versao.seq_projecao_versao)

    # agrega por (tipo, data) — a visão consome o total por período
    por_tipo: dict = {'C': {}, 'D': {}}
    # R49: o mesmo balde mensal, por rubrica — a grade base × projetado
    por_rubrica: dict = {'C': {}, 'D': {}}
    for valor in valores:
        mes = periodo_resolver.mes_do_periodo(
            periodicidade, valor.ano, valor.num_periodo) or 1
        chave = date(valor.ano, mes, 1)
        balde = por_tipo.setdefault(valor.cod_tipo, {})
        balde[chave] = balde.get(chave, 0.0) + float(valor.val_projetado or 0)
        if valor.seq_qualificador is not None:
            detalhe = por_rubrica.setdefault(valor.cod_tipo, {})
            chave_rubrica = (valor.seq_qualificador, chave)
            detalhe[chave_rubrica] = detalhe.get(chave_rubrica, 0.0) + float(valor.val_projetado or 0)

    def _df(tipo):
        itens = sorted(por_tipo.get(tipo, {}).items())
        return pd.DataFrame(
            [{'data': dia, 'valor_projetado': total} for dia, total in itens],
            columns=['data', 'valor_projetado'])

    receita, despesa = _df('C'), _df('D')
    datas = sorted({*por_tipo.get('C', {}), *por_tipo.get('D', {})})
    # colunas do shape de `_calcular_cenario_total` (o template consome
    # row.receita/row.despesa/row.saldo)
    total = pd.DataFrame([
        {'data': dia,
         'receita': por_tipo.get('C', {}).get(dia, 0.0),
         'despesa': por_tipo.get('D', {}).get(dia, 0.0),
         'saldo': por_tipo.get('C', {}).get(dia, 0.0)
         - por_tipo.get('D', {}).get(dia, 0.0)}
        for dia in datas
    ], columns=['data', 'receita', 'despesa', 'saldo'])

    total_receita = float(receita['valor_projetado'].sum()) if len(receita) else 0.0
    total_despesa = float(despesa['valor_projetado'].sum()) if len(despesa) else 0.0
    resultado = {
        'simulador': simulador,
        'projecao_receita': receita,
        'projecao_despesa': despesa,
        'projecao_receita_detalhada': None,
        'projecao_despesa_detalhada': None,
        'cenario_total': total,
        'resumo': {
            'total_receita': total_receita,
            'total_despesa': total_despesa,
            'saldo_final': total_receita - abs(total_despesa),
        },
        'degradacoes': list(resumo.get('degradacoes') or []),
        'avisos_marcacoes': list(resumo.get('avisos_marcacoes') or []),
        'programacao': resumo.get('programacao'),  # R47
        # R49: baldes por ano no ANUAL e por mês nas demais periodicidades
        'periodicidade_detalhe': (periodo_resolver.ANUAL if periodicidade == periodo_resolver.ANUAL
                                  else periodo_resolver.MENSAL),
        'detalhe_por_rubrica': {
            tipo: pd.DataFrame(
                [{'data': dia, 'seq_qualificador': seq, 'valor_projetado': total}
                 for (seq, dia), total in sorted(itens.items())],
                columns=['data', 'seq_qualificador', 'valor_projetado'])
            for tipo, itens in por_rubrica.items() if tipo in ('C', 'D')},
    }
    return resultado, versao


def comparacao_com_origem(simulador) -> tuple[int, int] | None:
    """(versão da origem, versão da cópia) para comparar uma cópia com o
    cenário de origem (RN22): a última PUBLICADA de cada um. `None` quando o
    cenário não é cópia ou algum dos dois não tem versão publicada."""
    origem = getattr(simulador, 'seq_cenario_origem', None)
    if not origem:
        return None
    va = repo.get_ultima_publicada(origem)
    vb = repo.get_ultima_publicada(simulador.seq_simulador_cenario)
    if va is None or vb is None:
        return None
    return va.seq_projecao_versao, vb.seq_projecao_versao
