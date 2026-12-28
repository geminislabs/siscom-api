# NEXUS-S3-03 — `make validate` con techo de tiempo (T9)

Medición hecha el 2026-12-12 sobre `story/nexus-s3-03-la-suite-de` =
`dd2225c30530d854f379898db8772fcc75d5b87e`, con ruff 0.16.4 y black 26.5.1
(las versiones fijadas en `requirements.txt`, desde el venv del worktree).

`make test` se reemplaza por el comando de referencia de T8
(`docs/qa/NEXUS-S3-03-suite-completa-rama.md`), porque `make test` no pone
techo de tiempo y es justo lo que el heartbeat no puede esperar.

## Resultado

| Paso                    | Comando                                                       | Resultado                                     | Salida |
| ----------------------- | ------------------------------------------------------------- | --------------------------------------------- | -----: |
| format-check (rama)     | `make format-check` (`black --check app/ test/`)              | 60 archivos sin cambios                       | 0      |
| format-check (tocados)  | `black --check` sobre los 7 `.py` del diff con `sprint-4`     | 7 archivos sin cambios                        | 0      |
| lint (tocados)          | `ruff check` sobre los 7 `.py` del diff con `sprint-4`        | All checks passed                             | 0      |
| lint (rama)             | `make lint` (`ruff check app/ test/`)                         | 1 error: PLR0917 en `app/api/deps.py:961`     | 2      |
| lint (`sprint-4` limpio) | `ruff check app/ test/` sobre `git archive sprint-4`         | el mismo error                                | 1      |
| build                   | `docker build -t siscom-api:s303-t9 .`                        | imagen `sha256:f596e5b577d8…`, 53 s           | 0      |
| test                    | comando de referencia con `alarm 120`                         | 456 passed, 0 failed, 5 deselected, 79,37 %   | **0**  |

Los 7 archivos `.py` tocados son: `app/api/routes/stream.py`, `test/conftest.py`,
`test/test_coverage_boost.py`, `test/test_db_arranque.py`,
`test/test_health.py`, `test/test_shared_units.py` y
`test/test_suite_shutdown.py`.

## El error de lint que no es de esta historia

`app/api/deps.py` es idéntico en `sprint-4` y en la rama (último cambio:
`cc11be1`, NEXUS-S2-03). El error de ruff 0.16 (PLR0917, más de 5 argumentos
posicionales en `__init__`) ya aparece en `sprint-4` limpio. No se corrige
aquí porque está fuera del alcance de la historia y la regla es no tocar
código ajeno. Queda para otra historia: hacer keyword-only los argumentos o
añadir `PLR0917` al `noqa` de esa línea.

## Comando de test

```bash
REF=$(mktemp -d /tmp/s303-t9.XXXX)
git archive HEAD | tar -x -C "$REF"
cd "$REF"
env -u KAFKA_BOOTSTRAP_SERVERS \
    DB_HOST=127.0.0.1 DB_PORT=55503 DB_USERNAME=test DB_PASSWORD=test \
    DB_DATABASE=siscom_api_test \
  perl -e 'alarm shift; exec @ARGV' 120 \
  <worktree>/.venv/bin/python -m pytest test/ -m "not slow" -p no:cacheprovider
```

Salida 0 en 29 s de reloj (pytest: 27,28 s), sin 142. Postgres es el
contenedor desechable `s303-ref-pg` en `127.0.0.1:55503`. No se usa `.env`,
así que nada apunta a la VPN ni a producción (inv-52bcff8f).
