"""Erros de gateway, sem depender do FastAPI. O main.py converte em resposta HTTP (502 ou 503)."""


class GatewayError(Exception):
    """Base dos erros de gateway. `http_status` é a resposta que a API devolve se o erro chegar até a rota."""

    http_status = 502

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class GatewayRejected(GatewayError):
    """O gateway respondeu e recusou a operação: nada foi criado do lado dele."""

    http_status = 502


class GatewayUnavailable(GatewayError):
    """Sem resposta conclusiva (timeout, rede, 5xx, 429): a operação pode ter acontecido ou não.

    Conciliar pelo externalReference antes de repetir (ADR-007)."""

    http_status = 503

    def __init__(self, detail: str = "O gateway de pagamento não respondeu. Vamos confirmar a operação antes de tentar de novo."):
        super().__init__(detail)


class UnknownGateway(GatewayError):
    """Registro ligado a um gateway que esta instalação não conhece (configuração errada ou dado antigo)."""

    http_status = 500
