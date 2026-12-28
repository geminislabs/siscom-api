# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.5.0] - 2026-12-28

**Sin migraciones** (este servicio no tiene). **Con `DATA_TOKEN_ENFORCED=false` casi nada cambia en
producción.** La única excepción son los enlaces públicos de compartir ubicación, que no dependen
de esa variable: ahora respetan la marca de revocación al abrirse y también con la conexión abierta.
Ya dependían de Valkey para resolverse, así que no suman una dependencia nueva.

**Rollback.** Redesplegar `v1.4.1` (Actions → Deploy → Run workflow sobre el tag).

### Added

- Contrato v1.4 del scope (NEXUS-S2-03): `access: "shared"` en `dt:scope:*` (un nivel desconocido
  se deniega) y la marca `dt:scope:<ref>:revoked`, que se consulta sin caché en cada petición HTTP
  y cada `SCOPE_REVALIDATE_SECS` (por defecto 10) en los WebSocket abiertos. Falla cerrado.
  Admin-api escribe ambas cosas desde `v1.70.0`.

### Changed

- Solo en Vivo: unidades compartidas sin histórico (contrato v1.5). Una unidad compartida por otro
  equipo solo expone `GET .../communications/latest` sin `class=ALERT` y el WS `/stream`
  telemétrico; el histórico de comunicaciones, los eventos y las alertas responden
  `403 Not available for shared units`. Solo cambia respuestas con `DATA_TOKEN_ENFORCED=true`.
  Incluye la nota de producción de `SCOPE_REVALIDATE_SECS`. Ver
  [docs/DATA_TOKEN_SHARED_UNITS.md](docs/DATA_TOKEN_SHARED_UNITS.md)
- La suite de tests termina sin colgarse (NEXUS-S3-03).

### Security

- `black` 26.10.1, OpenTelemetry 1.45.2 / 0.66b2 y `setuptools` 84.2.1, por avisos de pip-audit.

## [1.4.1] - 2026-10-11

### Security

- El deploy deja de llevar `PASETO_SECRET_KEY` a la EC2. Es la clave con la que siscom-admin-api
  firma sus tokens de servicio `internal-*`: con ella, quien comprometiera este servicio podía
  emitir credenciales para la API interna. Solo se conservaba para validar enlaces de compartir
  ubicación firmados antes de la clave dedicada; admin-api firma con `SHARE_LOCATION_KEY_B64`
  desde el 03/09/2026, esos enlaces vivían 30 minutos y en los últimos 7 días de producción
  ninguno validó con la clave heredada. El validador ya arranca sin ella; no hay cambio de
  código. Sale también de `docker-compose.yml`, `.env.example` y la documentación del deploy

## [1.4.0] - 2026-10-11

### Added

- Observabilidad OpenTelemetry (`app/observability/`): trazas, logs JSON con `trace_id` y scrubber, e histograma `http_server_duration_milliseconds` con la plantilla de la ruta. Con `OTLP_ENDPOINT` vacío no se exporta nada. StatsD sigue igual y apagado por defecto
- Métricas del plano de datos: sesión WebSocket (`ws_connections`, mensajes publicados y descartados), Kafka (`kafka_messages_total`, `kafka_reconnects_total`, `kafka_circuit_open`), decisión del data token, acceso de compartir ubicación y lookups de Valkey. Un span por conexión, no por mensaje GPS
- `GET /health` incluye `environment`. CORS acepta `traceparent`, `tracestate` y `x-request-id`

### Fixed

- `GET /health` anuncia la versión liberada. Era la constante `APP_VERSION = "0.1.0"`, que nadie
  actualizaba: con `v1.3.0` desplegada seguía diciendo 0.1.0. Ahora sale del fichero `VERSION` de la
  raíz, que escribe el commit de release (`docs/RELEASE.md`), igual que en `siscom-admin-api`; el
  `Dockerfile` lo copia a la imagen. Sin el fichero, `"unknown"`. Se quita `APP_VERSION` de
  `.env.example`: una variable de entorno se impondría al fichero

## [1.3.0] - 2026-10-06

### Fixed

- CI: `greenlet` explícito en `requirements.txt`. El modo asyncio de SQLAlchemy lo exige y dejó de
  llegar como transitiva: desde el 28/09/2026 `test/conftest.py` no cargaba y el CI no corría ni un
  test
- `scripts/pip-audit-scan.sh` funciona con la lista de excepciones vacía también en el bash 3.2 de
  macOS (con `set -u`, un array vacío daba «unbound variable»)

### Removed

- **JWT, que nunca se usó.** `app/core/security.py` (`create_access_token`, `verify_token`,
  `get_current_user`) no estaba conectado a ninguna ruta; la autorización real es el data token
  PASETO v4.public (`require_data_token`) y el PASETO de compartir ubicación. Se quitan el módulo,
  `JWT_SECRET_KEY`/`JWT_ALGORITHM`/`ACCESS_TOKEN_EXPIRE_MINUTES` (config, `deploy.yml`, CI,
  `docker-compose.yml`, `.env.example`, scripts y guías) y sus tests. `JWT_SECRET_KEY` tenía `""`
  por defecto y `docs/API_REST_GUIDE.md` recomendaba conectarlo a las rutas: se elimina antes de que
  alguien lo hiciera
- `python-jose`, `types-python-jose`, `passlib` y `types-passlib` de `requirements.txt` (sin uso).
  Con `python-jose` salen también `ecdsa`, `rsa` y `pyasn1`: se cierran CVE-2026-85394
  (`python-jose`) y PYSEC-2026-1325 (`ecdsa`, cuya excepción había caducado el 01/10/2026 y volvía a
  romper `security`)

## [≤ 1.2.0] - sin cortar

Lo que sigue salió en `v1.1.0` (21/07/2026) y `v1.2.0` (03/09/2026), pero el changelog nunca se
cortó por versión y no se puede atribuir cada entrada a su tag sin reconstruirlo del historial.

### Added

- Engineering foundation (PR-1): blocking CI (`quality` + `security` jobs)
- Soft foundations (PR-2): SQLite in-memory test fixtures (`db_session_sqlite`, `client_sqlite`)
- Quality gates (PR-3): `CODEOWNERS`, `dependabot.yml`, `docs/GOVERNANCE.md`, OSV-Scanner, `osv-scanner.toml`
- Coverage floor (65% on `app/`) via `pyproject.toml` and `pytest.ini`
- `scripts/gitleaks-scan.sh`, `scripts/pip-audit-scan.sh`, `scripts/osv-scan.sh`, `scripts/setup.sh`
- `.pre-commit-config.yaml` (Ruff, Black, hygiene hooks)
- `AGENTS.md`, `CONTRIBUTING.md`, `SECURITY.md`, `docs/RELEASE.md`
- `.editorconfig`, `.python-version`, `.gitleaks.toml`
- GitHub pull request template and issue templates
- `make validate`, `make run-dev`, `make scan-secrets`, `make audit-deps`, `make scan-osv`
- Data token contract v1.4 (NEXUS-S2-03): shared units (`access: "shared"`) are telemetry-only —
  events/alerts return `403`, alert fields are redacted, alert frames are dropped on WebSocket
- Immediate revocation via `dt:scope:<scope_ref>:revoked` (checked uncached per request, at WS
  handshake and every `SCOPE_REVALIDATE_SECS` on open WebSockets); see `docs/DATA_TOKEN_SHARED_UNITS.md`
- `SCOPE_REVALIDATE_SECS` setting (default 10)

### Changed

- CI: Ruff, Black, pytest (PostgreSQL service), and Docker build are blocking
- Test harness: per-request DB sessions, external service mocks, `-m "not slow"` in CI
- Minimum Python version **3.12** (CI, Docker, tooling)

### Fixed

- Async/event-loop test failures with TestClient + SQLAlchemy
- Gitleaks, pip-audit, and OSV-Scanner scripts for CI
