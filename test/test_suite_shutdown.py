"""Regresión NEXUS-S3-03: la suite tiene que terminar y devolver su código.

``sqlite_test_engine`` (StaticPool + aiosqlite) deja vivo el hilo no daemon de
su conexión si nadie hace ``dispose()``; el intérprete no puede salir y pytest
se queda colgado *después* del último test, donde pytest-timeout ya no actúa.
El archivo que lo dispara es ``test/test_sqlite_example.py``.

Este test corre ese archivo en un subproceso con techo de tiempo y exige que
el proceso termine con 0. Si se quita la fixture ``dispose_test_engines`` de
``test/conftest.py``, el subproceso no sale y el test falla.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CULPRIT = "test/test_sqlite_example.py"
# Holgado frente a lo que tarda el archivo (~2-5 s) y por debajo del
# timeout global de pytest-timeout (60 s) para que falle este test, no él.
SHUTDOWN_CEILING_S = 40


@pytest.mark.no_db
def test_sqlite_example_subprocess_exits_after_dispose():
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        CULPRIT,
        "-q",
        "-p",
        "no:cacheprovider",
        "-o",
        "addopts=",
    ]
    try:
        result = subprocess.run(
            cmd,
            check=False,
            cwd=REPO_ROOT,
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=SHUTDOWN_CEILING_S,
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ""
        if isinstance(out, bytes):
            out = out.decode(errors="replace")
        out = out[-2000:]
        pytest.fail(
            f"{CULPRIT} no terminó en {SHUTDOWN_CEILING_S} s: el pool de "
            "sqlite_test_engine conserva su conexión abierta (falta el "
            f"dispose() de sesión en test/conftest.py).\n{out}"
        )

    assert result.returncode == 0, (
        f"{CULPRIT} salió con {result.returncode}\n"
        f"{result.stdout[-2000:]}\n{result.stderr[-2000:]}"
    )
