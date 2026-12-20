"""Gateways de pagamento: registro (quais existem e regras de ambiente) e roteador (qual atende cada operação)."""

from . import registry, router

__all__ = ["registry", "router"]
