from __future__ import annotations

import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Iterable, Iterator, Sequence

from core.vault.config import VaultConfig, describe_vault_config, load_vault_config
from core.vault.models import VaultContextDocument, VaultPage, VaultSearchResult


ATX_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
FRONTMATTER_TITLE = re.compile(r"^title\s*:\s*(.+?)\s*$", re.IGNORECASE)


class VaultError(Exception):
    error_type = "vault_error"


class VaultPathError(VaultError):
    error_type = "invalid_path"


class VaultAccessDeniedError(VaultError):
    error_type = "access_denied"


class VaultNotFoundError(VaultError):
    error_type = "not_found"


class VaultSectionError(VaultError):
    error_type = "invalid_section"


class VaultAdapter:
    def __init__(self, vault_config: VaultConfig | None = None):
        self.config = vault_config or load_vault_config()
        self.root = self.config.root.resolve()
        self._denied = {item.casefold() for item in self.config.denied}
        self._readable_dirs = {item.casefold() for item in self.config.readable_dirs}
        self._readable_files = {item.casefold() for item in self.config.readable_files}

    @staticmethod
    def _normalize_text(text: str) -> str:
        return unicodedata.normalize("NFKC", text).casefold()

    def _relative_parts(self, path: str, *, require_markdown: bool) -> tuple[str, ...]:
        if not isinstance(path, str) or not path.strip():
            raise VaultPathError("Vault path must be a non-empty string")
        raw = path.strip()
        windows_path = PureWindowsPath(raw)
        posix_path = PurePosixPath(raw.replace("\\", "/"))
        if windows_path.is_absolute() or windows_path.drive or posix_path.is_absolute():
            raise VaultPathError("Vault path must be relative")
        parts = tuple(part for part in posix_path.parts if part not in ("", "."))
        if not parts or any(part == ".." for part in parts):
            raise VaultPathError("Vault path cannot contain '..'")
        if any(part.casefold() in self._denied for part in parts):
            raise VaultAccessDeniedError("Vault path is inside a denied directory")
        if require_markdown and PurePosixPath(*parts).suffix.casefold() != ".md":
            raise VaultPathError("Vault access only supports .md files")
        return parts

    def _authorize_parts(self, parts: Sequence[str]) -> None:
        if len(parts) == 1:
            if parts[0].casefold() not in self._readable_files:
                raise VaultAccessDeniedError("Vault root file is not readable")
            return
        if parts[0].casefold() not in self._readable_dirs:
            raise VaultAccessDeniedError("Vault directory is not readable")

    def _resolved_target(self, parts: Sequence[str]) -> Path:
        target = (self.root / Path(*parts)).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise VaultPathError("Vault path resolves outside the configured root") from exc
        return target

    def _resolve_page(self, path: str, *, require_exists: bool = True) -> tuple[Path, str]:
        parts = self._relative_parts(path, require_markdown=True)
        self._authorize_parts(parts)
        target = self._resolved_target(parts)
        if require_exists:
            if not target.exists():
                raise VaultNotFoundError(f"Vault page does not exist: {'/'.join(parts)}")
            if not target.is_file():
                raise VaultPathError("Vault page must be a regular file")
        return target, PurePosixPath(*parts).as_posix()

    def _normalize_scopes(self, scopes: Sequence[str] | None) -> tuple[tuple[str, ...], ...] | None:
        if scopes is None:
            return None
        if isinstance(scopes, (str, bytes)) or not isinstance(scopes, Sequence):
            raise VaultPathError("Vault scopes must be a list of relative paths")
        normalized: list[tuple[str, ...]] = []
        for scope in scopes:
            parts = self._relative_parts(scope, require_markdown=False)
            if not (len(parts) == 1 and parts[0].casefold() in self._readable_dirs):
                self._authorize_parts(parts)
            self._resolved_target(parts)
            normalized.append(parts)
        return tuple(normalized)

    @staticmethod
    def _is_in_scopes(relative_path: str, scopes: tuple[tuple[str, ...], ...] | None) -> bool:
        if scopes is None:
            return True
        parts = PurePosixPath(relative_path).parts
        return any(parts[: len(scope)] == scope for scope in scopes)

    def _iter_markdown(self, scopes: tuple[tuple[str, ...], ...] | None) -> Iterator[tuple[Path, str]]:
        for root_file in sorted(self.config.readable_files, key=str.casefold):
            try:
                target, relative = self._resolve_page(root_file)
            except VaultError:
                continue
            if self._is_in_scopes(relative, scopes):
                yield target, relative

        for directory in sorted(self.config.readable_dirs, key=str.casefold):
            try:
                parts = self._relative_parts(directory, require_markdown=False)
                self._authorize_parts((*parts, "placeholder.md"))
                directory_path = self._resolved_target(parts)
            except VaultError:
                continue
            if not directory_path.is_dir():
                continue
            for current_root, dir_names, file_names in os.walk(directory_path, followlinks=False):
                dir_names[:] = sorted(
                    [name for name in dir_names if name.casefold() not in self._denied],
                    key=str.casefold,
                )
                for filename in sorted(file_names, key=str.casefold):
                    if Path(filename).suffix.casefold() != ".md":
                        continue
                    candidate = Path(current_root) / filename
                    try:
                        relative = candidate.resolve().relative_to(self.root).as_posix()
                        target, authorized_relative = self._resolve_page(relative)
                    except (OSError, VaultError, ValueError):
                        continue
                    if self._is_in_scopes(authorized_relative, scopes):
                        yield target, authorized_relative

    @staticmethod
    def _read_utf8(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise VaultError(f"Vault page is not valid UTF-8: {path.name}") from exc
        except OSError as exc:
            raise VaultError(f"Unable to read Vault page: {exc}") from exc

    @staticmethod
    def _page_title(text: str, fallback: str) -> str:
        lines = text.splitlines()
        if lines and lines[0].strip() == "---":
            for line in lines[1:101]:
                if line.strip() == "---":
                    break
                match = FRONTMATTER_TITLE.match(line)
                if match:
                    return match.group(1).strip().strip("\"'") or fallback
        for line in lines:
            match = ATX_HEADING.match(line)
            if match and len(match.group(1)) == 1:
                return match.group(2).strip() or fallback
        return fallback

    def status(self) -> dict[str, object]:
        """Report the resolved Vault root and the effective read boundary."""
        return describe_vault_config(self.config)

    def get_context(self) -> dict[str, list[dict[str, object]]]:
        documents: list[dict[str, object]] = []
        missing: list[dict[str, object]] = []
        for relative_path in self.config.context_files:
            try:
                page = self.read_page(relative_path)
            except VaultError as error:
                # A moved or freshly created Vault may not contain the optional
                # context pages yet; report them instead of breaking context assembly.
                missing.append({"path": relative_path, "reason": error.error_type})
                continue
            documents.append(
                VaultContextDocument(
                    path=page["path"],
                    content=page["content"],
                    truncated=page["truncated"],
                    total_chars=page["total_chars"],
                ).to_dict()
            )
        result: dict[str, list[dict[str, object]]] = {"documents": documents}
        if missing:
            result["missing"] = missing
        return result

    def read_page(
        self,
        path: str,
        heading: str | None = None,
        line_start: int | None = None,
    ) -> dict[str, object]:
        target, relative = self._resolve_page(path)
        text = self._read_utf8(target)
        lines = text.splitlines()
        selected_heading = ""
        heading_level = 0
        selection = "page"
        selected_line_start = 1 if lines else 0
        selected_line_end = len(lines)
        selected_text = text

        if heading is not None or line_start is not None:
            selected = self._select_section(lines, heading=heading, line_start=line_start)
            heading_index, heading_level, selected_heading, end_index = selected
            selection = "section"
            selected_line_start = heading_index + 1
            selected_line_end = end_index
            selected_text = "\n".join(lines[heading_index:end_index])

        total_chars = len(selected_text)
        truncated = total_chars > self.config.max_page_chars
        content = selected_text[: self.config.max_page_chars] if truncated else selected_text
        modified_at = datetime.fromtimestamp(target.stat().st_mtime, tz=timezone.utc).astimezone().isoformat()
        return VaultPage(
            path=relative,
            title=self._page_title(text, target.stem),
            heading=selected_heading,
            heading_level=heading_level,
            line_start=selected_line_start,
            line_end=selected_line_end,
            selection=selection,
            content=content,
            modified_at=modified_at,
            truncated=truncated,
            total_chars=total_chars,
        ).to_dict()

    @staticmethod
    def _headings(lines: Sequence[str]) -> list[tuple[int, int, str]]:
        headings: list[tuple[int, int, str]] = []
        for index, line in enumerate(lines):
            match = ATX_HEADING.match(line)
            if match:
                headings.append((index, len(match.group(1)), match.group(2).strip()))
        return headings

    def _select_section(
        self,
        lines: Sequence[str],
        heading: str | None,
        line_start: int | None,
    ) -> tuple[int, int, str, int]:
        if heading is not None and (not isinstance(heading, str) or not heading.strip()):
            raise VaultSectionError("Vault heading must be a non-empty string")
        if line_start is not None and (
            isinstance(line_start, bool) or not isinstance(line_start, int) or line_start <= 0
        ):
            raise VaultSectionError("Vault line_start must be a positive 1-based integer")

        headings = self._headings(lines)
        selected: tuple[int, int, str] | None = None
        if line_start is not None:
            selected = next((item for item in headings if item[0] == line_start - 1), None)
            if selected is None:
                raise VaultSectionError("Vault line_start does not point to an ATX heading")
            if heading is not None and self._normalize_text(selected[2]) != self._normalize_text(heading.strip()):
                raise VaultSectionError("Vault heading does not match the heading at line_start")
        elif heading is not None:
            normalized_heading = self._normalize_text(heading.strip())
            selected = next(
                (item for item in headings if self._normalize_text(item[2]) == normalized_heading),
                None,
            )
            if selected is None:
                raise VaultSectionError(f"Vault heading was not found: {heading}")
        else:
            raise VaultSectionError("Vault section requires heading or line_start")

        heading_index, heading_level, selected_heading = selected
        end_index = len(lines)
        for next_index, next_level, _ in headings:
            if next_index > heading_index and next_level <= heading_level:
                end_index = next_index
                break
        return heading_index, heading_level, selected_heading, end_index

    def _score_document(
        self,
        query: str,
        terms: Sequence[str],
        relative: str,
        text: str,
    ) -> VaultSearchResult | None:
        lines = text.splitlines()
        title = self._page_title(text, Path(relative).stem)
        filename = self._normalize_text(Path(relative).stem)
        normalized_title = self._normalize_text(title)
        normalized_text = self._normalize_text(text)
        headings = self._headings(lines)
        normalized_headings = [
            (line_index, level, heading, self._normalize_text(heading))
            for line_index, level, heading in headings
        ]

        score = 0
        if query in filename:
            score += 10
        score += min(6, 3 * sum(1 for term in terms if term in filename))
        if query in normalized_title:
            score += 8
        score += min(8, 4 * sum(1 for term in terms if term in normalized_title))

        best_heading_score = 0
        for _, _, _, normalized_heading in normalized_headings:
            heading_score = (8 if query in normalized_heading else 0) + min(
                10, 5 * sum(1 for term in terms if term in normalized_heading)
            )
            if heading_score > best_heading_score:
                best_heading_score = heading_score
        score += best_heading_score

        if query in normalized_text:
            score += 4
        matched_terms = {term for term in terms if term in normalized_text}
        score += min(5, len(matched_terms))
        if score <= 0 or not matched_terms and query not in normalized_text:
            return None

        best_line_index = 0
        best_line_score = -1
        for index, line in enumerate(lines):
            normalized_line = self._normalize_text(line)
            line_score = (6 if query in normalized_line else 0) + sum(
                1 for term in terms if term in normalized_line
            )
            if line_score > best_line_score:
                best_line_index = index
                best_line_score = line_score

        best_heading = ""
        best_heading_index = -1
        best_heading_level = 0
        for heading_index, level, heading in headings:
            if heading_index <= best_line_index:
                best_heading = heading
                best_heading_index = heading_index
                best_heading_level = level
            else:
                break
        snippet = " ".join(lines[best_line_index].strip().split()) if lines else ""
        if len(snippet) > 240:
            snippet = snippet[:237].rstrip() + "..."

        return VaultSearchResult(
            path=relative,
            title=title,
            heading=best_heading,
            heading_level=best_heading_level,
            line_start=(best_heading_index if best_heading_index >= 0 else best_line_index) + 1,
            match_line=best_line_index + 1,
            snippet=snippet,
            score=score,
        )

    def search(self, query: str, scopes: Sequence[str] | None = None, limit: int = 5) -> list[dict[str, object]]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Vault search query must be a non-empty string")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            raise ValueError("Vault search limit must be a positive integer")
        normalized_query = self._normalize_text(query).strip()
        terms = tuple(dict.fromkeys(term for term in normalized_query.split() if term))
        if not terms:
            terms = (normalized_query,)
        normalized_scopes = self._normalize_scopes(scopes)
        max_items = min(limit, self.config.max_results)

        results: list[VaultSearchResult] = []
        for target, relative in self._iter_markdown(normalized_scopes):
            text = self._read_utf8(target)
            result = self._score_document(normalized_query, terms, relative, text)
            if result is not None:
                results.append(result)
        results.sort(key=lambda item: (-item.score, item.path.casefold()))
        return [item.to_dict() for item in results[:max_items]]
