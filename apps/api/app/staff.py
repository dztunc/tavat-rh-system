"""Permissões da equipe Tavat por ação.

O papel de cada pessoa fica em identity.platform_admins. Aqui está o que cada papel pode fazer no
backoffice. A tela recebe a lista de permissões em /admin/me e só mostra o que a pessoa pode usar;
a API confere de novo em cada rota. O banco tem a última barreira (grupos antigos em platform_roles).
"""

from fastapi import HTTPException, status

from .config import get_settings

ALL = ("owner", "it", "account_manager", "sales", "cs", "verification", "finance", "readonly")

PERMISSIONS: dict[str, tuple[str, ...]] = {
    "view": ALL,                                                   # páginas de leitura do backoffice
    "staff.manage": ("owner",),                                    # convidar, mudar papel, desativar
    "tenants.create": ("owner", "account_manager", "sales", "cs"),
    "tenants.status": ("owner", "cs"),                             # suspender e reativar
    "tenants.sales": ("owner", "account_manager", "sales"),        # responsável, etapa do funil, origem
    "plans.edit": ("owner", "finance"),
    "subscriptions.edit": ("owner", "finance"),
    "demos.extend": ("owner", "finance", "account_manager", "sales"),
    "signups.view": ("owner", "account_manager", "sales", "cs"),
    "professionals.manage": ("owner", "cs", "verification"),
    "requests.manage": ("owner", "it", "cs"),
    "billing.view": ("owner", "finance", "account_manager"),
    "billing.refund": ("owner", "finance"),                        # estornar fatura paga (com motivo)
    "verification.review": ("owner", "verification", "cs"),
    "verification.types": ("owner", "verification"),
    "legal.publish": ("owner",),
    "project.edit": ("owner", "it", "finance"),                    # central do projeto: criar e editar itens
    "project.decide": ("owner",),                                  # registrar a decisão de um item
}


def permissions_of(role: str | None) -> list[str]:
    return sorted(p for p, roles in PERMISSIONS.items() if role in roles)


MFA_MESSAGE = "Ative e confirme a verificação em duas etapas para usar o backoffice"


async def require(conn, permission: str = "view", *, allow_aal1: bool = False) -> str:
    """Confere se a pessoa logada é da equipe Tavat e tem a permissão. Devolve o papel.

    A equipe Tavat precisa da verificação em duas etapas (sessão aal2), exceto em /admin/me,
    que diz à tela que falta ativá-la."""
    role, aal = await conn.fetchrow("select identity.platform_role(), auth.jwt() ->> 'aal'")
    if role is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Acesso restrito à equipe Tavat")
    if not allow_aal1 and get_settings().staff_require_2fa and aal != "aal2":
        raise HTTPException(status.HTTP_403_FORBIDDEN, MFA_MESSAGE)
    if role not in PERMISSIONS[permission]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seu papel na equipe Tavat não permite esta ação")
    return role
