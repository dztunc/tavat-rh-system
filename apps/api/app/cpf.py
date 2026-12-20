import re


def normalize(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def is_valid(cpf: str) -> bool:
    if not re.fullmatch(r"\d{11}", cpf) or cpf == cpf[0] * 11:
        return False
    digits = [int(c) for c in cpf]
    for size in (9, 10):
        total = sum(d * w for d, w in zip(digits[:size], range(size + 1, 1, -1)))
        if (total * 10) % 11 % 10 != digits[size]:
            return False
    return True


def login_email(cpf: str, domain: str) -> str:
    return f"{cpf}@{domain}"
