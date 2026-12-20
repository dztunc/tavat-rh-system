"""Módulo financeiro da Tavat (docs/financial).

Fase 1 (desacoplamento): o domínio de cobrança fala com contratos (`ports`), e cada gateway é um adaptador
(`adapters/gateways`). O Asaas é o primeiro; o FakeGateway serve ao desenvolvimento e aos testes. A escolha do
gateway é explícita e conferida na inicialização (`registry.check_config`), e cada registro continua no gateway
em que nasceu (`router`).
"""
