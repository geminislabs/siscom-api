# NEXUS-S3-03 — Suite completa en la rama, tres corridas seguidas (T8)

Medición hecha el 2026-12-12 con el mismo comando de referencia que T1
(`docs/qa/NEXUS-S3-03-referencia-develop.md`), pero sobre la rama de la
historia.

## Origen

| Dato             | Valor                                                        |
| ---------------- | ------------------------------------------------------------ |
| Commit medido    | `story/nexus-s3-03-la-suite-de` = `aaef22099f18cb9e7cec87b10100b75f6f41b4fb` |
| Directorio       | `/tmp/s303-t8.XXXX` (`git archive HEAD`), sin `.env`         |
| Python / pytest  | 3.12.12 / 9.0.2 (venv del worktree)                          |
| Base de datos    | `s303-ref-pg` (Postgres 16 desechable, `127.0.0.1:55503`), la misma de T1 |

Se usa `git archive` y no el worktree porque el `.env` local (ignorado por
git) apunta `DB_HOST` a la VPN y Kafka a un host remoto. Sin `.env`, y con
las variables DB_* explícitas, todo va al stack local (inv-52bcff8f).

## Comando

```bash
REF=$(mktemp -d /tmp/s303-t8.XXXX)
git archive HEAD | tar -x -C "$REF"
cd "$REF"
for i in 1 2 3; do
  env -u KAFKA_BOOTSTRAP_SERVERS \
      DB_HOST=127.0.0.1 DB_PORT=55503 DB_USERNAME=test DB_PASSWORD=test \
      DB_DATABASE=siscom_api_test \
    perl -e 'alarm shift; exec @ARGV' 120 \
    <worktree>/.venv/bin/python -m pytest test/ -m "not slow" -p no:cacheprovider \
    > /tmp/s303-t8-run$i.log 2>&1
  echo "RUN$i EXIT=$?"
done
```

## Resultado

| Corrida | passed | failed | errors | deselected | cobertura | pytest | reloj | código de salida |
| ------: | -----: | -----: | -----: | ---------: | --------: | -----: | ----: | ---------------: |
| 1       | 456    | 0      | 0      | 5          | 79,37 %   | 23,87 s | 25 s | **0**            |
| 2       | 456    | 0      | 0      | 5          | 79,37 %   | 30,64 s | 33 s | **0**            |
| 3       | 456    | 0      | 0      | 5          | 79,37 %   | 46,55 s | 50 s | **0**            |

- Ninguna corrida sale con 142. El proceso termina 1–3 s después del resumen
  de pytest, sin cuelgue.
- 0 failed en las tres. `test_settings_defaults` ya no falla con un DB_PORT
  distinto de 5432.
- **456 passed frente a 370 de referencia en develop (+86).** La diferencia
  sale de los tests que trajeron los cherry-picks y de los de T4 y T6.
- El tiempo de pytest sube de una corrida a otra (24 → 31 → 47 s) aunque se
  corren los mismos tests. Sigue muy por debajo de los 120 s, pero vale la pena
  vigilarlo, porque puede ser carga de la máquina o datos que se acumulan en
  `siscom_api_test` entre corridas.
