import asyncio
import base64
import edge_tts
import httpx
from config import config
from core.service_errors import ServiceError, service_error


class TTSService:
    def __init__(self):
        self.provider = config.TTS_PROVIDER
        self.gpt_sovits_url = config.GPT_SOVITS_URL
        self.edge_voice = config.EDGE_TTS_VOICE
        self.last_error = None

    async def _generate_audio_edge_with_retry(self, text):
        communicate = edge_tts.Communicate(text, self.edge_voice)
        audio = bytearray()
        async for chunk in communicate.stream():
            if chunk['type'] == 'audio':
                audio.extend(chunk['data'])
        return bytes(audio)

    async def _generate_audio_gpt_sovits_with_retry(self, text):
        async with httpx.AsyncClient() as client:
            response = await client.post(self.gpt_sovits_url,
                json={'text': text, 'text_lang': 'zh'}, timeout=60.0)
            response.raise_for_status()
            return response.content

    async def text_to_speech(self, text):
        # Only the explicitly configured provider receives text.
        if self.provider not in ('edge', 'gpt-sovits'):
            raise ServiceError('tts', 'not_configured')
        generate = (self._generate_audio_gpt_sovits_with_retry
                    if self.provider == 'gpt-sovits' else self._generate_audio_edge_with_retry)
        for attempt in range(1, 4):
            try:
                audio = await generate(text)
                if not audio:
                    raise ServiceError('tts', 'invalid_response')
                self.last_error = None
                return base64.b64encode(audio).decode('ascii')
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                error = service_error('tts', exc, attempts=attempt)
                self.last_error = error.error_type
                if not error.retryable or attempt == 3:
                    raise error from None
                await asyncio.sleep(.25 * 2 ** (attempt - 1))
