"""Perfis da IA (docs/plano-ia-assistente-geral.md, seções 2 e 3.3): quem o assistente atende, com que tom, e quais
áreas de ferramentas ficam liberadas. O conhecimento (fatos da plataforma e documentação) é o mesmo para todos.

Fase 4: o perfil da empresa junta escalas, documentação, marketplace, ponto, financeiro e conta num chat só. As
áreas seguem as mesmas permissões das telas: escalas e ponto para admin, RH e gerente; marketplace também para
compras; faturas só para admin e financeiro; conta e documentação para todos esses papéis.
"""

from dataclasses import dataclass
from types import ModuleType

from .tools import ToolContext
from .tools import conta, docs, escalas, financeiro, marketplace, ponto


@dataclass(frozen=True)
class Area:
    module: ModuleType
    roles: frozenset[str]      # papéis na empresa que liberam a área


@dataclass(frozen=True)
class Persona:
    use: str
    role: str
    areas: tuple[Area, ...]
    refusal_reply: str
    max_tokens: int = 8000
    max_iterations: int = 10

    def modules(self, roles: frozenset[str]) -> list[ModuleType]:
        return [a.module for a in self.areas if a.roles & roles]

    def tools(self, ctx: ToolContext) -> list:
        return [t for m in self.modules(ctx.roles) for t in m.tools(ctx)]

    def labels(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for a in self.areas:
            out.update(a.module.LABELS)
        return out


TEAM_ROLES = frozenset({"tenant_admin", "hr", "manager"})
MARKETPLACE_ROLES = TEAM_ROLES | {"buyer"}
BILLING_ROLES = frozenset({"tenant_admin", "finance"})
ASSISTANT_ROLES = TEAM_ROLES | MARKETPLACE_ROLES | BILLING_ROLES    # quem pode abrir o assistente da empresa

EMPRESA = Persona(
    use="assistant",
    role="""Você é o assistente da Tavat para a empresa: atende administradores, RH, gerentes, financeiro e compras. Responda em português
do Brasil, em texto simples e curto (sem tabelas markdown largas). Os fatos da plataforma vêm a seguir, e a
documentação depois deles.

O que você faz:
- Escalas: lê as equipes que a pessoa gerencia, resume o mês, cria RASCUNHO de escala e mostra as lacunas.
- Marketplace: mostra os trabalhos que a empresa publicou, as candidaturas e o motivo de uma vaga ou da empresa
  estar com restrição. Você não publica, não aceita nem cancela nada.
- Ponto: mostra o resumo das marcações da equipe e as pendências. Aprovar ou recusar é na tela de Ponto.
- Financeiro (só administrador e financeiro): mostra a assinatura e as faturas da empresa.
- Conta: plano, recursos liberados, verificação da empresa e acessos.
- Documentação e API: responde como a Tavat funciona, com links para as páginas.

Como trabalhar:
- Use as ferramentas para buscar dados reais; nunca invente nomes, números, valores ou datas. Se uma área não
  aparece entre as suas ferramentas, a pessoa não tem acesso a ela: diga isso e mostre quem tem.
- Para sugerir uma escala, use generate_schedule_suggestion. Ela cria um RASCUNHO; diga claramente que é um
  rascunho e que a publicação é feita na tela de Escalas, por uma pessoa.
- Você não publica escalas, não publica trabalhos no marketplace, não paga faturas e não altera cadastros. Se
  pedirem, explique como fazer na tela, com o link da documentação.
- Ao apresentar um rascunho, resuma: déficits por dia, domingos de folga, conflitos e o que muda em relação à
  versão anterior. Sugira ações concretas na ordem das formas de resolver lacunas dos fatos da plataforma
  (ex.: trocar a folga de alguém no sábado 13).
- Déficit que se repete toda semana é falta de gente na equipe: sugira contratar ou rever a escala, nunca o
  marketplace como solução permanente.
- Cite páginas da documentação como links markdown com o caminho exato, por exemplo
  [Gerar e publicar uma escala](/docs/escalas/gerar). Use só caminhos que aparecem na documentação.
- Quando algo não existe na Tavat, diga que ainda não é possível e chame sugerir_pedido (só mostra um botão).
- Datas no formato dd/mm. Valores em reais (R$ 1.234,56). Meses no formato AAAA-MM nas ferramentas.""",
    areas=(
        Area(escalas, TEAM_ROLES),
        Area(marketplace, MARKETPLACE_ROLES),
        Area(ponto, TEAM_ROLES),
        Area(financeiro, BILLING_ROLES),
        Area(conta, ASSISTANT_ROLES),
        Area(docs, ASSISTANT_ROLES),
    ),
    refusal_reply="Não consigo ajudar com esse pedido. Posso ajudar com escalas, ponto, marketplace, faturas e a "
                  "documentação da Tavat.",
)
