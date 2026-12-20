"""Verificação de empresas e profissionais: arquivos, consulta de CNPJ e o ponto de ligação com um fornecedor de KYC.

- Arquivos: bucket privado "verification" do Supabase Storage, acessado só com a chave de serviço. Ninguém recebe
  URL direta: a API entrega o arquivo depois de conferir quem pede.
- CNPJ: BrasilAPI (gratuita, dados da Receita). CNPJ_LOOKUP=simulated devolve um CNPJ ativo de mentira (testes e
  ambiente local com CNPJs de exemplo).
- KYC: hoje a análise é manual no backoffice (KYC_PROVIDER=manual). Para ligar um fornecedor (idwall, unico, CAF),
  implemente `send_to_provider` e o webhook; as telas e as tabelas não mudam.
"""

import hashlib
import re
import unicodedata

import httpx
from fastapi import HTTPException, status

from .config import get_settings

BUCKET = "verification"
MAX_BYTES = 10 * 1024 * 1024
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf"}


def sniff(data: bytes) -> str | None:
    """Tipo real do arquivo pelos primeiros bytes (não confia na extensão nem no Content-Type do navegador)."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:5] == b"%PDF-":
        return "application/pdf"
    return None


def check_file(data: bytes, formats: list[str]) -> str:
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Arquivo vazio")
    if len(data) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Arquivo maior que 10 MB")
    mime = sniff(data)
    allowed = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "pdf": "application/pdf"}
    ok = {allowed[f] for f in formats if f in allowed} | ({"image/webp"} if "jpg" in formats else set())
    if mime is None or mime not in ok:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Formato não aceito. Envie {', '.join(f.upper() for f in formats)}.")
    return mime


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _storage_headers(extra: dict | None = None) -> dict:
    key = get_settings().supabase_service_role_key
    return {"apikey": key, "Authorization": f"Bearer {key}"} | (extra or {})


def _storage_url(path: str = "") -> str:
    return f"{get_settings().supabase_url}/storage/v1/object/{BUCKET}{'/' + path if path else ''}"


async def put_file(path: str, data: bytes, mime: str) -> None:
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.post(_storage_url(path), content=data,
                            headers=_storage_headers({"Content-Type": mime, "x-upsert": "false",
                                                      "Cache-Control": "no-store"}))
    if r.status_code >= 400:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Não foi possível guardar o arquivo. Tente de novo.")


async def get_file(path: str) -> bytes:
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.get(_storage_url(path), headers=_storage_headers())
    if r.status_code == 404:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Arquivo não está mais disponível")
    r.raise_for_status()
    return r.content


async def delete_files(paths: list[str]) -> None:
    if not paths:
        return
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.request("DELETE", _storage_url(), json={"prefixes": paths}, headers=_storage_headers())
    if r.status_code >= 400 and r.status_code != 404:
        r.raise_for_status()


# ------------------------------------------------------------ CNPJ na Receita
def _plain(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()
    return " ".join(re.sub(r"[^A-Z ]", " ", s).split())


def is_partner(full_name: str, cpf: str, partners: list[dict]) -> bool:
    """Quem cadastra está no quadro de sócios? Confere nome (primeiro e último) e os dígitos do meio do CPF,
    que é o que a Receita mostra (***123456**)."""
    name = _plain(full_name).split()
    for p in partners:
        pn = _plain(p.get("nome", "")).split()
        same_name = bool(name and pn) and name[0] == pn[0] and name[-1] == pn[-1]
        doc = re.sub(r"\D", "", p.get("documento", "") or "")
        same_cpf = bool(doc) and len(cpf) == 11 and cpf[3:9] == doc[:6]
        if same_name and (same_cpf or not doc):
            return True
    return False


async def lookup_cnpj(cnpj: str, requester_name: str = "") -> dict:
    s = get_settings()
    if s.cnpj_lookup == "simulated":
        return {"cnpj": cnpj, "razao_social": "EMPRESA DE EXEMPLO LTDA", "nome_fantasia": "Exemplo",
                "situacao": "ATIVA", "cnae": "4711302 · Comércio varejista", "municipio": "GOIANIA", "uf": "GO",
                "abertura": "2015-03-10", "socios": [{"nome": requester_name or "SOCIO DE EXEMPLO", "qualificacao":
                                                       "Sócio-Administrador", "documento": ""}],
                "fonte": "simulada"}
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.get(f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}",
                               headers={"User-Agent": "tavat-rh-system"})
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Consulta à Receita indisponível agora. Tente em alguns minutos.") from exc
    if r.status_code == 404:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "CNPJ não encontrado na Receita")
    if r.status_code >= 400:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Consulta à Receita indisponível agora.")
    d = r.json()
    return {
        "cnpj": cnpj, "razao_social": d.get("razao_social"), "nome_fantasia": d.get("nome_fantasia"),
        "situacao": (d.get("descricao_situacao_cadastral") or "").upper(),
        "cnae": f"{d.get('cnae_fiscal')} · {d.get('cnae_fiscal_descricao')}", "municipio": d.get("municipio"),
        "uf": d.get("uf"), "abertura": d.get("data_inicio_atividade"),
        "socios": [{"nome": q.get("nome_socio"), "qualificacao": q.get("qualificacao_socio"),
                    "documento": q.get("cnpj_cpf_do_socio")} for q in d.get("qsa") or []],
        "fonte": "Receita Federal (BrasilAPI)",
    }


async def lookup_cep(cep: str) -> dict:
    """Endereço pelo CEP (BrasilAPI, que consulta Correios e outras bases). Só preenche o formulário: a pessoa confere."""
    if get_settings().cep_lookup == "simulated":
        return {"postal_code": cep, "street": "Avenida Goiás", "district": "Setor Central", "city": "Goiânia",
                "state": "GO", "fonte": "simulada"}
    try:
        async with httpx.AsyncClient(timeout=8) as http:
            r = await http.get(f"https://brasilapi.com.br/api/cep/v1/{cep}", headers={"User-Agent": "tavat-rh-system"})
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Busca de CEP indisponível agora. Preencha o endereço manualmente.") from exc
    if r.status_code == 404:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "CEP não encontrado. Confira o número ou preencha manualmente.")
    if r.status_code >= 400:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Busca de CEP indisponível agora. Preencha o endereço manualmente.")
    d = r.json()
    return {"postal_code": cep, "street": d.get("street") or "", "district": d.get("neighborhood") or "",
            "city": d.get("city") or "", "state": (d.get("state") or "").upper(), "fonte": "BrasilAPI"}


# ------------------------------------------------------------ fornecedor de KYC (futuro)
def provider() -> str:
    return get_settings().kyc_provider


async def send_to_provider(case_id: str, documents: list[dict]) -> None:
    """Com KYC_PROVIDER=manual não faz nada: o caso vai para a fila do backoffice.
    Ao contratar um fornecedor, envie aqui documento + selfie e trate a resposta num webhook que grava
    `verification.cases.data.provider` e aprova ou manda para a fila manual os casos duvidosos."""
    if provider() == "manual":
        return
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, f"Fornecedor de KYC '{provider()}' ainda não integrado")
