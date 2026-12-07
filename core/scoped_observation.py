"""Owner-scoped desktop observation on the authenticated WebSocket."""

import asyncio
import base64
from binascii import Error as Base64Error
from contextlib import suppress
from dataclasses import dataclass, field
import hashlib
import hmac
import io
from ipaddress import IPv6Address
import re
import secrets
import threading
from urllib.parse import urlsplit
from uuid import UUID
import warnings

from PIL import Image

from core.observer import ObservationRequest, ObserverPipeline
from core.runtime import ExecutionCancelled, call_agent, check_cancelled
from core.service_errors import ServiceError


VERSION = 1
MAX_FRAME_BYTES = 2 * 1024 * 1024
MAX_ENCODED_FRAME = 4 * ((MAX_FRAME_BYTES + 2) // 3)
MAX_DIMENSION = 1920
MAX_PIXELS = 1920 * 1080
MAX_SESSIONS = 512
_REVISION_KEY = secrets.token_bytes(32)
_FORMATS = {'data:image/jpeg;base64': ('JPEG', 'image/jpeg'), 'data:image/png;base64': ('PNG', 'image/png')}
_PUBLIC_VISION_ERRORS = {
    'not_configured', 'authentication', 'bad_request', 'timeout', 'connection', 'rate_limited',
    'unavailable', 'invalid_response', 'decoder_unavailable', 'provider_error', 'invalid_image',
}
_MESSAGES = {
    'configuration_changed': '视觉服务配置已变更，请重新确认后开始观察。',
    'invalid_request': '观察请求无效，请重新开始。',
    'invalid_image': '观察画面格式或大小无效。',
    'unavailable': '视觉服务暂不可用。',
}


@dataclass(frozen=True)
class VisionSnapshot:
    service: object = field(repr=False)
    client: object = field(repr=False)
    base_url: str = field(repr=False)
    api_key: str | None = field(repr=False)
    model: str
    destination: str
    revision: str


def _destination(base_url):
    try:
        url = urlsplit(base_url)
        host = url.hostname
        port = url.port
    except ValueError:
        return None
    if url.scheme not in {'http', 'https'} or not host:
        return None
    if ':' in host:
        if '%' in host:
            return None
        try:
            host = f'[{IPv6Address(host).compressed}]'
        except ValueError:
            return None
    elif len(host) > 253 or not re.fullmatch(r'[a-zA-Z0-9.-]+', host):
        return None
    default_port = 443 if url.scheme == 'https' else 80
    return f'{url.scheme}://{host}' + (f':{port}' if port is not None and port != default_port else '')


def vision_snapshot(service):
    client = getattr(service, 'client', None)
    model = getattr(service, 'model', None)
    base_url = str(getattr(client, 'base_url', '') or '')
    api_key = getattr(client, 'api_key', None)
    origin = _destination(base_url)
    if not origin or not isinstance(model, str) or not model or not callable(getattr(service, 'analyze_scoped_image', None)):
        return None
    # Bind the exact provider settings and service identity without disclosing credentials.
    state = repr((getattr(service, '_instance_revision', id(service)), id(client), base_url, model, api_key)).encode('utf-8')
    revision = hmac.new(_REVISION_KEY, state, hashlib.sha256).hexdigest()
    return VisionSnapshot(service, client, base_url, api_key, model, origin, revision)


def _session_id(value):
    if not isinstance(value, str) or len(value) != 36:
        return None
    try:
        identifier = UUID(value)
    except ValueError:
        return None
    return value if identifier.int and str(identifier) == value else None


def _v1(packet, fields):
    return type(packet.get('version')) is int and packet['version'] == VERSION and packet.keys() == fields


def _frame_size_valid(content):
    return isinstance(content, str) and len(content) <= MAX_ENCODED_FRAME + 32


def decode_frame(content):
    header, separator, body = content.partition(',')
    if not separator or header not in _FORMATS or not body or len(body) > MAX_ENCODED_FRAME:
        raise ServiceError('vision', 'invalid_image')
    image_format, mime_type = _FORMATS[header]
    try:
        raw = base64.b64decode(body, validate=True)
        if len(raw) > MAX_FRAME_BYTES:
            raise ValueError('Frame size')
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw), formats=[image_format]) as image:
                width, height = image.size
                if not (0 < width <= MAX_DIMENSION and 0 < height <= MAX_DIMENSION and width * height <= MAX_PIXELS):
                    raise ValueError('Frame dimensions')
                if getattr(image, 'is_animated', False):
                    raise ValueError('Animated observation frame')
                image.load()
    except (Base64Error, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ServiceError('vision', 'invalid_image') from None
    return raw, mime_type


@dataclass
class ObservationSession:
    session_id: str
    snapshot: VisionSnapshot
    cancel: threading.Event = field(default_factory=threading.Event)


class _BoundVision:
    def __init__(self, snapshot, before_dispatch):
        self.snapshot = snapshot
        self.before_dispatch = before_dispatch

    def analyze_image(self, image_data, mime_type, mode, game_context, previous_context=None):
        snapshot = self.snapshot
        self.before_dispatch()
        return snapshot.service.analyze_scoped_image(
            image_data, mime_type, mode, game_context, previous_context,
            client=snapshot.client, base_url=snapshot.base_url, api_key=snapshot.api_key,
            model=snapshot.model, before_dispatch=self.before_dispatch,
        )


class ScopedObservation:
    def __init__(self, websocket, agent, get_vision_service):
        self.websocket = websocket
        self.agent = agent
        self.get_vision_service = get_vision_service
        self.active = None
        self._seen_sessions = set()
        self._negotiated_revision = None
        self._pending = None
        self._worker = None
        self._closed = False

    def _snapshot(self):
        return vision_snapshot(self.get_vision_service())

    def _same_configuration(self, session):
        snapshot = self._snapshot()
        return snapshot is not None and snapshot.revision == session.snapshot.revision

    def _current(self, session):
        return not self._closed and self.active is session and not session.cancel.is_set()

    def _revoke(self):
        session = self.active
        self.active = None
        self._pending = None
        if session is not None:
            session.cancel.set()

    def abort(self):
        self._closed = True
        self._revoke()

    async def close(self):
        self.abort()
        if self._worker is not None:
            self._worker.cancel()
            with suppress(asyncio.CancelledError):
                await self._worker

    @staticmethod
    def _event(event_type, session_id, **fields):
        return {'type': event_type, 'version': VERSION, 'session_id': session_id, **fields}

    def _error(self, session_id, error_type):
        return self._event(
            'observer_error', session_id, error_type=error_type,
            content=_MESSAGES.get(error_type, ServiceError('vision', error_type).message),
        )

    async def _invalidate_changed(self, session):
        if self._current(session) and not self._same_configuration(session):
            self._revoke()
            await self.websocket.send_json_if(
                self._error(session.session_id, 'configuration_changed'),
                lambda: not self._closed and self.active is None,
            )

    async def _send_session(self, session, payload):
        await self.websocket.send_json_if(
            payload, lambda: self._current(session) and self._same_configuration(session),
        )
        await self._invalidate_changed(session)

    async def receive(self, packet):
        """Consume the v1 protocol and refuse unscoped legacy observation."""
        kind = packet.get('type')
        if kind in ('auto_observe', 'observer_reset') or (kind == 'image' and packet.get('mode') == 'observer'):
            return True
        if kind == 'observer_capabilities':
            request_id = packet.get('request_id')
            if isinstance(request_id, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', request_id):
                snapshot = self._snapshot() if _v1(packet, {'type', 'version', 'request_id'}) else None
                await self.websocket.send_json({
                    'type': kind, 'version': VERSION, 'request_id': request_id, 'available': snapshot is not None,
                    'destination': snapshot.destination if snapshot else None,
                    'revision': snapshot.revision if snapshot else None,
                })
                self._negotiated_revision = snapshot.revision if snapshot else None
                if self.active is not None:
                    await self._invalidate_changed(self.active)
            return True
        if kind not in ('observer_start', 'observer_frame', 'observer_stop'):
            return isinstance(kind, str) and kind.startswith('observer_')
        session_id = _session_id(packet.get('session_id'))
        if session_id is None:
            return True
        if kind == 'observer_start':
            await self._start(packet, session_id)
            return True
        session = self.active
        if session is None or session.session_id != session_id:
            return True
        if kind == 'observer_stop':
            if _v1(packet, {'type', 'version', 'session_id'}):
                self._revoke()
                await self.websocket.send_json(self._event('observer_stopped', session_id))
        elif not _v1(packet, {'type', 'version', 'session_id', 'content'}):
            await self._send_session(session, self._error(session_id, 'invalid_request'))
        elif not _frame_size_valid(packet['content']):
            await self._send_session(session, self._error(session_id, 'invalid_image'))
        else:
            self._pending = (session, packet['content'])
            if self._worker is None:
                self._worker = asyncio.create_task(self._process_frames())
        return True

    async def _start(self, packet, session_id):
        if not _v1(packet, {'type', 'version', 'session_id', 'revision'}):
            error = 'invalid_request'
        elif self.active is not None or session_id in self._seen_sessions or len(self._seen_sessions) >= MAX_SESSIONS:
            error = 'invalid_request'
        else:
            snapshot = self._snapshot()
            if snapshot is None:
                error = 'unavailable'
            elif not isinstance(packet['revision'], str) or packet['revision'] != snapshot.revision:
                error = 'configuration_changed'
            elif self._negotiated_revision != snapshot.revision:
                error = 'invalid_request'
            else:
                session = ObservationSession(session_id, snapshot)
                self.active = session
                self._seen_sessions.add(session_id)
                await self._send_session(session, self._event('observer_started', session_id))
                return
        await self.websocket.send_json(self._error(session_id, error))

    async def _process_frames(self):
        try:
            while self._pending is not None:
                session, content = self._pending
                self._pending = None
                await self._process_frame(session, content)
        except Exception:
            # The socket may close while the owner-bound result waits to be sent.
            self._revoke()
        finally:
            self._worker = None

    def _analyze(self, session, content):
        def before_dispatch():
            check_cancelled()
            if session.cancel.is_set() or not self._same_configuration(session):
                raise ExecutionCancelled('Observation is no longer current')

        before_dispatch()
        raw, mime_type = decode_frame(content)
        pipeline = ObserverPipeline(vision_service=_BoundVision(session.snapshot, before_dispatch))
        return pipeline.analyze(ObservationRequest(raw, mime_type, source_type='window'))

    async def _process_frame(self, session, content):
        if not self._current(session):
            return
        try:
            result = await call_agent(self.agent, lambda: self._analyze(session, content), session.cancel)
        except ExecutionCancelled:
            await self._invalidate_changed(session)
            return
        except ServiceError as error:
            error_type = error.error_type if error.error_type in _PUBLIC_VISION_ERRORS else 'provider_error'
            await self._send_session(session, self._error(session.session_id, error_type))
            return
        except Exception:
            await self._send_session(session, self._error(session.session_id, 'provider_error'))
            return
        if result.ok:
            description = re.sub(r'[\x00-\x1f\x7f]', ' ', result.description)[:1000]
            payload = self._event('observer_result', session.session_id, content=description, category=result.category)
        else:
            error_type = result.error_type if result.error_type in _PUBLIC_VISION_ERRORS else 'invalid_response'
            payload = self._error(session.session_id, error_type)
        await self._send_session(session, payload)
