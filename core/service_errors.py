"""Public provider errors and bounded retries; never expose provider exception text."""
import time
import httpx
import aiohttp
from core.runtime import ExecutionCancelled, check_cancelled


_MESSAGES = {
    'not_configured': '服务尚未配置，请检查设置。',
    'authentication': '服务鉴权失败，请检查凭据。',
    'bad_request': '服务请求参数无效，请检查配置。',
    'timeout': '服务请求超时，请稍后重试。',
    'connection': '服务连接失败，请检查网络。',
    'rate_limited': '服务请求过于频繁，请稍后重试。',
    'unavailable': '服务暂时不可用，请稍后重试。',
    'invalid_response': '服务返回了无效结果。',
    'invalid_image': '图片无法解码，请重新选择有效图片。',
    'decoder_unavailable': '图片解码依赖不可用。',
    'provider_error': '服务调用失败，请检查服务状态。',
    'tool_loop_exception': '工具决策失败，本次生成已停止。',
}


class ServiceError(Exception):
    def __init__(self, service, error_type, *, retryable=False, partial=False, attempts=1):
        self.service = service
        self.error_type = error_type
        self.message = _MESSAGES.get(error_type, _MESSAGES['provider_error'])
        self.partial = bool(partial)
        self.retryable = bool(retryable) and not self.partial
        self.attempts = max(1, min(3, attempts))
        super().__init__(self.message)

    def to_dict(self):
        return dict(service=self.service, error_type=self.error_type, message=self.message,
                    retryable=self.retryable, partial=self.partial, attempts=self.attempts)


def service_error(service, error, *, partial=False, attempts=1):
    if isinstance(error, ExecutionCancelled):
        raise error
    if isinstance(error, ServiceError):
        return ServiceError(error.service, error.error_type, retryable=error.retryable,
                            partial=partial or error.partial, attempts=max(attempts, error.attempts))
    status = getattr(error, 'status_code', None)
    if status is None and isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
    if status is None and isinstance(error, aiohttp.ClientResponseError):
        status = error.status
    if status in (401, 403):
        kind, retryable = 'authentication', False
    elif status == 429:
        kind, retryable = 'rate_limited', True
    elif status == 408:
        kind, retryable = 'timeout', True
    elif isinstance(status, int) and 500 <= status <= 599:
        kind, retryable = 'unavailable', True
    elif isinstance(status, int) and 400 <= status <= 499:
        kind, retryable = 'bad_request', False
    elif isinstance(error, (TimeoutError, httpx.TimeoutException)) or type(error).__name__ == 'APITimeoutError':
        kind, retryable = 'timeout', True
    elif isinstance(error, (ConnectionError, httpx.NetworkError, aiohttp.ClientConnectionError)) or type(error).__name__ == 'APIConnectionError':
        kind, retryable = 'connection', True
    else:
        kind, retryable = 'provider_error', False
    return ServiceError(service, kind, retryable=retryable, partial=partial, attempts=attempts)


def retry_call(service, callback):
    for attempt in range(1, 4):
        check_cancelled()
        try:
            value = callback()
            check_cancelled()
            return value
        except ExecutionCancelled:
            raise
        except Exception as exc:
            error = service_error(service, exc, attempts=attempt)
            if not error.retryable or attempt == 3:
                raise error from None
            time.sleep(.25 * 2 ** (attempt - 1))


def close_service(service):
    client = getattr(service, 'client', None) if service is not None else None
    close = getattr(client, 'close', None) if client is not None else None
    if callable(close):
        try:
            close()
        except Exception:
            pass
