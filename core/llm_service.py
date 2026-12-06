from openai import OpenAI
from typing import Generator, List, Dict, Any, Optional
from config import config
from core.runtime import ExecutionCancelled, check_cancelled
from core.service_errors import ServiceError, retry_call, service_error
import time


class LLMService:
    def __init__(self):
        self.client = None
        if config.LLM_API_KEY:
            self.client = OpenAI(api_key=config.LLM_API_KEY, base_url=config.LLM_BASE_URL,
                                 timeout=config.LLM_TIMEOUT_SECONDS, max_retries=0)
        self.model = config.LLM_MODEL
        self.last_error = None

    def _call(self, request):
        try:
            result = retry_call('llm', request)
        except ServiceError as error:
            self.last_error = error.error_type
            raise
        self.last_error = None
        return result

    def _require_client(self):
        if self.client is None:
            raise ServiceError('llm', 'not_configured')

    def chat_completion_with_tools(self, messages, tools=None, tool_choice=None):
        self._require_client()
        def request():
            response = self.client.chat.completions.create(
                model=self.model, messages=messages, tools=tools or None,
                tool_choice=tool_choice or None, stream=False)
            if not response.choices or response.choices[0].message is None:
                raise ServiceError('llm', 'invalid_response')
            message = response.choices[0].message
            if not getattr(message, 'tool_calls', None) and not (isinstance(message.content, str) and message.content.strip()):
                raise ServiceError('llm', 'invalid_response')
            return message
        return self._call(request)

    def chat_completion(self, messages: List[Dict[str, str]]) -> str:
        self._require_client()
        return self._chat_completion_request(messages)

    def _chat_completion_request(self, messages):
        def request():
            response = self.client.chat.completions.create(
                model=self.model, messages=messages, stream=False)
            if not response.choices or not isinstance(response.choices[0].message.content, str):
                raise ServiceError('llm', 'invalid_response')
            return response.choices[0].message.content
        return self._call(request)

    def chat_stream(self, messages: List[Dict[str, str]], trace_id: Optional[str] = None,
                    *, raise_errors: bool = True) -> Generator[str, None, None]:
        # raise_errors remains accepted for existing summary callers. All failures
        # now propagate; error strings are never model output.
        self._require_client()
        emitted = False
        for attempt in range(1, 4):
            check_cancelled()
            response = None
            try:
                response = self.client.chat.completions.create(
                    model=self.model, messages=messages, stream=True)
                for chunk in response:
                    check_cancelled()
                    if chunk.choices:
                        content = chunk.choices[0].delta.content
                        if content:
                            if not isinstance(content, str):
                                raise ServiceError('llm', 'invalid_response')
                            emitted = True
                            yield content
                check_cancelled()
                if not emitted:
                    raise ServiceError('llm', 'invalid_response')
                self.last_error = None
                return
            except ExecutionCancelled:
                raise
            except Exception as exc:
                error = service_error('llm', exc, partial=emitted, attempts=attempt)
                self.last_error = error.error_type
                if not error.retryable or attempt == 3:
                    raise error from None
            finally:
                if response is not None:
                    close = getattr(response, 'close', None)
                    if callable(close):
                        try:
                            close()
                        except Exception:
                            pass
            time.sleep(.25 * 2 ** (attempt - 1))
