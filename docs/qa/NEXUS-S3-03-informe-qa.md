# NEXUS-S3-03 — Informe para QA (T10)

**Historia:** La suite de siscom-api termina sin colgarse, con la rama rehecha
desde develop. Reemplaza a story-74324ca8.

**Rama:** `story/nexus-s3-03-la-suite-de`, creada desde `sprint-4` (que sale de
`origin/develop`).

**Causa:** `sqlite_test_engine` (`test/conftest.py`) no se cerraba nunca. El
archivo culpable es `test/test_sqlite_example.py`: sus fixtures abren la conexión
aiosqlite del StaticPool, el hilo de esa conexión mantiene vivo el intérprete y
el proceso no termina después del último test.

**Corrección:** la fixture de sesión autouse `dispose_test_engines`
(`test/conftest.py`) hace `await sqlite_test_engine.dispose()` y
`await test_engine.dispose()` al cerrar la sesión. No se introduce NullPool en
ningún engine nuevo y no se cambia ningún `poolclass`.

Detalle de cada medición:

- T1: `docs/qa/NEXUS-S3-03-referencia-develop.md`
- T8: `docs/qa/NEXUS-S3-03-suite-completa-rama.md`
- T9: `docs/qa/NEXUS-S3-03-validate.md`

## Entorno común a todas las mediciones

- Postgres 16 desechable `s303-ref-pg` en `127.0.0.1:55503`, base
  `siscom_api_test`. No es producción, no es la VPN y no es la base
  `siscom_test` (inv-52bcff8f).
- El código se corre desde un `git archive` en `/tmp`, sin `.env`. El `.env`
  local apunta a la VPN, así que no se usa. `KAFKA_BOOTSTRAP_SERVERS` se quita
  con `env -u`.
- `alarm N` se implementa con `perl -e 'alarm shift; exec @ARGV' N …` porque
  macOS no trae `alarm`. SIGALRM da el código 142.
- Python 3.12.12, pytest 9.0.2 (venv del worktree).

## 1. Cifra de referencia en develop limpio (T1)

`origin/develop` = `ac61acd` (v1.4.1), con `alarm 120` y `pytest test/ -m "not slow"`:

| passed | failed | deselected | código de salida |
| -----: | -----: | ---------: | ---------------: |
| **370** | 1     | 5          | **142** (cuelgue) |

- pytest imprime el resumen a los ~21 s, pero el proceso no termina y la alarma
  lo mata. Es el síntoma de la historia.
- El único fallo es `test_settings_defaults`: con `DB_PORT=55503` el test lee el
  entorno en lugar de los valores por defecto. Lo corrige el criterio 3.

**Cifra de referencia: 370 passed.** La rama tiene que llegar a 370 o más, con
0 failed.

## 2. Cada archivo de `test/` por separado con `alarm 60` (T7)

Medición del 2026-12-12 sobre `e99ba0f` (HEAD antes de este informe; el informe
no cambia código ni tests). Comando por archivo:

```bash
REF=$(mktemp -d /tmp/s303-t7.XXXX)
git archive HEAD | tar -x -C "$REF"
cd "$REF"
for f in test/test_*.py; do
  env -u KAFKA_BOOTSTRAP_SERVERS \
      DB_HOST=127.0.0.1 DB_PORT=55503 DB_USERNAME=test DB_PASSWORD=test \
      DB_DATABASE=siscom_api_test \
    perl -e 'alarm shift; exec @ARGV' 60 \
    <worktree>/.venv/bin/python -m pytest "$f" -m "not slow" \
      -p no:cacheprovider --no-cov -q
  echo "$f EXIT=$?"
done
```

`--no-cov` es necesario porque `pytest.ini` exige `--cov-fail-under=65`, y un
archivo suelto no cubre el 65 % de `app/`. Sin `--no-cov`, esos archivos saldrían
con 1 por la cobertura y no por un fallo. La cobertura se mide con la suite
completa (sección 3).

| Archivo                                 | passed | deselected | failed | pytest | reloj | código |
| --------------------------------------- | -----: | ---------: | -----: | -----: | ----: | -----: |
| `test_api_coverage.py`                  | 25     | 0          | 0      | 1,14 s | 2 s   | 0      |
| `test_check_flattened_http_errors.py`   | 9      | 0          | 0      | 0,41 s | 1 s   | 0      |
| `test_communications.py`                | 13     | 4          | 0      | 1,17 s | 2 s   | 0      |
| `test_config.py`                        | 5      | 0          | 0      | 0,23 s | 1 s   | 0      |
| `test_coverage_boost.py`                | 29     | 0          | 0      | 1,00 s | 2 s   | 0      |
| `test_data_token_endpoints.py`          | 43     | 0          | 0      | 2,19 s | 2 s   | 0      |
| `test_data_token.py`                    | 36     | 0          | 0      | 1,44 s | 2 s   | 0      |
| `test_db_arranque.py`                   | 1      | 0          | 0      | 0,03 s | 0 s   | 0      |
| `test_governance_coverage.py`           | 48     | 0          | 0      | 2,23 s | 3 s   | 0      |
| `test_health.py`                        | 7      | 1          | 0      | 0,36 s | 1 s   | 0      |
| `test_models.py`                        | 10     | 0          | 0      | 0,66 s | 1 s   | 0      |
| `test_observability.py`                 | 15     | 0          | 0      | 0,06 s | 1 s   | 0      |
| `test_paseto_key_migration.py`          | 15     | 0          | 0      | 0,58 s | 1 s   | 0      |
| `test_public_stream.py`                 | 3      | 0          | 0      | 0,26 s | 1 s   | 0      |
| `test_repository_windows.py`            | 10     | 0          | 0      | 0,85 s | 1 s   | 0      |
| `test_repository.py`                    | 8      | 0          | 0      | 0,71 s | 2 s   | 0      |
| `test_schemas.py`                       | 12     | 0          | 0      | 0,48 s | 1 s   | 0      |
| `test_scope_store.py`                   | 14     | 0          | 0      | 0,53 s | 1 s   | 0      |
| `test_scope_window.py`                  | 38     | 0          | 0      | 1,40 s | 2 s   | 0      |
| `test_share_location_tokens.py`         | 18     | 0          | 0      | 0,78 s | 1 s   | 0      |
| `test_shared_units.py`                  | 77     | 0          | 0      | 3,12 s | 4 s   | 0      |
| **`test_sqlite_example.py`** (culpable) | 2      | 0          | 0      | 0,12 s | 1 s   | **0**  |
| `test_stream.py`                        | 14     | 0          | 0      | 0,68 s | 1 s   | 0      |
| `test_suite_shutdown.py`                | 1      | 0          | 0      | 0,75 s | 1 s   | 0      |
| `test_version.py`                       | 3      | 0          | 0      | 0,13 s | 1 s   | 0      |
| **Total (25 archivos)**                 | **456** | **5**     | **0**  |        |       | **ningún 142** |

- Ningún archivo sale con 142. Todos salen con 0.
- La suma por archivo (456 passed, 5 deselected) coincide con la suite completa
  de T8, así que no hay tests que solo aparezcan al correr todo junto.
- `test_sqlite_example.py`, el archivo que colgaba la suite, ahora termina en
  1 s. `test_suite_shutdown.py` lo comprueba en cada corrida: lo lanza en un
  subproceso y exige que salga con 0.

## 3. Suite completa en la rama, tres corridas con `alarm 120` (T8)

Sobre `aaef220`, con el mismo comando de referencia que T1:

| Corrida | passed | failed | deselected | cobertura | pytest  | reloj | código de salida |
| ------: | -----: | -----: | ---------: | --------: | ------: | ----: | ---------------: |
| 1       | 456    | 0      | 5          | 79,37 %   | 23,87 s | 25 s  | **0**            |
| 2       | 456    | 0      | 5          | 79,37 %   | 30,64 s | 33 s  | **0**            |
| 3       | 456    | 0      | 5          | 79,37 %   | 46,55 s | 50 s  | **0**            |

**456 passed frente a 370 en develop (+86), 0 failed, ningún 142.** T9 repitió
la corrida sobre `dd2225c`: 456 passed, 0 failed, salida 0 en 29 s.

## 4. Commits de la rama (`sprint-4..HEAD`)

Cherry-picks con `-x` (cada mensaje termina en `(cherry picked from commit …)`):

| Commit    | Origen    | Mensaje |
| --------- | --------- | ------- |
| `af8d8d3` | `1d5e116` | fix(stream): intervalo y espera inyectables en revalidation_watchdog (NEXUS-S3-03) |
| `0f9e69d` | `02a0789` | fix(stream): cancelación garantizada del watchdog al cerrar el WebSocket (NEXUS-S3-03) |
| `5c8ac81` | `bef67ae` | chore(test): pytest-timeout de 60 s con método thread (NEXUS-S3-03) |
| `44c41cd` | `d1be32d` | chore(deps): versionar uv.lock (decisión del PO) |

Commits propios (Conventional Commits), del más viejo al más nuevo:

| Commit    | Mensaje |
| --------- | ------- |
| `990a871` | docs(qa): cifra de referencia de la suite en develop limpio (NEXUS-S3-03) |
| `d584e8b` | fix(test): dispose() de los engines de test al cerrar la sesión (NEXUS-S3-03). **Nombra al culpable: `test/test_sqlite_example.py`** |
| `a68d6af` | test: regresión de cierre de la suite por sqlite_test_engine (NEXUS-S3-03) |
| `43a33a7` | test(config): test_settings_defaults aislado del entorno (NEXUS-S3-03) |
| `3629d46` | test: Postgres responde a SELECT 1 en ≤3 s al arrancar (NEXUS-S3-03) |
| `aaef220` | fix(test): timeout de 60 s efectivo y test_health aislado del .env (NEXUS-S3-03) |
| `dd2225c` | docs(qa): suite completa 3 veces con alarm 120, 456 passed, 0 failed, sin 142 (NEXUS-S3-03) |
| `e99ba0f` | docs(qa): validate con alarm 120, lint y black limpios en archivos tocados (NEXUS-S3-03) |
| (este)    | docs(qa): informe para QA (NEXUS-S3-03) |

## 5. Nota sobre los pools de conexión

La corrección no cambia ningún pool. Los dos engines de `test/conftest.py`
conservan el `poolclass` que traían de `sprint-4`:

- `test_engine` (Postgres, asyncpg) **conserva `poolclass=NullPool`**. Ya
  estaba así antes de la historia. No es un NullPool nuevo para tapar el
  cuelgue.
- `sqlite_test_engine` (SQLite en memoria, aiosqlite) **conserva
  `poolclass=StaticPool`**. Necesita StaticPool para que todas las sesiones
  compartan la misma base en memoria. Ese StaticPool deja abierta la conexión
  que colgaba la suite. Lo que cierra esa conexión es el `dispose()` de la
  fixture de sesión, no un cambio de pool.

## 6. DoD contra la evidencia

| # | Criterio | Evidencia |
| - | -------- | --------- |
| 1 | Fixture de sesión autouse con `dispose()`, sin NullPool; nunca 142 con `alarm 120` | `dispose_test_engines` en `test/conftest.py` (`d584e8b`); sección 3 (3/3 con 0) y T9 |
| 2 | Cada archivo con `alarm 60`, ningún 142, tabla en el informe | Sección 2 (25/25 con 0) |
| 3 | `test_settings_defaults` con `Settings(_env_file=None)` + `delenv` DB_*, pasa con DB_PORT=55440 | `43a33a7` (`test/test_coverage_boost.py`) |
| 4 | Postgres responde en ≤3 s al arrancar | `3629d46` (`test/test_db_arranque.py`) |
| 5 | Rama desde `sprint-4`, cherry-picks 1d5e116, 02a0789, bef67ae, d1be32d; commit que nombra al culpable | Sección 4 |
| 6 | Cifra de develop limpio; la rama tiene esa cifra o más, 0 failed | 370 → 456, 0 failed (secciones 1 y 3) |

## Pendiente fuera de la historia

`make lint` sobre todo `app/` marca PLR0917 en `app/api/deps.py:961`. El mismo
error sale en `sprint-4` limpio y el archivo no se toca en esta rama (ver T9).
