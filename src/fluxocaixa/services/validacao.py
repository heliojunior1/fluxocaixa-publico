"""Erro de regra de negócio (spec cadastros-nucleo R1).

Services levantam `RegraNegocioError` com mensagem pt-BR; o handler global
converte em flash + redirect (HTML) ou 400 JSON (API). Regra de negócio
NUNCA deve virar 500.
"""


class RegraNegocioError(Exception):
    def __init__(self, mensagem: str, destino: str | None = None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        # destino do redirect em HTML; sem ele, usa o Referer da requisição
        self.destino = destino


class ConfirmacaoNecessariaError(RegraNegocioError):
    """A operação só prossegue com `confirmado=true` (infraestrutura-banco R20).

    Distinta de uma recusa definitiva: na API vira 400 com
    `confirmacao_necessaria`, `operacao` e `impacto` (quantidades afetadas),
    para o cliente mostrar a prévia e reenviar confirmando. Na tela, o mesmo
    flash + redirect de qualquer erro de negócio.
    """

    def __init__(self, mensagem: str, operacao: str, impacto: dict | None = None,
                 destino: str | None = None):
        super().__init__(mensagem, destino=destino)
        self.operacao = operacao
        self.impacto = dict(impacto or {})


class ConflitoError(RegraNegocioError):
    """Conflito com dado existente (infraestrutura-banco R20): 409 na API.

    É também o destino da violação de integridade do banco que escapa da
    validação do serviço (`web/safe_router.handle_exceptions`) — conflito de
    dado, não falha do servidor.
    """
