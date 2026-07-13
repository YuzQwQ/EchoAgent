from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from config import config

try:
    from firecrawl import Firecrawl
except ImportError:  # pragma: no cover - exercised through the dependency error path
    Firecrawl = None


class FirecrawlError(Exception):
    error_type = "firecrawl_error"


class FirecrawlConfigurationError(FirecrawlError):
    error_type = "configuration_error"


class FirecrawlValidationError(FirecrawlError):
    error_type = "invalid_argument"


class FirecrawlProviderError(FirecrawlError):
    error_type = "provider_error"


class FirecrawlContentError(FirecrawlError):
    error_type = "no_content"


class FirecrawlAdapter:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        api_url: str | None = None,
        timeout_seconds: float | None = None,
        max_results: int | None = None,
        max_page_chars: int | None = None,
        client_factory: Callable[..., Any] | None = None,
    ):
        self.api_key = (api_key if api_key is not None else config.FIRECRAWL_API_KEY).strip()
        self.api_url = (api_url if api_url is not None else config.FIRECRAWL_API_URL).strip()
        self.timeout_seconds = float(
            timeout_seconds if timeout_seconds is not None else config.FIRECRAWL_TIMEOUT_SECONDS
        )
        self.max_results = max(
            1,
            int(max_results if max_results is not None else config.FIRECRAWL_MAX_SEARCH_RESULTS),
        )
        self.max_page_chars = max(
            1,
            int(max_page_chars if max_page_chars is not None else config.FIRECRAWL_MAX_PAGE_CHARS),
        )
        self._client_factory = client_factory or Firecrawl
        self._client_instance: Any | None = None

    def _client(self):
        if not self.api_key:
            raise FirecrawlConfigurationError(
                "Firecrawl is not configured. Set FIRECRAWL_API_KEY before using web tools."
            )
        if self._client_factory is None:
            raise FirecrawlConfigurationError(
                "The firecrawl-py dependency is unavailable. Install the backend requirements."
            )
        if not self.api_url:
            raise FirecrawlConfigurationError("FIRECRAWL_API_URL cannot be empty.")
        if self._client_instance is None:
            try:
                self._client_instance = self._client_factory(
                    api_key=self.api_key,
                    api_url=self.api_url,
                    timeout=self.timeout_seconds,
                )
            except Exception as error:
                raise FirecrawlConfigurationError(
                    f"Firecrawl client could not be initialized: {self._safe_provider_message(error)}"
                ) from error
        return self._client_instance

    @staticmethod
    def _read(value: Any, key: str, default: Any = None) -> Any:
        if isinstance(value, dict):
            return value.get(key, default)
        return getattr(value, key, default)

    @classmethod
    def _metadata(cls, value: Any) -> dict[str, Any]:
        metadata = cls._read(value, "metadata", {})
        if isinstance(metadata, dict):
            return metadata
        model_dump = getattr(metadata, "model_dump", None)
        if callable(model_dump):
            dumped = model_dump(exclude_none=True)
            return dumped if isinstance(dumped, dict) else {}
        return {}

    def _safe_provider_message(self, error: Exception) -> str:
        message = str(error).strip() or error.__class__.__name__
        if self.api_key:
            message = message.replace(self.api_key, "[redacted]")
        message = re.sub(r"(?i)bearer\s+[^\s,;]+", "Bearer [redacted]", message)
        message = re.sub(r"\bfc-[A-Za-z0-9_-]{8,}\b", "[redacted]", message)
        message = re.sub(
            r"(?i)(api[_ -]?key\s*[:=]\s*)[^\s,;]+",
            r"\1[redacted]",
            message,
        )
        return message[:500]

    @staticmethod
    def _bounded_text(value: Any, limit: int) -> str:
        text = str(value or "").strip()
        return text if len(text) <= limit else text[:limit] + "..."

    @staticmethod
    def validate_public_url(url: str) -> str:
        if not isinstance(url, str) or not url.strip():
            raise FirecrawlValidationError("URL must be a non-empty string.")
        candidate = url.strip()
        if len(candidate) > 2048:
            raise FirecrawlValidationError("URL is too long.")
        try:
            parsed = urlsplit(candidate)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError as error:
            raise FirecrawlValidationError("URL is malformed.") from error
        if parsed.scheme.lower() not in {"http", "https"} or not hostname:
            raise FirecrawlValidationError("Only absolute HTTP or HTTPS URLs are supported.")
        if parsed.username is not None or parsed.password is not None:
            raise FirecrawlValidationError("URLs containing credentials are not supported.")
        lowered_host = hostname.rstrip(".").casefold()
        if lowered_host == "localhost" or lowered_host.endswith(".localhost") or lowered_host.endswith(".local"):
            raise FirecrawlValidationError("Local network URLs are not supported.")
        try:
            address = ipaddress.ip_address(lowered_host.strip("[]"))
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise FirecrawlValidationError("Private or local network addresses are not supported.")
        netloc = hostname
        if ":" in hostname and not hostname.startswith("["):
            netloc = f"[{hostname}]"
        if port is not None:
            netloc = f"{netloc}:{port}"
        return urlunsplit((parsed.scheme.lower(), netloc, parsed.path or "", parsed.query, ""))

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        if not isinstance(query, str) or not query.strip():
            raise FirecrawlValidationError("Search query must be a non-empty string.")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise FirecrawlValidationError("Search limit must be a positive integer.")
        effective_limit = min(limit, self.max_results)
        try:
            response = self._client().search(
                query.strip(),
                sources=["web"],
                limit=effective_limit,
            )
        except FirecrawlError:
            raise
        except Exception as error:
            raise FirecrawlProviderError(
                f"Firecrawl search failed: {self._safe_provider_message(error)}"
            ) from error

        web_results = self._read(response, "web", []) or []
        normalized: list[dict[str, str]] = []
        for item in list(web_results)[:effective_limit]:
            metadata = self._metadata(item)
            url = self._read(item, "url") or metadata.get("source_url") or metadata.get("url")
            if not url:
                continue
            normalized.append(
                {
                    "title": self._bounded_text(
                        self._read(item, "title") or metadata.get("title"), 300
                    ),
                    "url": str(url),
                    "description": self._bounded_text(
                        self._read(item, "description")
                        or self._read(item, "snippet")
                        or metadata.get("description"),
                        1000,
                    ),
                }
            )
        return {
            "query": query.strip(),
            "requested_limit": limit,
            "effective_limit": effective_limit,
            "count": len(normalized),
            "results": normalized,
        }

    def scrape(self, url: str) -> dict[str, Any]:
        validated_url = self.validate_public_url(url)
        try:
            document = self._client().scrape(
                validated_url,
                formats=["markdown"],
                only_main_content=True,
                remove_base64_images=True,
            )
        except FirecrawlError:
            raise
        except Exception as error:
            raise FirecrawlProviderError(
                f"Firecrawl scrape failed: {self._safe_provider_message(error)}"
            ) from error

        markdown = str(self._read(document, "markdown", "") or "").strip()
        if not markdown:
            raise FirecrawlContentError("Firecrawl returned no readable Markdown for this page.")
        original_char_count = len(markdown)
        truncated = original_char_count > self.max_page_chars
        if truncated:
            markdown = markdown[: self.max_page_chars]
        metadata = self._metadata(document)
        effective_url = metadata.get("source_url") or metadata.get("url") or validated_url
        return {
            "url": str(effective_url),
            "requested_url": validated_url,
            "title": self._bounded_text(metadata.get("title") or metadata.get("og_title"), 300),
            "description": self._bounded_text(
                metadata.get("description") or metadata.get("og_description"), 1000
            ),
            "markdown": markdown,
            "char_count": len(markdown),
            "original_char_count": original_char_count,
            "truncated": truncated,
        }
