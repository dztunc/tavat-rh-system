"""Dados novos a cada execução, para os testes que criam contas e empresas poderem rodar de novo no mesmo banco.

O CPF é a identidade global de uma pessoa: cadastrar o mesmo CPF duas vezes dá "conta já existe" (de propósito).
Por isso esses testes geram CPF e CNPJ válidos na hora, em vez de usar números fixos.
"""

import random
import secrets

from app import cpf as cpf_util
from app import signups


def cpf(masked: bool = False) -> str:
    while True:
        base = [random.randint(0, 9) for _ in range(9)]
        for size in (9, 10):
            total = sum(d * w for d, w in zip(base, range(size + 1, 1, -1)))
            base.append((total * 10) % 11 % 10)
        c = "".join(map(str, base))
        if cpf_util.is_valid(c):
            return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}" if masked else c


def cnpj(masked: bool = False) -> str:
    while True:
        base = [random.randint(0, 9) for _ in range(8)] + [0, 0, 0, 1]
        for n in (12, 13):
            weights = (list(range(n - 7, 1, -1)) + list(range(9, 1, -1)))[-n:]
            r = sum(d * w for d, w in zip(base, weights)) % 11
            base.append(0 if r < 2 else 11 - r)
        c = "".join(map(str, base))
        if signups.cnpj_ok(c):
            return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}" if masked else c


def slug(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(3)}"
