"""Ferramentas da documentação: leitura do OpenAPI real e o botão "Registrar como sugestão" (a pessoa confirma)."""

import json

from . import ToolContext, tool

LABELS = {"listar_endpoints": "Consultando a API…", "ver_endpoint": "Lendo o endpoint…",
          "sugerir_pedido": "Preparando o pedido…"}


def _resolve(node, spec: dict, depth: int = 0):
    """Troca $ref pelos esquemas de components, até 4 níveis (o bastante para ler os campos)."""
    if isinstance(node, dict):
        ref = node.get("$ref")
        if ref and ref.startswith("#/components/schemas/"):
            if depth >= 4:
                return {"type": "object", "title": ref.rsplit("/", 1)[-1]}
            return _resolve(spec["components"]["schemas"][ref.rsplit("/", 1)[-1]], spec, depth + 1)
        return {k: _resolve(v, spec, depth) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v, spec, depth) for v in node]
    return node


def tools(ctx: ToolContext) -> list:
    """OpenAPI real desta API e o botão de sugestão de pedido."""
    spec, actions = ctx.request.app.openapi(), ctx.actions

    @tool
    async def listar_endpoints(tag: str = "") -> str:
        """Lista os endpoints da API da Tavat (método, caminho, seção e resumo), lidos do OpenAPI real.

        Args:
            tag: filtra por seção (auth, tenants, escalas, planner, marketplace, onboarding, assistant, docs, infra). Vazio = todas.
        """
        out = []
        for path, ops in spec["paths"].items():
            for method, op in ops.items():
                tags = op.get("tags") or []
                if "admin" in tags or (tag and tag not in tags):
                    continue
                desc = (op.get("description") or "").strip().split("\n")[0]
                out.append(f"{method.upper()} /api{path} [{', '.join(tags)}] {op.get('summary', '')}"
                           + (f": {desc}" if desc else ""))
        return "\n".join(out) or "Nenhum endpoint nessa seção."

    @tool
    async def ver_endpoint(method: str, path: str) -> str:
        """Detalhes de um endpoint: parâmetros, corpo e respostas, com os esquemas resolvidos.

        Args:
            method: GET, POST, PUT, PATCH ou DELETE.
            path: caminho como aparece em listar_endpoints (com ou sem o prefixo /api).
        """
        p = path.removeprefix("/api") or "/"
        op = spec["paths"].get(p, {}).get(method.lower())
        if not op or "admin" in (op.get("tags") or []):
            return "Endpoint não encontrado. Use listar_endpoints para ver os caminhos."
        return json.dumps(_resolve(op, spec), ensure_ascii=False)[:12000]

    @tool
    async def sugerir_pedido(titulo: str, descricao: str) -> str:
        """Mostra o botão "Registrar como sugestão" para algo que a Tavat ainda não faz. A pessoa confirma.

        Args:
            titulo: título curto do pedido (até 120 caracteres), ex.: "Colaborador escolher a própria folga".
            descricao: o que a pessoa quer e por quê, em 1 a 3 frases.
        """
        if not any(a["type"] == "request" for a in actions):
            actions.append({"type": "request", "title": titulo.strip()[:120], "description": descricao.strip()[:1500]})
        return "Botão mostrado para a pessoa confirmar."

    return [listar_endpoints, ver_endpoint, sugerir_pedido]
