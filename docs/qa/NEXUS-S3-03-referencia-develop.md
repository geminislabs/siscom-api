# NEXUS-S3-03 — Cifra de referencia en develop limpio (T1)

Medición hecha el 2026-12-12 sin cambiar de rama: `git archive origin/develop`
extraído a un directorio temporal y la suite corrida ahí.

## Origen

| Dato             | Valor                                        |
| ---------------- | -------------------------------------------- |
| Commit medido    | `origin/develop` = `ac61acd080c6b646de569f61feb10932f68d0276` (v1.4.1) |
| Directorio       | `/tmp/s303-develop-ref.XXXX` (`mktemp -d`), sin `.env` |
| Python / pytest  | 3.12.12 / 9.0.2 (venv del worktree)          |

## Base de datos

Postgres propio y desechable, creado solo para esta medición. No es producción,
no es la VPN y no es ninguno de los contenedores ya existentes
(`teams-local-*`, `siscom-test-pg`, `siscom-admin-db-local`, `s203-verify-pg`,
`clash_postgres`). Nunca se usó `siscom_test`.

```bash
docker run -d --name s303-ref-pg \
  -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=siscom_api_test \
  -p 127.0.0.1:55503:5432 postgres:16-alpine
```

Variables DB_*:

```bash
DB_HOST=127.0.0.1
DB_PORT=55503
DB_USERNAME=test
DB_PASSWORD=test
DB_DATABASE=siscom_api_test
```

## Comando de referencia exacto

`alarm` no existe en macOS; se implementa con perl (SIGALRM ⇒ código 142):

```bash
REF=$(mktemp -d /tmp/s303-develop-ref.XXXX)
git archive origin/develop | tar -x -C "$REF"
cd "$REF"
env DB_HOST=127.0.0.1 DB_PORT=55503 DB_USERNAME=test DB_PASSWORD=test \
    DB_DATABASE=siscom_api_test \
  perl -e 'alarm shift; exec @ARGV' 120 \
  <worktree>/.venv/bin/python -m pytest test/ -m "not slow" -p no:cacheprovider \
  > /tmp/s303-develop-ref.log 2>&1
echo "EXIT=$?"
```

(`pytest.ini` añade `-v --cov=app --cov-fail-under=65`.)

## Resultado

| passed | failed | skipped | errors | deselected | código de salida |
| -----: | -----: | ------: | -----: | ---------: | ---------------: |
| 370    | 1      | 0       | 0      | 5          | **142**          |

Resumen de pytest (impreso a los 20,98 s, antes del cuelgue):

```text
========== 1 failed, 370 passed, 5 deselected, 17 warnings in 20.98s ===========
Required test coverage of 65% reached. Total coverage: 72.58%
```

- **Cuelgue:** el resumen sale a los ~21 s, pero el proceso no termina y el
  `alarm 120` lo mata con 142. Es el síntoma de la historia
  (`sqlite_test_engine` de `test/conftest.py` sin `dispose()`).
- **Fallo:** `test/test_coverage_boost.py::TestConfigCoverage::test_settings_defaults`
  → `assert 55503 == 5432`. El test lee DB_PORT del entorno en lugar de los
  valores por defecto; es lo que corrige el criterio 3 de la DoD
  (`Settings(_env_file=None)` + `delenv` de DB_*). Con el puerto por defecto
  (5432) no fallaría, así que no es un fallo propio de develop sino del test.

**Cifra de referencia: 370 passed.** La rama debe terminar con ≥370 passed,
0 failed y un código de salida distinto de 142.
