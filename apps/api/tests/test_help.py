"""Central de documentação: status público, chat só com login, pedidos sem dados pessoais e avaliação."""

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_status_is_public_and_ai_off_in_tests(client):
    r = await client.get("/help/status")
    assert r.status_code == 200
    assert r.json()["ai"] is False


async def test_assistant_requires_login(client, h):
    body = {"messages": [{"role": "user", "text": "Como gero a escala?"}]}
    assert (await client.post("/help/assistant", json=body)).status_code == 401
    # logado, mas sem a chave do Claude: 503 (o chat some na tela)
    assert (await client.post("/help/assistant", json=body, headers=h("colab_a"))).status_code == 503


async def test_request_flow_without_personal_data(client, h):
    assert (await client.post("/help/requests", json={"title": "x" * 5, "description": "y" * 5})).status_code == 401
    r = await client.post("/help/requests", headers=h("rh_a"), json={
        "title": "Colaborador escolher a própria folga", "description": "Quero que a pessoa peça a folga pelo app.",
        "question": "Dá para o colaborador escolher a folga?", "page": "/docs/colaboradores/trocas"})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]

    # só a equipe Tavat lista
    assert (await client.get("/admin/requests", headers=h("rh_a"))).status_code == 403
    rows = (await client.get("/admin/requests", headers=h("tavat"))).json()
    row = next(x for x in rows if x["id"] == rid)
    assert row["requester_kind"] in ("hr", "tenant_admin") and row["tenant_name"]
    assert row["clickup_status"] == "disabled"
    assert not {"user_id", "cpf", "full_name", "email"} & set(row)

    r = await client.patch(f"/admin/requests/{rid}", headers=h("tavat"), json={"status": "planned"})
    assert r.status_code == 200
    rows = (await client.get("/admin/requests?status=planned", headers=h("tavat"))).json()
    assert any(x["id"] == rid for x in rows)


async def test_professional_request_kind(client, h):
    r = await client.post("/help/requests", headers=h("pro"), json={
        "title": "Pix na plataforma", "description": "Receber a diária por Pix pela Tavat."})
    assert r.status_code == 201
    rows = (await client.get("/admin/requests", headers=h("tavat"))).json()
    assert next(x for x in rows if x["id"] == r.json()["id"])["requester_kind"] == "profissional"


async def test_feedback_is_anonymous(client, h):
    r = await client.post("/help/feedback", json={"page": "/docs/rh/gerar-escala", "helpful": False, "comment": "Faltou exemplo"})
    assert r.status_code == 204
    rows = (await client.get("/admin/docs-feedback", headers=h("tavat"))).json()
    page = next(x for x in rows if x["page"] == "/docs/rh/gerar-escala")
    assert page["not_helpful"] >= 1
    assert (await client.get("/admin/docs-feedback", headers=h("rh_a"))).status_code == 403
