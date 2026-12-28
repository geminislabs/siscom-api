# NEXUS-S3-06a — `test_kafka_config_defaults` y `test_health_check_version_is_the_release` en develop limpio (T7, criterio 3)

Medición hecha el 2026-12-12 sin cambiar de rama: `git archive origin/develop`
extraído a un directorio temporal. Los dos tests se corrieron primero ahí y
después en el worktree de la historia.

## Origen

| Dato            | Valor                                                                   |
| --------------- | ----------------------------------------------------------------------- |
| develop medido  | `origin/develop` = `ac61acd080c6b646de569f61feb10932f68d0276` (v1.4.1) |
| Historia medida | `story/nexus-s3-06a-lo-compartido-se` @ `9a55fa8` (base `sprint-4`)    |
| Python / pytest | 3.12.12 / 9.0.2 (venv del worktree)                                     |

## Base de datos

Se creó un Postgres propio y desechable solo para esta medición. No es
producción ni la VPN 10.8.0.1, y no reutiliza ninguno de los contenedores que ya
existían (`teams-local-*`, `siscom-test-pg`, `siscom-admin-db-local`,
`s203-verify-pg`, `s303-ref-pg`, `clash_postgres`). Nunca se usó `siscom_test`.

```bash
docker run -d --rm --name s306a-t7-pg \
  -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=siscom_api_test \
  -p 127.0.0.1:55516:5432 postgres:16-alpine
```

El `.env` local del worktree apunta `DB_HOST` a la VPN. Por eso todas las
corridas exportan explícitamente los hosts locales, y esas variables tienen
prioridad sobre el `.env`:

```bash
export DB_HOST=127.0.0.1 DB_PORT=55516 DB_USERNAME=test DB_PASSWORD=test \
       DB_DATABASE=siscom_api_test KAFKA_BOOTSTRAP_SERVERS=localhost:9092 \
       STATSD_HOST=localhost STATSD_ENABLED=false OTLP_ENDPOINT=
```

## Comando

```bash
REF=$(mktemp -d); git archive origin/develop | tar -x -C "$REF"; cd "$REF"
perl -e 'alarm 120; exec @ARGV' <worktree>/.venv/bin/python -m pytest \
  -p no:cacheprovider -q --no-cov \
  "test/test_coverage_boost.py::TestConfigCoverage::test_kafka_config_defaults" \
  "test/test_health.py::TestHealthEndpoint::test_health_check_version_is_the_release"
```

## Resultados

| # | Árbol                                  | `.env` local | Resultado                           |
| - | -------------------------------------- | ------------ | ----------------------------------- |
| 1 | develop limpio (`git archive`)         | no           | `2 passed in 0.17s`, exit 0         |
| 2 | develop limpio + `.env` del worktree   | sí (symlink) | `2 failed in 0.27s`, exit 1         |
| 3 | worktree de la historia                | sí           | `2 passed in 0.13s`, exit 0         |
| 4 | `git archive HEAD` de la historia      | no           | `2 passed in 0.11s`, exit 0         |

La corrida 2 falla con:

```text
E   AssertionError: assert 'siscom-live-consumer-group' == 'siscom-api-consumer'
E   AssertionError: assert '0.1.0' == '1.4.1'
```

Ninguna corrida llegó al `alarm 120` y ninguna se colgó.

## Conclusión

- En develop limpio los dos tests **no fallan**. Por eso, según el criterio 3,
  no hace falta un commit aparte justificado.
- El fallo solo aparece con el `.env` local de desarrollo, que fija
  `KAFKA_GROUP_ID=siscom-live-consumer-group` y `APP_VERSION=0.1.0`. En develop
  los tests leen `Settings()` con ese `.env`.
- En la historia ya están aislados del entorno: `monkeypatch.delenv`,
  `Settings(_env_file=None)` y `/health` comparado contra `settings`. Ese
  aislamiento llegó por `sprint-4` con NEXUS-S3-03 (`182df58`). Pasan con y sin
  `.env`, así que no hay nada más que corregir en esta historia.

## T8 — Decisión

Se aplica el tercer caso de T8: los dos tests **ya pasan en develop limpio y en
el worktree**. No se toca código y no se crea ningún commit `fix(test): ...`.

Verificación del 2026-12-12 sobre `737e970`, con un Postgres desechable propio
(`s306a-t8-pg`, `127.0.0.1:55517`, detenido al terminar) y los mismos `export`
locales de arriba:

| # | Árbol                         | `.env` local                                  | Resultado                   |
| - | ----------------------------- | --------------------------------------------- | --------------------------- |
| 5 | worktree de la historia       | sí (define `KAFKA_GROUP_ID` y `APP_VERSION`)  | `2 passed in 0.10s`, exit 0 |
| 6 | `git archive HEAD`            | no                                            | `2 passed in 0.11s`, exit 0 |

- El aislamiento está en `test/test_coverage_boost.py:54-63`
  (`monkeypatch.delenv` + `Settings(_env_file=None)`) y en
  `test/test_health.py:53-67`. Llegó con NEXUS-S3-03 (`182df58`, ancestro de
  esta rama). `git diff sprint-4..HEAD` no toca esos archivos.
- `ruff check` y `black --check` sobre los dos archivos: sin cambios.
- No se usó `git stash`. La pila de stash sigue con las 2 entradas que ya tenía.

## T9 — Validación final (criterio 4)

Corrida del 2026-12-12 sobre `d0ec915`, con un Postgres desechable propio
(`s306a-t9-pg`, `127.0.0.1:55518`, detenido al terminar). No es producción ni la
VPN 10.8.0.1, y no se reutilizó ningún contenedor existente.

```bash
docker run -d --rm --name s306a-t9-pg \
  -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=siscom_api_test \
  -p 127.0.0.1:55518:5432 postgres:16-alpine
```

### Lint y formato

| Comando             | Resultado                                         |
| ------------------- | ------------------------------------------------- |
| `make lint`         | `ruff check app/ test/` → `All checks passed!`    |
| `make format-check` | `black --check app/ test/` → `60 files would be left unchanged.` |

### Suite completa con techo de 300 s

Además de las variables `DB_*` del comando de la tarea, se exportan los hosts
locales de Kafka, StatsD y OTLP. El `.env` local apunta a hosts remotos y las
variables de entorno tienen prioridad sobre él, así que ningún test sale del
stack local.

```bash
env DB_HOST=127.0.0.1 DB_PORT=55518 DB_USERNAME=test DB_PASSWORD=test \
    DB_DATABASE=siscom_api_test KAFKA_BOOTSTRAP_SERVERS=localhost:9092 \
    STATSD_HOST=localhost STATSD_ENABLED=false OTLP_ENDPOINT= \
  perl -e 'alarm shift; exec @ARGV' 300 \
  .venv/bin/python -m pytest test/ -m "not slow" -p no:cacheprovider; echo EXIT=$?
```

Línea final de pytest y código de salida:

```text
=============== 493 passed, 5 deselected, 24 warnings in 35.04s ================
EXIT=0
```

- Cobertura total 79.59% (mínimo exigido 65%).
- Ningún `FAILED` ni `ERROR`. La suite terminó en 35 s, lejos del `alarm 300`,
  así que no hubo cuelgue (EXIT no es 142).

### `docker build .` (equivalente de `make validate`)

```bash
docker build -t siscom-api:s306a-t9 .   # exit 0
```

La imagen se construyó sin errores. Solo hay un aviso de estilo que ya existía
(`FromAsCasing`, línea 2 del `Dockerfile`), y esta historia no lo toca.

### Stash

No se usó `git stash`. La pila de stash sigue con las mismas 2 entradas que ya
tenía antes y después de T9.

## T10 — Commits y texto del PR (sin abrir)

### Commits de la historia (`sprint-4..HEAD`)

| Commit    | Mensaje |
| --------- | ------- |
| `ea5ee8e` | `feat(scope): Solo en Vivo — 403 a histórico, eventos y alertas de unidades compartidas` |
| `49b3a50` | `fix(scope): /communications/latest de una unidad compartida solo expone STATUS` |
| `dcb5f7a` | `test(scope): contrato Solo en Vivo por HTTP y modo observación` |
| `1f95ac2` | `docs(scope): contrato v1.5 Solo en Vivo para unidades compartidas` |
| `54e2eaa` | `docs(scope): nota de producción de SCOPE_REVALIDATE_SECS` |
| `9a55fa8` | `docs(changelog): Solo en Vivo para unidades compartidas, contrato v1.5` |
| `737e970`, `d0ec915`, `17a730b` | `docs(qa): …` (T7, T8, T9) |
| este commit | `docs(qa): T10 texto del PR` |

- No hay commit `fix(test): …` porque T8 no lo necesitó: los dos tests pasan en
  develop limpio.
- El historial no se reescribió (sin rebase, reset ni force-push). El
  orquestador hace el squash a `sprint-4`, y el título propuesto para ese
  squash es el del PR de abajo (`feat(scope): …`).
- No hubo push a `develop` ni a `master`. La pila de stash sigue con sus 2
  entradas de antes.

### Verificación de T10

Se usó un Postgres desechable propio (`s306a-t10-pg`, `127.0.0.1:55519`,
detenido al terminar) con los mismos `export` locales de T9:

```bash
pytest test/test_shared_units.py \
  "test/test_coverage_boost.py::TestConfigCoverage::test_kafka_config_defaults" \
  "test/test_health.py::TestHealthEndpoint::test_health_check_version_is_the_release" \
  -q -p no:cacheprovider --no-cov
# ======================= 116 passed, 10 warnings in 4.73s =======================
```

### Texto del PR

**Título:** `feat(scope): lo compartido se ve solo en vivo, contrato v1.5 (NEXUS-S3-06a)`

**Base:** `sprint-4` ← `story/nexus-s3-06a-lo-compartido-se`. La integración la
hace el Hub; este texto es solo el borrador.

```markdown
## Resumen

Contrato **v1.5** de `docs/DATA_TOKEN_SHARED_UNITS.md`: una unidad compartida
por otro equipo (`access: "shared"` en `dt:scope:*`) se ve **solo en vivo**.
Lo compartido es la última posición (`/communications/latest` sin
`class=ALERT`, solo tramas `STATUS`) y el WS `/stream`. Histórico (con o sin
fecha, aunque caiga dentro de la ventana), eventos y alertas responden
`403 Not available for shared units`, antes de consultar la base.

Reemplaza a story-a198cff5. Trae el trabajo de referencia `aa91400`
(`feature/solo-en-vivo-v2`). Depende de NEXUS-S3-03. El formato del valor
en Valkey no cambia, así que siscom-admin-api no tiene que cambiar nada.

## Endpoints para una unidad compartida

| Endpoint | v1.4 | v1.5 |
| -------- | ---- | ---- |
| `GET /api/v1/communications/latest?device_ids=…` | 200, última fila (podía ser `ALERT`) | 200, solo la última `STATUS` |
| `GET /api/v1/devices/{id}/communications/latest` / `?class=STATUS` | 200 | 200 (`STATUS`) |
| `GET /api/v1/devices/{id}/communications/latest?class=ALERT` (o clase ≠ `STATUS`) | 403 solo para `ALERT` | 403 (lista blanca) |
| `GET /api/v1/communications?device_ids=…` (histórico) | 200 recortado a la ventana | **403** |
| `GET /api/v1/devices/{id}/communications` (sin fecha) | 200 recortado a la ventana | **403** |
| `GET /api/v1/devices/{id}/communications?received_at=…` | 200 dentro de la ventana | **403** |
| `GET /api/v1/events?unit_id=…` (eventos/alertas) | 403 | 403 |
| WS `/api/v1/stream` | solo telemetría, sin `alert_type` | sin cambios |

## Nota de producción: `SCOPE_REVALIDATE_SECS`

- **Actual:** `10` s (defecto en `app/core/config.py`, sin cambios en este PR).
- **Recomendación:** `5` s. Un WS abierto se cierra con `1008` en ≤ 5 s tras
  pausar o revocar el permiso. HTTP no depende de este valor.
- **Costo:** el doble de lecturas `EXISTS` a Valkey por WS abierto. Con 1 000
  conexiones pasa de 100 a 200 lecturas/s, una carga baja y O(1).
- **Quién:** lo enciende **solo el PO**, después de la demo (S3-05d), en el
  entorno del despliegue. El stack local ya usa `5`.

## Tests de Kafka y versión (T7/T8)

`test_kafka_config_defaults` y `test_health_check_version_is_the_release` se
midieron primero en develop limpio (`git archive origin/develop`, `ac61acd`):
`2 passed`. Solo fallan si se les inyecta el `.env` local de desarrollo. En
esta rama ya están aislados del entorno (llegó con NEXUS-S3-03, `182df58`).
Por eso **no hay commit `fix(test)`**. El detalle está en
`docs/qa/NEXUS-S3-06a-tests-entorno-develop.md`.

## Validación

- `make lint`: `All checks passed!` · `make format-check`: `60 files would be left unchanged.`
- `docker build .`: exit 0.
- Suite completa (Postgres desechable local, `alarm 300`, sin cuelgue):

      =============== 493 passed, 5 deselected, 24 warnings in 35.04s ================

  Cobertura 79.59% (mínimo 65%). `git stash` no se usó.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```
