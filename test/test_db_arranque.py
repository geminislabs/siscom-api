"""NEXUS-S3-03: PostgreSQL responde en ≤3 s al arrancar la suite.

Si la base de test no está levantada (o el host no contesta), el resto de la
suite se queda esperando conexiones en la fixture autouse
``reset_communications_tables``. Este test lo hace explícito: abre una conexión
con ``test_engine`` y ejecuta ``SELECT 1`` con techo de 3 s, de modo que falla
con un mensaje claro en vez de quedarse colgado.

Va marcado ``no_db`` para que la fixture autouse no abra PostgreSQL antes que
él (sin techo de tiempo); la conexión la abre y la mide el propio test.
"""

import asyncio
import time

import pytest
from sqlalchemy import text

from test.conftest import (
    TEST_DB_HOST,
    TEST_DB_NAME,
    TEST_DB_PORT,
    test_engine,
)

ARRANQUE_TIMEOUT_S = 3.0


async def _select_1() -> int:
    async with test_engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        return result.scalar_one()


@pytest.mark.no_db
async def test_postgres_responde_en_3s_al_arrancar():
    destino = f"{TEST_DB_HOST}:{TEST_DB_PORT}/{TEST_DB_NAME}"
    inicio = time.monotonic()
    try:
        valor = await asyncio.wait_for(_select_1(), timeout=ARRANQUE_TIMEOUT_S)
    except TimeoutError:
        pytest.fail(
            f"PostgreSQL de test ({destino}) no respondió a SELECT 1 en "
            f"{ARRANQUE_TIMEOUT_S:.0f} s: ¿está levantado el stack local y "
            "son correctos DB_HOST/DB_PORT?"
        )
    except OSError as exc:
        pytest.fail(
            f"No se pudo conectar a PostgreSQL de test ({destino}): {exc!r}. "
            "¿Está levantado el stack local y son correctos DB_HOST/DB_PORT?"
        )
    transcurrido = time.monotonic() - inicio

    assert valor == 1
    assert transcurrido <= ARRANQUE_TIMEOUT_S, (
        f"SELECT 1 contra {destino} tardó {transcurrido:.2f} s "
        f"(límite {ARRANQUE_TIMEOUT_S:.0f} s)"
    )
