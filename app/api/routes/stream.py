import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.deps import (
    RefTranslation,
    authorize_websocket,
    frame_is_exposed,
    frame_is_within_window,
    redact_shared_frame,
    translate_ws_message,
    websocket_revocation_reason,
)
from app.core.config import settings
from app.observability.metrics import (
    record_ws_message_dropped,
    record_ws_message_published,
    ws_route_label,
)
from app.observability.spans import open_ws_session
from app.services.kafka_client import kafka_client
from app.utils.metrics import metrics_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Stream"])


class WebSocketManager:
    """Gestor central de suscripciones WebSocket por device_id."""

    def __init__(self):
        self.subscribers: dict[str, set[asyncio.Queue]] = {}
        self.lock = asyncio.Lock()
        self._stats_total_messages = 0
        self._stats_total_subscribers = 0
        self._stats_dropped_messages = 0
        # Cola → route cerrado (`stream` | `share`). Nunca el device id.
        self._queue_routes: dict[int, str] = {}

    async def subscribe(
        self, device_ids: list[str], *, route: str = "stream"
    ) -> list[asyncio.Queue]:
        """Suscribe una conexión WebSocket a múltiples device_ids."""
        clean_device_ids = [d.strip() for d in device_ids if d and d.strip()]
        # Una cola por socket evita waits innecesarios y simplifica cleanup.
        queue = asyncio.Queue(maxsize=100)
        route_label = ws_route_label(route)
        self._queue_routes[id(queue)] = route_label

        async with self.lock:
            for dev in clean_device_ids:
                if dev not in self.subscribers:
                    self.subscribers[dev] = set()

                if queue not in self.subscribers[dev]:
                    self.subscribers[dev].add(queue)
                    self._stats_total_subscribers += 1

            logger.info(
                "ws.subscribed",
                extra={
                    "device_count": len(clean_device_ids),
                    "subscriber_count": self._stats_total_subscribers,
                    "route": route_label,
                },
            )

        return [queue]

    async def unsubscribe(self, device_ids: list[str], queues: list[asyncio.Queue]):
        """Desuscribe una conexión WebSocket de sus device_ids."""
        if not queues:
            return

        clean_device_ids = [d.strip() for d in device_ids if d and d.strip()]

        async with self.lock:
            for dev in clean_device_ids:
                if dev not in self.subscribers:
                    continue

                for queue in queues:
                    if queue in self.subscribers[dev]:
                        self.subscribers[dev].remove(queue)
                        self._stats_total_subscribers -= 1

                if not self.subscribers[dev]:
                    del self.subscribers[dev]

            for queue in queues:
                self._queue_routes.pop(id(queue), None)

            logger.info(
                "ws.unsubscribed",
                extra={
                    "device_count": len(clean_device_ids),
                    "subscriber_count": self._stats_total_subscribers,
                },
            )

    async def publish(self, message: dict, device_id: str):
        """Publica un mensaje hacia todos los sockets suscritos a un device_id."""
        if not device_id:
            logger.warning("ws.publish_missing_device")
            return

        self._stats_total_messages += 1

        async with self.lock:
            subscribers = self.subscribers.get(device_id)
            if not subscribers:
                return

            dead_queues: list[asyncio.Queue] = []
            for queue in list(subscribers):
                route_label = self._queue_routes.get(id(queue), "stream")
                try:
                    if queue.full():
                        self._stats_dropped_messages += 1
                        record_ws_message_dropped(route_label)
                        logger.warning(
                            "ws.queue_full",
                            extra={"route": route_label},
                        )
                        continue

                    queue.put_nowait(message)
                    record_ws_message_published(route_label)
                except asyncio.QueueFull:
                    self._stats_dropped_messages += 1
                    record_ws_message_dropped(route_label)
                    logger.warning("ws.queue_full", extra={"route": route_label})
                except Exception as e:
                    logger.error(f"Error al publicar mensaje: {e}")
                    dead_queues.append(queue)

            # Limpiar colas muertas para evitar referencias colgadas.
            for dead_queue in dead_queues:
                if dead_queue in subscribers:
                    subscribers.remove(dead_queue)
                    self._stats_total_subscribers -= 1

            if not subscribers and device_id in self.subscribers:
                del self.subscribers[device_id]

    def get_stats(self) -> dict:
        """Retorna estadísticas del manager."""
        return {
            "total_messages_processed": self._stats_total_messages,
            "dropped_messages": self._stats_dropped_messages,
            "active_subscribers": self._stats_total_subscribers,
            "devices_being_monitored": len(self.subscribers),
        }


# Compatibilidad con rutas existentes que importan ws_broker.
ws_broker = WebSocketManager()


def _extract_device_id_from_positions(payload: dict) -> str | None:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    return (data.get("device_id") if data is not None else None) or payload.get(
        "device_id"
    )


def _extract_device_id_from_alerts(payload: dict) -> str | None:
    if "device_id" in payload and payload.get("device_id"):
        return payload.get("device_id")

    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    if data and data.get("device_id"):
        return data.get("device_id")

    inner_payload = payload.get("payload")
    if isinstance(inner_payload, dict):
        return inner_payload.get("device_id")

    return None


def _normalize_alert_message(payload: dict, topic: str | None) -> dict:
    return {
        "message_type": "alert",
        "source_topic": topic,
        "data": payload,
    }


def _resolve_websocket_event_name(payload: dict) -> str:
    """Resuelve el tipo de evento de salida para el cliente WS."""
    if payload.get("message_type") == "alert":
        return "alert"
    return "message"


async def kafka_message_handler(kafka_event: dict):
    """Recibe eventos Kafka y los distribuye por device_id en el manager WS."""
    try:
        topic = kafka_event.get("topic")
        payload = kafka_event.get("payload")

        if not isinstance(payload, dict):
            logger.warning("Evento Kafka ignorado: payload no es dict")
            return

        if topic == settings.KAFKA_TOPIC:
            device_id = _extract_device_id_from_positions(payload)
            ws_message = payload
        elif settings.KAFKA_ALERTS_TOPIC and topic == settings.KAFKA_ALERTS_TOPIC:
            device_id = _extract_device_id_from_alerts(payload)
            ws_message = _normalize_alert_message(payload, topic)
        else:
            logger.debug(f"Topic Kafka no manejado por stream WS: {topic}")
            return

        if not device_id:
            logger.warning("ws.kafka_missing_device")
            return

        await ws_broker.publish(ws_message, device_id)
    except Exception as e:
        logger.error(
            f"Error al publicar mensaje al manager WebSocket: {e}", exc_info=True
        )


def start_kafka_broker_bridge():
    """Registra el callback Kafka -> WebSocket."""
    kafka_client.register_message_callback(kafka_message_handler)
    logger.info(
        "✅ Kafka -> WebSocket Manager bridge iniciado "
        f"(topics: {settings.KAFKA_TOPIC}, {settings.KAFKA_ALERTS_TOPIC or 'N/A'})"
    )


async def validate_device_ids(
    websocket: WebSocket, device_ids: str | None
) -> list[str]:
    """Valida y parsea los device_ids del query parameter.

    Se ejecuta ANTES de `websocket.accept()`, así que un rechazo cierra el
    handshake sin llegar a establecer la conexión (mismo patrón que
    `app/api/routes/public.py`). Como contrapartida no se puede enviar un
    payload de error al cliente: el navegador solo ve el fallo de handshake.
    """
    raw_list = device_ids.split(",") if device_ids else []
    device_list = [d.strip() for d in raw_list if d and d.strip()]

    if not device_list:
        logger.warning("WebSocket rechazado: no se especificaron device_ids")
        with suppress(Exception):
            await websocket.close(code=1008)
        raise WebSocketDisconnect(code=1008, reason="Missing device_ids")

    return list(dict.fromkeys(device_list))


async def create_keepalive_task(
    websocket: WebSocket, connection_active: asyncio.Event
) -> asyncio.Task:
    """Crea el task de keep-alive para la conexión WebSocket."""

    async def send_keepalive():
        try:
            while connection_active.is_set():
                await asyncio.sleep(settings.WEBSOCKET_KEEPALIVE_SECS)
                if not connection_active.is_set():
                    break
                try:
                    await websocket.send_json(
                        {"event": "ping", "data": {"type": "keep-alive"}}
                    )
                except Exception as e:
                    logger.warning(f"Error al enviar keep-alive: {e}")
                    break
        except asyncio.CancelledError:
            logger.debug("Task de keep-alive cancelado")
            raise
        except Exception as e:
            logger.error(f"Error inesperado en keep-alive: {e}")

    return asyncio.create_task(send_keepalive())


async def revalidation_watchdog(
    translation: RefTranslation,
    *,
    interval: float | None = None,
    sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
) -> tuple[int, str]:
    """Vigila la revocación de una conexión abierta.

    Termina, devolviendo `(código, motivo)`, en cuanto la conexión deja de
    estar autorizada. Sin esto, revocar un permiso compartido no cortaría el
    stream hasta que el cliente se reconectara.

    `interval` (por defecto `settings.SCOPE_REVALIDATE_SECS`, leído en cada
    llamada) y `sleep` son inyectables para que los tests controlen el ritmo
    del bucle sin parchear la configuración global ni depender del reloj.
    """
    wait = settings.SCOPE_REVALIDATE_SECS if interval is None else interval
    while True:
        await sleep(wait)
        reason = await websocket_revocation_reason(translation)
        if reason is not None:
            return reason


async def stop_watchdog(watchdog: asyncio.Task | None) -> None:
    """Cancela el watchdog de revalidación y espera a que termine.

    Idempotente: se puede llamar con `None` o con una task ya terminada. Usa
    `asyncio.wait` en lugar de `await watchdog` para no tener que suprimir
    `CancelledError`: así la cancelación del propio llamador (p. ej. el
    servidor cerrando) sigue propagándose y no se traga por accidente.
    """
    if watchdog is None:
        return
    watchdog.cancel()
    await asyncio.wait([watchdog])
    if not watchdog.cancelled() and watchdog.exception() is not None:
        logger.debug(f"Watchdog terminó con error: {watchdog.exception()!r}")


async def _deliver_event(
    websocket: WebSocket, task: asyncio.Future, translation: RefTranslation | None
) -> None:
    """Aplica ventana y traducción a una trama, y la envía."""
    try:
        event = task.result()
        event_name = (
            _resolve_websocket_event_name(event)
            if isinstance(event, dict)
            else "message"
        )

        if translation is not None:
            # La ventana se comprueba por trama, no solo en el handshake: una
            # asignación puede cerrarse con la conexión ya abierta, y sin esto
            # la reasignación no surtiría efecto hasta que el cliente se
            # reconectara — que en un stream de posiciones puede tardar horas.
            if not frame_is_within_window(event, translation):
                logger.debug("Trama descartada: asignación cerrada durante la conexión")
                return
            # Una unidad compartida es solo telemetría: ni alertas ni campos
            # de alerta dentro de las posiciones.
            if not frame_is_exposed(event, translation):
                logger.debug("Alerta descartada: unidad compartida")
                return
            event = redact_shared_frame(event, translation)
            event = translate_ws_message(event, translation)

        await websocket.send_json({"event": event_name, "data": event})
    except Exception as send_error:
        logger.warning(
            f"Error al enviar mensaje WebSocket (conexión cerrada): {send_error}"
        )
        raise WebSocketDisconnect(code=1000, reason="Connection closed") from send_error


async def process_websocket_messages(
    websocket: WebSocket,
    queues: list[asyncio.Queue],
    translation: RefTranslation | None = None,
    watchdog: asyncio.Task | None = None,
) -> None:
    """Consume la cola del socket y envía eventos al cliente.

    `watchdog`, si se pasa, es una task que termina cuando la conexión debe
    cerrarse (revocación, vencimiento); su resultado es `(código, motivo)`.

    Lee el WebSocket en paralelo (`websocket.receive()`) para detectar la
    desconexión del cliente de inmediato aunque no fluyan mensajes. Sin esto,
    un cliente que se cae solo se detectaba al fallar un `send_json`, que de
    noche con vehículos parados nunca ocurre → la suscripción quedaba huérfana
    (fuga de subscribers zombie).
    """
    # Tarea persistente que espera datos entrantes / el frame de cierre.
    receive_task = asyncio.ensure_future(websocket.receive())
    try:
        while True:
            queue_tasks = [asyncio.create_task(q.get()) for q in queues]

            # Sin timeout: el keep-alive corre en otra task, así que aquí solo
            # despertamos cuando hay un mensaje de cola o el cliente se
            # desconecta (receive_task). Evita churn periódico con muchas conns.
            watched = [watchdog] if watchdog is not None else []
            done, pending = await asyncio.wait(
                [receive_task, *watched, *queue_tasks],
                return_when=asyncio.FIRST_COMPLETED,
            )

            # Cancelar solo las lecturas de cola pendientes; nunca receive_task
            # ni el watchdog.
            for task in pending:
                if task is not receive_task and task is not watchdog:
                    task.cancel()

            if watchdog is not None and watchdog in done:
                code, reason = watchdog.result()
                logger.warning(f"WebSocket cerrado por revalidación ({code}): {reason}")
                with suppress(Exception):
                    await websocket.close(code=code, reason=reason)
                raise WebSocketDisconnect(code=code, reason=reason)

            # ¿Cliente desconectado o envió un frame? Detectarlo de inmediato.
            # Guardamos la referencia a la task completada ANTES de re-armar,
            # para excluirla del envío de eventos más abajo.
            completed_receive = receive_task if receive_task in done else None
            if completed_receive is not None:
                try:
                    message = completed_receive.result()
                except WebSocketDisconnect:
                    raise
                except Exception as recv_error:
                    # Cualquier fallo de lectura se trata como desconexión, no
                    # como error crítico (el handler lo loguearía como 💥).
                    raise WebSocketDisconnect(
                        code=1006, reason="Receive failed"
                    ) from recv_error

                if message.get("type") == "websocket.disconnect":
                    raise WebSocketDisconnect(
                        code=message.get("code", 1000),
                        reason="Client disconnected",
                    )
                # Frame entrante: este endpoint no espera datos, se ignora y
                # se re-arma la lectura para seguir vigilando la conexión.
                receive_task = asyncio.ensure_future(websocket.receive())

            for task in done:
                if task is completed_receive or task is watchdog:
                    continue
                await _deliver_event(websocket, task, translation)
    finally:
        receive_task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await receive_task
        await stop_watchdog(watchdog)


async def cleanup_websocket_connection(
    keepalive_task: asyncio.Task,
    device_list: list[str],
    queues: list[asyncio.Queue],
    connection_active: asyncio.Event,
) -> None:
    """Limpia recursos de la conexión WebSocket."""
    connection_active.clear()

    keepalive_task.cancel()
    try:
        await keepalive_task
    except asyncio.CancelledError:
        pass
    except Exception as e:
        logger.debug(f"Error al cancelar keepalive task: {e}")

    await ws_broker.unsubscribe(device_list, queues)
    await metrics_client.decrement_active_connections()


@router.websocket("/stream")
async def websocket_stream(websocket: WebSocket, device_ids: str | None = None):
    """Endpoint WebSocket para recibir eventos de dispositivos en tiempo real."""
    # Un span por conexión, de la entrada al cierre. Cero spans por trama GPS.
    session = open_ws_session("/api/v1/stream", "stream")
    watchdog: asyncio.Task | None = None
    try:
        # Validar ANTES de aceptar: una conexión que no supera la validación
        # nunca llega a establecerse.
        try:
            requested_refs = await validate_device_ids(websocket, device_ids)
        except WebSocketDisconnect:
            session.set_outcome("auth_rejected")
            raise

        # Autorizar también antes de aceptar. `subprotocol` hay que devolverlo
        # en el accept: si el cliente ofreció uno y el servidor no hace eco, el
        # navegador cierra la conexión nada más abrirla.
        authorized, subprotocol, translation = await authorize_websocket(
            websocket, requested_refs
        )
        if not authorized:
            session.set_outcome("auth_rejected")
            raise WebSocketDisconnect(code=1008, reason="Not authorized")

        await websocket.accept(subprotocol=subprotocol)
        session.mark_accepted()
        await metrics_client.increment_active_connections()

        # El broker se indexa por identificador interno, que es con lo que
        # llegan los mensajes de Kafka. Las tramas de salida se traducen de
        # vuelta a referencias en `process_websocket_messages`.
        device_list = [translation.id_by_ref.get(ref, ref) for ref in requested_refs]
        queues = await ws_broker.subscribe(device_list, route="stream")

        logger.info(
            "ws.connected",
            extra={"device_count": len(device_list), "route": "stream"},
        )

        connection_active = asyncio.Event()
        connection_active.set()

        keepalive_task = await create_keepalive_task(websocket, connection_active)
        watchdog = (
            asyncio.create_task(revalidation_watchdog(translation))
            if translation.claims is not None
            else None
        )
        await process_websocket_messages(websocket, queues, translation, watchdog)

    except WebSocketDisconnect as disconnect_error:
        session.note_disconnect()
        logger.info(
            "ws.disconnected",
            extra={
                "route": "stream",
                "close_code": disconnect_error.code,
                "device_count": len(device_list) if "device_list" in locals() else 0,
            },
        )
    except Exception:
        session.set_outcome("error")
        logger.error("ws.error", extra={"route": "stream"}, exc_info=True)
    finally:
        # Garantía: el watchdog no sobrevive a la conexión aunque
        # `process_websocket_messages` no llegue a ejecutarse o a cancelarlo
        # (excepción entre crear la task y entrar al bucle). Una task huérfana
        # aquí sigue sondeando el scope store cada SCOPE_REVALIDATE_SECS para
        # siempre, y en tests deja el event loop sin terminar.
        await stop_watchdog(watchdog)
        if "keepalive_task" in locals():
            await cleanup_websocket_connection(
                keepalive_task,
                device_list if "device_list" in locals() else [],
                queues if "queues" in locals() else [],
                (
                    connection_active
                    if "connection_active" in locals()
                    else asyncio.Event()
                ),
            )

        session.close()
        with suppress(Exception):
            await websocket.close()


# NOTA: `GET /api/v1/stream/stats` se retiró de la superficie pública en la
# Fase 1 de aislamiento: exponía telemetría operativa (suscriptores activos,
# devices monitorizados, mensajes descartados) sin autenticación y sin cliente
# conocido. `WebSocketManager.get_stats()` sigue disponible para métricas
# internas; si vuelve a hacer falta por HTTP, debe ir autenticado.
