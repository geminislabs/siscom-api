# Data token: unidades compartidas y revocación inmediata (contrato v1.5)

> Historias: **NEXUS-S3-06a** (v1.5, Solo en Vivo) sobre **NEXUS-S2-03** (v1.4).
> Contraparte emisora: `siscom-admin-api`.
> Este servicio solo **lee** `dt:scope:*` en Valkey; nunca escribe ni firma.

## Resumen

| Propiedad | Comportamiento en siscom-api |
| --------- | ---------------------------- |
| Unidad compartida por otro equipo | **Solo en vivo**: última posición (`GET .../communications/latest` sin `class=ALERT`) y WS `/stream` telemétrico, y solo dentro de su ventana |
| Histórico de comunicaciones de una unidad compartida (con o sin fecha) | `403 Not available for shared units` |
| Eventos / alertas de una unidad compartida | `403 Not available for shared units` (HTTP); no salen por WebSocket |
| Campos de alerta en la telemetría | `alert_type` sale como `null` (HTTP) o se elimina de la trama (WS) |
| Comandos (apagado de motor) | No existen en este servicio |
| Pausa / revocación / vencimiento del permiso | Rechazo en la **siguiente petición** HTTP; WS abierto cerrado en ≤ `SCOPE_REVALIDATE_SECS` |

Todo esto solo cambia respuestas con `DATA_TOKEN_ENFORCED=true`. En modo
observación (`false`) se verifica y registra, pero ninguna respuesta cambia.

## Contrato con admin-api

### 1. Nivel de acceso en el valor del hash

El valor de cada campo de `dt:scope:<scope_ref>:<kind>` admite desde v1.4 el
campo `access`:

```json
{"id": "<id interno>", "windows": [{"from": "2026-11-01T00:00:00Z", "to": "2026-11-30T00:00:00Z"}], "access": "shared"}
```

| `access` | Significado |
| -------- | ----------- |
| ausente o `"full"` | Unidad propia del alcance; acceso completo (igual que v1.3) |
| `"shared"` | Unidad compartida por otro equipo; solo en vivo (última posición y stream). `windows` debe ser la vigencia del permiso |
| otro valor | **Denegado**. Un nivel desconocido nunca degrada a "completo" |

Los valores sin migrar (identificador a secas, o JSON sin `access`) siguen
funcionando como antes.

### 2. Marca de revocación

Ante una **pausa, revocación o vencimiento** de un permiso compartido,
admin-api debe:

1. Escribir `dt:scope:<scope_ref>:revoked` (cualquier valor) con
   **TTL ≥ vida máxima del data token**.
2. Borrar o reescribir los hashes del alcance.

siscom-api consulta la marca con `EXISTS`, **sin caché**:

- en cada petición HTTP con data token;
- en el handshake de cada WebSocket (`/stream` y compartir ubicación);
- periódicamente en cada WebSocket abierto (`SCOPE_REVALIDATE_SECS`, 10 s por
  defecto; en compartir ubicación, en cada ciclo del keep-alive).

Si la marca existe, también se purga la caché de pertenencia del alcance.
El cliente debe pedir un token nuevo, que saldrá con el alcance recalculado.

## Endpoints para una unidad compartida (v1.5)

Con `DATA_TOKEN_ENFORCED=true`, si **alguno** de los dispositivos pedidos es
de una unidad `access: "shared"`:

| Endpoint | Respuesta |
| -------- | --------- |
| `GET /api/v1/communications/latest?device_ids=…` | `200`; de la compartida solo la última trama `STATUS` (nunca una `ALERT`) |
| `GET /api/v1/devices/{id}/communications/latest` (o `?class=STATUS`) | `200` con la última trama `STATUS` |
| `GET /api/v1/devices/{id}/communications/latest?class=ALERT` (o cualquier clase ≠ `STATUS`) | `403 Not available for shared units` |
| `GET /api/v1/communications?device_ids=…` (histórico) | `403 Not available for shared units` |
| `GET /api/v1/devices/{id}/communications` (histórico sin fecha) | `403 Not available for shared units` |
| `GET /api/v1/devices/{id}/communications?received_at=YYYY-MM-DD` (histórico con fecha, aunque caiga dentro de la ventana) | `403 Not available for shared units` |
| `GET /api/v1/events?unit_id=…` (eventos y alertas) | `403 Not available for shared units` |
| WS `/api/v1/stream` | Posiciones en vivo; las tramas de alerta/evento se descartan y `alert_type` se quita de la trama |

El `403` se responde antes de consultar la base de datos y precede al
`403`/`404` de ventana: una unidad compartida nunca tiene histórico.

## Respuestas

| Situación | HTTP | WebSocket |
| --------- | ---- | --------- |
| Token revocado | `401 Data token revoked` | cierre `1008 Data token revoked` |
| Token vencido con la conexión abierta | — | cierre `1008 Data token expired` |
| Enlace de compartir revocado (`/init`) | `403 Invalid token` | evento `revoked` + cierre `1008 Link revoked` |
| Histórico (con o sin fecha), eventos o alertas de unidad compartida | `403 Not available for shared units` | trama de alerta/evento descartada |
| `GET /devices/{id}/communications/latest?class=ALERT` de unidad compartida | `403 Not available for shared units` | — |
| Última posición de unidad compartida fuera de la ventana del permiso | igual que v1.3 (`403`/`404`) | trama descartada |
| Valkey inaccesible | `503 Authorization store unavailable` | cierre `1013` (compartir ubicación: cierre) |

Fail closed en todos los casos: si no se puede comprobar la revocación, no se
sirve.

## Cambios v1.4 → v1.5

- **El histórico dentro de la ventana ya no se sirve.** En v1.4 una unidad
  compartida exponía su histórico de comunicaciones recortado a la ventana del
  permiso; en v1.5 `GET /communications` y `GET /devices/{id}/communications`
  (con o sin `received_at`) responden `403 Not available for shared units`.
- `GET /communications/latest` devuelve de una compartida solo la última trama
  `STATUS`; antes podía devolver una `ALERT` si era la última fila.
- `GET /devices/{id}/communications/latest` pasa de lista negra
  (`class=ALERT` → 403) a lista blanca: cualquier clase distinta de `STATUS`
  da 403 a una compartida.
- Sin cambios: eventos y alertas siguen en `403`; el WS `/stream` sigue
  emitiendo solo telemetría; el formato del valor en Valkey (`access`) es el
  mismo que en v1.4, así que admin-api no tiene que cambiar nada.

## Configuración

| Variable | Defecto | Uso |
| -------- | ------- | --- |
| `DATA_TOKEN_ENFORCED` | `false` | Activa la exigencia (y por tanto todo lo anterior) |
| `SCOPE_CACHE_TTL_SECS` | `30` | Caché de pertenencia; **no** afecta a la revocación |
| `SCOPE_REVALIDATE_SECS` | `10` | Techo de latencia de la revocación sobre un WebSocket abierto |

## Coste

Un `EXISTS` adicional a Valkey por petición HTTP autorizada y uno cada
`SCOPE_REVALIDATE_SECS` por WebSocket abierto.

## Nota de producción: SCOPE_REVALIDATE_SECS

**Valor actual:** `10` s, el defecto de `SCOPE_REVALIDATE_SECS` en
`app/core/config.py`. Es el valor que corre en producción mientras nadie lo
cambie.

**Recomendación:** `5` s. Es el techo de latencia entre pausar o revocar un
permiso compartido y el cierre `1008` de un WebSocket que ya estaba abierto.
Con `5`, un WS abierto se cierra en **≤ 5 s** tras la pausa o revocación;
con `10`, puede tardar hasta 10 s. Las peticiones HTTP no dependen de este
valor: se rechazan en la siguiente petición.

**Costo:** el doble de lecturas a Valkey por WS abierto. Cada WebSocket con
data token hace **1 lectura** (`EXISTS dt:scope:<ref>:revoked`) en cada ciclo
del watchdog de revalidación (`revalidation_watchdog`), así que la carga es
lineal en conexiones abiertas:

| Conexiones WS abiertas | `10` s (actual) | `5` s (recomendado) |
| ---------------------- | --------------- | ------------------- |
| 1 000 | 100 lecturas/s (360 000/h) | 200 lecturas/s (720 000/h) |
| 10 000 | 1 000 lecturas/s | 2 000 lecturas/s |

Son lecturas O(1) sin caché; para Valkey, 200 ops/s por cada 1 000
conexiones es una carga baja.

**Stack local:** ya usa `5` (`SCOPE_REVALIDATE_SECS: "5"` en el servicio
siscom-api del `local-stack/compose.yaml` de siscom-admin-api), así que la
demo muestra el cierre en ≤ 5 s.

**Quién y cuándo:** en producción lo enciende **solo el PO (Jesús)**,
**después de la demo (S3-05d)**, poniendo `SCOPE_REVALIDATE_SECS=5` en el
entorno del despliegue. Ninguna historia cambia el defecto del código
(`app/core/config.py`) ni ningún `.env` o compose de producción.

## Tests

- `test/test_shared_units.py` — parseo de `access`, 403 en histórico/eventos/alertas,
  solo `STATUS` en `latest`,
  redacción de campos, filtrado de tramas, revocación HTTP/WS, fail closed.
- `test/test_data_token_endpoints.py`, `test/test_share_location_tokens.py` —
  revocación en endpoints y enlaces de compartir.
