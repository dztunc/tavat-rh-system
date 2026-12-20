"""Anexo 1: o perfil profissional é da pessoa, não da empresa onde ela trabalha."""

import asyncpg
import pytest

from app import db
from app.auth import decode_token

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_perfil_profissional_e_privado_do_dono(tokens):
    carla = decode_token(tokens["colab_a"])
    async with db.user_tx(carla) as conn:
        await conn.execute(
            """insert into professionals.profiles (user_id, headline, city, state, daily_rate)
               values ($1::uuid, 'Vendedora com experiência em eventos', 'Goiânia', 'GO', 180)
               on conflict (user_id) do update set daily_rate = excluded.daily_rate""",
            carla["sub"])
        await conn.execute(
            """insert into availability.weekly_slots (user_id, weekday, start_time, end_time)
               values ($1::uuid, 6, '08:00', '18:00')""", carla["sub"])

    # Nem o RH nem o gerente da empresa onde ela trabalha enxergam o perfil ou a disponibilidade.
    for who in ("rh_a", "gerente_a", "rh_b"):
        async with db.user_tx(decode_token(tokens[who])) as conn:
            assert await conn.fetchval("select count(*) from professionals.profiles") == 0
            assert await conn.fetchval("select count(*) from availability.weekly_slots") == 0

    # E ninguém cria perfil em nome de outra pessoa.
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with db.user_tx(decode_token(tokens["rh_a"])) as conn:
            await conn.execute("insert into professionals.profiles (user_id) values ($1::uuid)", carla["sub"])
