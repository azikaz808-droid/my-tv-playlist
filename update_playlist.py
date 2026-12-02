#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""update_playlist.py — собирает чистый IPTV-плейлист для Televizo.

Пайплайн:
    1. скачать исходные M3U-источники (потоком, без загрузки в память целиком);
    2. разобрать записи построчно (#EXTINF, #EXTGRP, #EXTVLCOPT, URL);
    3. нормализовать названия и сгруппировать варианты одного канала;
    4. проверить каждый уникальный URL: A (HEAD/GET) -> B (первые КБ контента)
       -> C (ffprobe, если доступен);
    5. выбрать лучший рабочий вариант канала (приоритет источника, затем
       разрешение, затем latency);
    6. записать my_tv_clean.m3u (UTF-8 без BOM, LF) и playlist_report.txt.

Источники по умолчанию: Dimonovich (основной) + iptv-org (категория sports).
Первый --input-url считается основным: при совпадении нормализованных имён
канал берётся из него, спортивный добавляет только то, чего в основном нет.

Примеры:
    python update_playlist.py --limit 50
    python update_playlist.py --dry-run
    python update_playlist.py --input-url https://a.m3u,https://b.m3u
    python update_playlist.py --input-url https://a.m3u --input-url https://b.m3u
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import aiohttp
import requests
from tqdm import tqdm

DEFAULT_INPUT_URLS: tuple[str, ...] = (
    "http://raw.githubusercontent.com/Dimonovich/TV/Dimonovich/FREE/TV",  # основной
    "https://iptv-org.github.io/iptv/categories/sports.m3u",             # спорт
)
IPTVORG_EPG = "https://iptv-org.github.io/epg/guides/all.xml"
DEFAULT_OUTPUT = "my_tv_clean.m3u"
DEFAULT_REPORT = "playlist_report.txt"

USER_AGENT = "VLC/3.0.20 LibVLC/3.0.20"

MIN_SEGMENT_BYTES = 4096
MANIFEST_LIMIT = 512 * 1024
CHUNK_SEGMENT = 32 * 1024
CHUNK_TS = 64 * 1024
CHUNK_OTHER = 32 * 1024

BASIC_TIMEOUT = 4.0
RETRY_TIMEOUT = 6.0

FFPROBE_RW_TIMEOUT_US = "5000000"
FFPROBE_HARD_TIMEOUT = 8.0
FFPROBE_MAX_CONCURRENCY = 16

DEAD_MARKERS = ("#EXT-X-ERROR", "stream not found", "offline", "no signal")


# --------------------------------------------------------------------------
# Модель данных
# --------------------------------------------------------------------------
@dataclass
class Channel:
    name: str
    attrs: dict[str, str]
    extgrp: str
    vlcopts: list[str]
    url: str
    index: int
    key: str = ""
    resolution: int = 0
    source_index: int = 0
    source_label: str = ""

    @property
    def group(self) -> str:
        return (self.attrs.get("group-title") or self.extgrp or "").strip()


@dataclass
class SourceStat:
    """Сводка по одному источнику для отчёта."""
    index: int
    url: str
    records: int = 0
    unique_urls: int = 0
    unique_names: int = 0
    error: str = ""

    @property
    def title(self) -> str:
        names = {0: "основной", 1: "спорт (iptv-org)"}
        return names.get(self.index, f"источник {self.index + 1}")


@dataclass
class Check:
    url: str
    ok: bool = False
    stage: str = "A"
    reason: str = ""
    latency_ms: float = 0.0
    height: int = 0
    retried: bool = False
    retryable: bool = False


class FatalError(RuntimeError):
    """Ошибка, после которой продолжать нет смысла — код возврата 1."""


class ProbeError(Exception):
    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


# --------------------------------------------------------------------------
# Текст и названия
# --------------------------------------------------------------------------
_ATTR_RE = re.compile(r'([A-Za-z0-9_\-]+)\s*=\s*"([^"]*)"')
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_WS_RE = re.compile(r"\s+")
_LEAD_SYM_RE = re.compile(r"^[^0-9a-zа-яё]+")

# Пометки качества, которые не должны мешать склейке вариантов одного канала.
_QUALITY_RE = re.compile(
    r"(?i)(?<![0-9a-zа-яё])(?:"
    r"full\s*hd|ultra\s*hd|fhd|uhd|hd|sd|"
    r"[48]k|"
    r"(?:2160|1440|1080|720|576|480)\s*p|"
    r"(?:25|30|50|60)\s*fps|"
    r"hevc|h\.?265|x265|h\.?264|x264|avc"
    r")(?![0-9a-zа-яё])"
)
_SEP_RE = re.compile(r"[!?|•·:;,/\\\-–—_.+*#№«»\"'()\[\]{}<>]+")
_NUM_RES_RE = re.compile(r"(?<!\d)(2160|1440|1080|720|576|480)(?!\d)")
_HD_RES_RE = re.compile(r"(?<![0-9a-zа-яё])(hd)(?![0-9a-zа-яё])")
_4K_RES_RE = re.compile(r"(?<![0-9a-zа-яё])(4k|uhd)(?![0-9a-zа-яё])")
_8K_RES_RE = re.compile(r"(?<![0-9a-zа-яё])8k(?![0-9a-zа-яё])")


def clean_text(value: str) -> str:
    """Убирает BOM, управляющие символы и лишние пробелы."""
    text = (value or "").replace("\ufeff", "")
    text = _CTRL_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def escape_attr(value: str) -> str:
    return value.replace('"', "'").replace("\n", " ").replace("\r", " ")


def normalize_name(name: str) -> str:
    """Ключ дедупликации: без регистра, пометок качества и разделителей."""
    text = (name or "").casefold().replace("ё", "е")
    text = _QUALITY_RE.sub(" ", text)
    text = _SEP_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def sort_key(text: str) -> str:
    """Ключ сортировки: регистр и ведущие служебные символы/эмодзи не важны."""
    return _LEAD_SYM_RE.sub("", (text or "").casefold())


def parse_resolution(*texts: str) -> int:
    """Высота кадра из названия: 1080p, FHD, HD, 4K, UHD и т.п. (0 — неизвестно)."""
    text = " ".join(part for part in texts if part).casefold()
    match = _NUM_RES_RE.search(text)
    if match:
        return int(match.group(1))
    if _8K_RES_RE.search(text):
        return 4320
    if _4K_RES_RE.search(text):
        return 2160
    if "fhd" in text or "full hd" in text:
        return 1080
    if _HD_RES_RE.search(text):
        return 720
    return 0


# --------------------------------------------------------------------------
# Парсинг M3U
# --------------------------------------------------------------------------
def _split_extinf(body: str) -> tuple[str, str]:
    """Делит строку EXTINF на часть с атрибутами и название (запятая вне кавычек)."""
    in_quotes = False
    for index, char in enumerate(body):
        if char == '"':
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
            return body[:index], body[index + 1:].strip()
    return body, ""


def parse_playlist(lines, limit: int | None = None, source_index: int = 0,
                   source_label: str = ""):
    """Потоково читает строки M3U. Возвращает (список каналов, атрибуты шапки).

    `limit` ограничивает число записей каждого источника отдельно (быстрый тест).
    """
    channels: list[Channel] = []
    header_attrs: dict[str, str] = {}
    pending_attrs: dict[str, str] | None = None
    pending_title = ""
    extgrp = ""
    vlcopts: list[str] = []

    for raw in lines:
        line = raw.strip()
        if line.startswith("\ufeff"):
            line = line.lstrip("\ufeff").strip()
        if not line:
            continue

        if line.startswith("#EXTM3U"):
            header_attrs.update(dict(_ATTR_RE.findall(line)))
            continue
        if line.startswith("#EXTINF:"):
            head, title = _split_extinf(line[len("#EXTINF:"):])
            pending_attrs = dict(_ATTR_RE.findall(head))
            pending_title = title
            extgrp = ""
            vlcopts = []
            continue
        if line.startswith("#EXTGRP:"):
            extgrp = line[len("#EXTGRP:"):].strip()
            continue
        if line.startswith("#EXTVLCOPT:"):
            vlcopts.append(line[len("#EXTVLCOPT:"):].strip())
            continue
        if line.startswith("#"):
            continue
        if pending_attrs is None:
            continue

        attrs = pending_attrs
        title = clean_text(pending_title) or clean_text(attrs.get("tvg-name", ""))
        if not title:
            title = f"Канал {len(channels) + 1}"

        channel = Channel(
            name=title,
            attrs=attrs,
            extgrp=extgrp,
            vlcopts=list(vlcopts),
            url=line,
            index=len(channels),
            source_index=source_index,
            source_label=source_label,
        )
        channel.key = (
            normalize_name(title)
            or normalize_name(attrs.get("tvg-name", ""))
            or f"url:{line.casefold()}"
        )
        channel.resolution = parse_resolution(title, attrs.get("tvg-name", ""))
        channels.append(channel)

        pending_attrs = None
        pending_title = ""
        extgrp = ""
        vlcopts = []

        if limit is not None and len(channels) >= limit:
            break

    return channels, header_attrs


# --------------------------------------------------------------------------
# Скачивание
# --------------------------------------------------------------------------
def download_playlist(url: str, dest_dir: str, name: str = "source") -> Path:
    """Скачивает источник потоком на диск (2 попытки)."""
    dest = Path(dest_dir) / f"{name}.m3u"
    last_error = ""
    for attempt in (1, 2):
        try:
            with requests.get(
                url,
                headers={"User-Agent": USER_AGENT},
                stream=True,
                timeout=(15, 120),
                allow_redirects=True,
            ) as response:
                response.raise_for_status()
                total = int(response.headers.get("Content-Length") or 0)
                with open(dest, "wb") as handle, tqdm(
                    total=total or None,
                    unit="B",
                    unit_scale=True,
                    desc=f"Скачивание {name}",
                    ncols=80,
                ) as bar:
                    for chunk in response.iter_content(chunk_size=128 * 1024):
                        if not chunk:
                            continue
                        handle.write(chunk)
                        if total:
                            bar.update(len(chunk))
                    if not total:
                        bar.update(0)
            return dest
        except (requests.RequestException, OSError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt == 1:
                time.sleep(2.0)
    raise FatalError(f"не удалось скачать исходный плейлист {url} — {last_error}")


# --------------------------------------------------------------------------
# Проверка потоков
# --------------------------------------------------------------------------
def _make_ssl_context() -> ssl.SSLContext:
    # Проверяем доступность потока, а не подлинность сертификата: IPTV-хосты
    # часто отдают самоподписанные сертификаты.
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def _timeout(total: float) -> aiohttp.ClientTimeout:
    return aiohttp.ClientTimeout(total=total, connect=min(total, 4.0), sock_read=total)


def _probe_url(url: str) -> str:
    return url.replace(" ", "%20").replace("\t", "%09")


def _is_playlist(url: str, ctype: str) -> bool:
    if "mpegurl" in (ctype or "").casefold():
        return True
    path = url.split("?", 1)[0].split("#", 1)[0].casefold()
    return path.endswith((".m3u8", ".m3u"))


def _chunk_size(url: str) -> int:
    path = url.split("?", 1)[0].casefold()
    return CHUNK_TS if path.endswith((".ts", ".mp4")) else CHUNK_OTHER


async def _fetch_part(session, url, nbytes, timeout, ranged=True):
    """Читает не более nbytes контента. Возвращает (data, status, ctype)."""
    headers = {"Range": f"bytes=0-{nbytes - 1}"} if ranged else {}
    deadline = time.perf_counter() + timeout
    try:
        async with session.get(
            url,
            headers=headers,
            allow_redirects=True,
            timeout=_timeout(timeout),
        ) as response:
            status = response.status
            ctype = response.headers.get("Content-Type", "") or ""
            if status >= 400:
                return None, status, ctype

            # read(n) отдаёт столько байт, сколько уже пришло, поэтому копим
            # кусками: живой поток не успевает отдать 32 КБ за один вызов.
            buffer = bytearray()
            while len(buffer) < nbytes:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    raise ProbeError("таймаут чтения потока", retryable=True)
                chunk = await asyncio.wait_for(
                    response.content.read(min(16384, nbytes - len(buffer))),
                    timeout=remaining,
                )
                if not chunk:
                    break
                buffer.extend(chunk)
            return bytes(buffer), status, ctype
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as exc:
        raise ProbeError(f"сеть: {type(exc).__name__}", retryable=True) from exc


async def _a_stage(session, url, timeout):
    """Шаг A: HEAD, при отказе — GET. Возвращает (status, ctype, final_url, latency_ms, reason)."""
    start = time.perf_counter()
    status = None
    ctype = ""
    final_url = url
    reason = ""

    try:
        async with session.head(url, allow_redirects=True, timeout=_timeout(timeout)) as response:
            status = response.status
            ctype = response.headers.get("Content-Type", "") or ""
            final_url = str(response.url)
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as exc:
        reason = f"HEAD: {type(exc).__name__}"

    # Часть CDN не понимает HEAD или отдаёт на него 403 — пробуем GET.
    if status is None or status in (400, 401, 403, 405, 406, 501, 502, 503):
        try:
            async with session.get(url, allow_redirects=True, timeout=_timeout(timeout)) as response:
                status = response.status
                ctype = response.headers.get("Content-Type", "") or ""
                final_url = str(response.url)
            reason = ""
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as exc:
            status = None
            reason = "; ".join(part for part in (reason, f"{type(exc).__name__}: {exc}") if part)

    latency = (time.perf_counter() - start) * 1000
    return status, ctype, final_url, latency, reason


def _first_variant(text: str) -> tuple[str | None, int]:
    """Первый вариант из master-плейлиста и его высота из RESOLUTION."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if not line.startswith("#EXT-X-STREAM-INF"):
            continue
        attrs = dict(_ATTR_RE.findall(line))
        height = 0
        match = re.search(r"(\d+)\s*[xх]\s*(\d+)", attrs.get("RESOLUTION", ""))
        if match:
            height = int(match.group(2))
        for following in lines[index + 1:index + 6]:
            candidate = following.strip()
            if candidate and not candidate.startswith("#"):
                return candidate, height
    return None, 0


def _first_segment(text: str) -> str | None:
    for line in text.splitlines():
        candidate = line.strip()
        if candidate and not candidate.startswith("#"):
            return candidate
    return None


async def _playlist_target(session, url, timeout, depth=0):
    """Возвращает (URL сегмента, высота из RESOLUTION). Для m3u8 — первый вариант."""
    data, status, ctype = await _fetch_part(session, url, MANIFEST_LIMIT, timeout, ranged=False)
    if data is None:
        raise ProbeError(f"плейлист: HTTP {status}", retryable=status >= 500 or status == 429)
    if "text/html" in (ctype or "").casefold():
        raise ProbeError("плейлист: вместо манифеста пришёл text/html")

    text = data.decode("utf-8", "replace")
    if "#EXT-X-ERROR" in text:
        raise ProbeError("плейлист содержит #EXT-X-ERROR")
    if not text.lstrip().startswith("#EXTM3U"):
        return url, 0  # не плейлист — проверяем как обычный поток

    variant, height = _first_variant(text)
    if variant:
        target = urljoin(url, variant)
        if depth < 1 and _is_playlist(target, ""):
            nested, nested_height = await _playlist_target(session, target, timeout, depth + 1)
            return nested, nested_height or height
        return target, height

    segment = _first_segment(text)
    if segment:
        return urljoin(url, segment), 0
    raise ProbeError("плейлист без вариантов и сегментов")


async def _b_stage(session, url, ctype, timeout) -> int:
    """Шаг B: первые КБ сегмента/потока. Возвращает высоту из манифеста (0 — нет)."""
    height = 0
    if _is_playlist(url, ctype):
        target, height = await _playlist_target(session, url, timeout)
        data, status, seg_ctype = await _fetch_part(session, target, CHUNK_SEGMENT, timeout, ranged=True)
    else:
        data, status, seg_ctype = await _fetch_part(session, url, _chunk_size(url), timeout, ranged=True)

    if data is None:
        raise ProbeError(f"сегмент: HTTP {status}", retryable=status >= 500 or status == 429)
    if "text/html" in (seg_ctype or "").casefold():
        raise ProbeError("вместо потока пришёл text/html")
    if len(data) < MIN_SEGMENT_BYTES:
        raise ProbeError(f"мало данных: {len(data)} Б")

    low = data.decode("latin-1", "replace").casefold().lstrip()
    if low.startswith(("<!doctype", "<html")):
        raise ProbeError("вместо потока пришёл HTML")
    for marker in DEAD_MARKERS:
        if marker.casefold() in low:
            raise ProbeError(f"маркер заглушки «{marker}»")

    return height


class FfprobeRunner:
    """Шаг C: ffprobe с жёстким таймаутом на сам процесс.

    `asyncio.create_subprocess_exec` в этой среде падает с WinError 5 (sandbox
    запрещает ему создавать процесс), поэтому запуск идёт через subprocess.run
    в пуле потоков: его `timeout` жёстко убивает дочерний процесс (proc.kill()),
    а `-rw_timeout` страхует от зависшего сокета на стороне ffprobe.
    """

    def __init__(self, path: str, limit: int = FFPROBE_MAX_CONCURRENCY) -> None:
        self.path = path
        self.disabled = not bool(path)
        self.reason = "" if path else "не найден"
        self.unverified = 0  # ffprobe не смог проверить (TLS, самоподписанный серт, сеть)
        self._limit = max(1, limit)
        self._sem: asyncio.Semaphore | None = None
        self._tls_flag = True

    def status(self) -> str:
        if not self.path:
            return "не найден (A+B)"
        if self.disabled:
            return "не запускается (A+B)"
        if self.unverified:
            return f"доступен, не проверено: {self.unverified}"
        return "доступен"

    def _run(self, url: str) -> tuple[int, str, str]:
        command = [
            self.path,
            "-v", "error",
            "-rw_timeout", FFPROBE_RW_TIMEOUT_US,
        ]
        if self._tls_flag:
            command += ["-tls_verify", "0"]  # ffmpeg/OpenSSL; schannel это игнорирует
        command += [
            "-user_agent", USER_AGENT,       # часть хостов блокирует UA «Lavf/...»
            "-show_entries", "stream=codec_type",
            "-of", "csv=p=0",
            url,
        ]
        completed = subprocess.run(command, capture_output=True, timeout=FFPROBE_HARD_TIMEOUT)
        stderr = completed.stderr.decode("utf-8", "replace")
        if completed.returncode != 0 and self._tls_flag and "unrecognized option" in stderr.casefold():
            self._tls_flag = False  # старый ffmpeg без -tls_verify
            return self._run(url)
        return completed.returncode, completed.stdout.decode("utf-8", "replace"), stderr

    def _semaphore(self) -> asyncio.Semaphore:
        if self._sem is None:
            self._sem = asyncio.Semaphore(self._limit)
        return self._sem

    async def check(self, url: str) -> tuple[bool, str]:
        """(True, "") — живой, либо ffprobe не смог проверить; (False, причина) — мёртв."""
        if self.disabled:
            return True, ""

        loop = asyncio.get_running_loop()
        async with self._semaphore():
            try:
                code, stdout, stderr = await loop.run_in_executor(None, self._run, url)
            except subprocess.TimeoutExpired:
                self.unverified += 1
                return True, ""
            except (OSError, ValueError) as exc:
                self.disabled = True
                self.reason = f"{type(exc).__name__}: {exc}"
                print(f"ВНИМАНИЕ: ffprobe не запускается ({self.reason}) — шаг C отключён",
                      file=sys.stderr)
                return True, ""

        kinds = set()
        for line in stdout.splitlines():
            kind = line.strip().split(",")[0].strip().casefold()
            if kind in ("audio", "video"):
                kinds.add(kind)
        if kinds:
            return True, ""
        if code == 0:
            return False, "ffprobe: нет потоков audio/video"

        # Ненулевой код — ffprobe не смог открыть поток. Причины бывают
        # «инфраструктурные» (TLS, сеть в песочнице, неподдерживаемый протокол):
        # тогда шаги A+B уже доказали живость, и убивать канал нельзя.
        low = stderr.casefold()
        infra = ("certificate", "tls", "ssl", "i/o error", "protocol not found",
                 "option not found", "permission denied", "operation not permitted",
                 "error opening input", "invalid argument")
        if any(token in low for token in infra):
            self.unverified += 1
            return True, ""

        first = next((line for line in reversed(stderr.strip().splitlines()) if line.strip()), "")
        return False, f"ffprobe: {first[:160]}"


async def _attempt(session, url, timeout, ffprobe: FfprobeRunner) -> Check:
    probe_url = _probe_url(url)
    status, ctype, final_url, latency, reason = await _a_stage(session, probe_url, timeout)

    if status is None:
        return Check(url=url, ok=False, stage="A", reason=f"нет ответа ({reason})",
                     latency_ms=latency, retryable=True)
    if status >= 400:
        detail = f"HTTP {status}" + (f" ({reason})" if reason else "")
        return Check(url=url, ok=False, stage="A", reason=detail, latency_ms=latency,
                     retryable=status >= 500 or status == 429)

    stream_url = _probe_url(final_url or probe_url)
    try:
        height = await _b_stage(session, stream_url, ctype, timeout)
    except ProbeError as exc:
        return Check(url=url, ok=False, stage="B", reason=str(exc),
                     latency_ms=latency, retryable=exc.retryable)

    ok, why = await ffprobe.check(stream_url)
    if not ok:
        return Check(url=url, ok=False, stage="C", reason=why,
                     latency_ms=latency, height=height)

    return Check(url=url, ok=True, stage="ok", latency_ms=latency, height=height)


async def _check_stream(session, url, ffprobe: FfprobeRunner) -> Check:
    try:
        result = await _attempt(session, url, BASIC_TIMEOUT, ffprobe)
    except Exception as exc:  # одна битая ссылка не должна ронять весь прогон
        result = Check(url=url, ok=False, stage="A", reason=f"непредвиденная ошибка: {exc}")

    if not result.ok and result.retryable:
        try:
            repeated = await _attempt(session, url, RETRY_TIMEOUT, ffprobe)
            repeated.retried = True
            result = repeated
        except Exception as exc:
            result = Check(url=url, ok=False, stage="A", reason=f"ошибка повтора: {exc}", retried=True)
    return result


async def probe_all(
    channels: list[Channel],
    concurrency: int,
    ffprobe_path: str,
) -> tuple[dict[str, Check], FfprobeRunner]:
    urls = list(dict.fromkeys(channel.url for channel in channels))
    results: dict[str, Check] = {}
    ffprobe = FfprobeRunner(ffprobe_path, limit=min(max(1, concurrency), FFPROBE_MAX_CONCURRENCY))
    if not urls:
        return results, ffprobe

    ssl_context = _make_ssl_context()
    try:
        connector = aiohttp.TCPConnector(limit=concurrency * 2, ssl=ssl_context, force_close=True)
    except TypeError:  # другая версия aiohttp
        connector = aiohttp.TCPConnector(limit=concurrency * 2, force_close=True)

    semaphore = asyncio.Semaphore(concurrency)
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}

    async with aiohttp.ClientSession(connector=connector, headers=headers) as session:
        async def worker(url: str) -> Check:
            async with semaphore:
                return await _check_stream(session, url, ffprobe)

        tasks = [asyncio.create_task(worker(url)) for url in urls]
        for future in tqdm(asyncio.as_completed(tasks), total=len(tasks),
                           desc="Проверка потоков", ncols=90):
            result = await future
            results[result.url] = result

    return results, ffprobe


# --------------------------------------------------------------------------
# Выбор и запись
# --------------------------------------------------------------------------
def select_channels(channels: list[Channel], checks: dict[str, Check]):
    """Лучший рабочий вариант на каждое нормализованное имя канала.

    Приоритет источника: если имя есть в основном источнике, берётся его
    рабочий вариант; внутри источника — большее разрешение, затем latency.
    Если в основном все варианты мертвы, разрешён фолбэк на следующий источник.
    """
    groups: dict[str, list[Channel]] = {}
    for channel in channels:
        groups.setdefault(channel.key, []).append(channel)

    selected: list[tuple[Channel, Check]] = []
    for variants in groups.values():
        alive = [(channel, checks[channel.url]) for channel in variants
                 if channel.url in checks and checks[channel.url].ok]
        if not alive:
            continue
        best_source = min(channel.source_index for channel, _ in alive)
        pool = [pair for pair in alive if pair[0].source_index == best_source]
        best = min(
            pool,
            key=lambda pair: (
                -max(pair[0].resolution, pair[1].height),
                pair[1].latency_ms,
                pair[0].index,
            ),
        )
        selected.append(best)
    return selected


def collect_epg_urls(header_attrs_list: list[dict[str, str]]) -> list[str]:
    """url-tvg из шапок всех источников + EPG iptv-org, без повторов."""
    seen: set[str] = set()
    result: list[str] = []
    for header_attrs in header_attrs_list:
        raw = header_attrs.get("url-tvg") or header_attrs.get("x-tvg-url") or ""
        for part in raw.split(","):
            value = clean_text(part)
            if value and value not in seen:
                seen.add(value)
                result.append(value)
    if IPTVORG_EPG not in seen:
        result.append(IPTVORG_EPG)
    return result


def build_m3u(final: list[tuple[Channel, Check]], epg_urls: list[str]) -> str:
    header = "#EXTM3U"
    epg = ",".join(url for url in (clean_text(item) for item in epg_urls) if url)
    if epg:
        header += f' url-tvg="{escape_attr(epg)}"'

    lines = [header]
    for channel, _check in final:
        attrs: list[str] = []
        for key in ("tvg-id", "tvg-name", "tvg-logo"):
            value = clean_text(channel.attrs.get(key, ""))
            if value:
                attrs.append(f'{key}="{escape_attr(value)}"')
        group = clean_text(channel.group)
        if group:
            attrs.append(f'group-title="{escape_attr(group)}"')

        heading = "#EXTINF:-1" + (" " + " ".join(attrs) if attrs else "")
        lines.append(f"{heading},{clean_text(channel.name)}")
        lines.append(channel.url.strip())

    return "\n".join(lines) + "\n"


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def build_report(
    *,
    sources: list[SourceStat],
    concurrency: int,
    limit: int | None,
    dry_run: bool,
    channels: list[Channel],
    checks: dict[str, Check],
    selected: list[tuple[Channel, Check]],
    final: list[tuple[Channel, Check]],
    dead_groups: int,
    total_groups: int,
    dup_url_final: int,
    ffprobe_note: str,
    elapsed_s: float,
) -> str:
    unique_urls = len({channel.url for channel in channels})
    unique_names = len({channel.key for channel in channels})
    alive = sum(1 for check in checks.values() if check.ok)
    dead = len(checks) - alive
    dead_a = sum(1 for check in checks.values() if not check.ok and check.stage == "A")
    dead_b = sum(1 for check in checks.values() if not check.ok and check.stage == "B")
    dead_c = sum(1 for check in checks.values() if not check.ok and check.stage == "C")
    retries = sum(1 for check in checks.values() if check.retried)
    vlcopts = sum(1 for channel in channels if channel.vlcopts)

    key_sources: dict[str, set[int]] = {}
    for channel in channels:
        key_sources.setdefault(channel.key, set()).add(channel.source_index)
    cross_dups = sum(1 for indexes in key_sources.values() if len(indexes) > 1)
    added_by_source = Counter(channel.source_index for channel, _ in final)
    primary_keys = {channel.key for channel in channels if channel.source_index == 0}
    fallbacks = sum(1 for channel, _ in final
                    if channel.source_index != 0 and channel.key in primary_keys)

    lines: list[str] = []

    def row(label: str, value) -> None:
        text = str(value)
        lines.append(f"  {label:<40}{text:>7}" if len(text) <= 7 else f"  {label:<40}{text}")

    lines.append("ОТЧЁТ О СБОРКЕ ПЛЕЙЛИСТА")
    lines.append("=" * 62)
    lines.append(f"Дата:            {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %z')}")
    lines.append(f"Источников:      {len(sources)}")
    lines.append(f"Параметры:       concurrency={concurrency}, limit={limit if limit else 'нет'}, "
                 f"dry-run={'да' if dry_run else 'нет'}")
    lines.append(f"Время проверки:  {elapsed_s:.1f} с")
    lines.append("")

    lines.append("ИСТОЧНИКИ (в порядке приоритета)")
    for stat in sources:
        lines.append(f"  [{stat.index + 1}] {stat.title} — {stat.url}")
        if stat.error:
            lines.append(f"      ОШИБКА: {stat.error}")
        else:
            lines.append(f"      записей: {stat.records}, уникальных URL: {stat.unique_urls}, "
                         f"уникальных имён: {stat.unique_names}")
    lines.append(f"  Дублей по имени между источниками: {cross_dups}")
    lines.append("")

    lines.append("ИСХОДНЫЙ ПЛЕЙЛИСТ")
    row("Записей (EXTINF):", len(channels))
    row("Уникальных URL:", unique_urls)
    row("Дублей по URL:", len(channels) - unique_urls)
    row("Уникальных имён (после нормализации):", unique_names)
    row("Дублей по имени:", len(channels) - unique_names)
    row("#EXTVLCOPT отброшено (не для Televizo):", vlcopts)
    lines.append("")

    lines.append("ПРОВЕРКА")
    row("Проверено URL:", len(checks))
    row("Рабочих:", alive)
    row("Мёртвых:", dead)
    row("  шаг A (нет ответа / HTTP-ошибка):", dead_a)
    row("  шаг B (битый поток / заглушка):", dead_b)
    row("  шаг C (ffprobe: нет audio/video):", dead_c)
    row("Повторных попыток (6 с):", retries)
    lines.append("")

    lines.append("ИТОГ")
    row("Каналов в my_tv_clean.m3u:", len(final))
    row("Групп с рабочими каналами:", total_groups - dead_groups)
    row("Групп без рабочих каналов:", dead_groups)
    row("Дублей URL в финале отброшено:", dup_url_final)
    if len(sources) > 1:
        from_primary = added_by_source.get(0, 0)
        from_secondary = len(final) - from_primary
        row("Из основного источника:", from_primary)
        row("Добавлено только из второго источника:", from_secondary - fallbacks)
        row("Фолбэков на второй источник:", fallbacks)
    row("ffprobe:", ffprobe_note)
    lines.append("")

    lines.append("ТОП-10 ГРУПП (по числу каналов в финале)")
    counter = Counter(channel.group or "(без группы)" for channel, _ in final)
    if counter:
        top = sorted(counter.items(), key=lambda item: (-item[1], sort_key(item[0])))
        for place, (group, count) in enumerate(top[:10], start=1):
            name = group if len(group) <= 44 else group[:43] + "…"
            lines.append(f"  {place:>2}. {name:<46}{count:>5}")
    else:
        lines.append("  (нет каналов)")
    lines.append("")

    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Оркестрация
# --------------------------------------------------------------------------
def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")


def run(args) -> int:
    started = time.perf_counter()
    output_path = Path(args.output).expanduser().resolve()
    report_path = Path(args.report).expanduser().resolve()
    work_dir = Path(tempfile.mkdtemp(prefix="mytvbox_"))

    input_urls: list[str] = list(args.input_urls)
    channels: list[Channel] = []
    headers: list[dict[str, str]] = []
    stats: list[SourceStat] = []

    try:
        for index, url in enumerate(input_urls):
            stat = SourceStat(index=index, url=url)
            stats.append(stat)
            print(f"Источник {index + 1}/{len(input_urls)} ({'основной' if index == 0 else 'спорт' if index == 1 else 'доп.'}): {url}")
            try:
                source_path = download_playlist(url, str(work_dir), name=f"source_{index}")
            except FatalError as exc:
                stat.error = str(exc)
                if index == 0:
                    raise
                print(f"ВНИМАНИЕ: {exc} — источник пропущен", file=sys.stderr)
                continue

            with open(source_path, "r", encoding="utf-8-sig", errors="replace", newline=None) as handle:
                parsed, header_attrs = parse_playlist(
                    handle, limit=args.limit, source_index=index, source_label=url)
            headers.append(header_attrs)
            if not parsed:
                stat.error = "нет записей #EXTINF"
                if index == 0:
                    raise FatalError("в основном источнике не найдено ни одной записи #EXTINF")
                print(f"ВНИМАНИЕ: в источнике {url} нет записей — пропущен", file=sys.stderr)
                continue
            stat.records = len(parsed)
            stat.unique_urls = len({channel.url for channel in parsed})
            stat.unique_names = len({channel.key for channel in parsed})
            print(f"  записей: {stat.records}, уникальных URL: {stat.unique_urls}, "
                  f"уникальных имён: {stat.unique_names}")
            channels.extend(parsed)

        if not channels:
            raise FatalError("ни в одном источнике не найдено записей #EXTINF")

        unique_urls = len({channel.url for channel in channels})
        unique_names = len({channel.key for channel in channels})
        print(f"Всего: записей {len(channels)}, уникальных URL {unique_urls}, "
              f"уникальных имён {unique_names}, источников {len(input_urls)}")

        ffprobe_path = shutil.which("ffprobe") or ""
        if ffprobe_path:
            print(f"ffprobe: {ffprobe_path}")
        else:
            print("ВНИМАНИЕ: ffprobe не найден — шаг C пропущен, работаем по шагам A+B")

        print(f"Проверка {unique_urls} URL (параллельно {args.concurrency})...")
        checks, ffprobe = asyncio.run(probe_all(channels, args.concurrency, ffprobe_path))
        if ffprobe.disabled and ffprobe_path:
            print(f"ВНИМАНИЕ: ffprobe не запускается — шаг C отключён ({ffprobe.reason})")

        selected = select_channels(channels, checks)

        final: list[tuple[Channel, Check]] = []
        seen_urls: set[str] = set()
        dup_url_final = 0
        for channel, check in selected:
            if channel.url in seen_urls:
                dup_url_final += 1
                continue
            seen_urls.add(channel.url)
            final.append((channel, check))
        final.sort(key=lambda pair: (
            pair[0].group != "",
            sort_key(pair[0].group),
            sort_key(pair[0].name),
            pair[0].name,
        ))

        groups_all = {clean_text(channel.group) for channel in channels}
        groups_alive = {clean_text(channel.group) for channel, _ in final}
        elapsed = time.perf_counter() - started
        epg_urls = collect_epg_urls(headers)
        report_text = build_report(
            sources=stats,
            concurrency=args.concurrency,
            limit=args.limit,
            dry_run=args.dry_run,
            channels=channels,
            checks=checks,
            selected=selected,
            final=final,
            dead_groups=len(groups_all - groups_alive),
            total_groups=len(groups_all),
            dup_url_final=dup_url_final,
            ffprobe_note=ffprobe.status(),
            elapsed_s=elapsed,
        )
        m3u_text = build_m3u(final, epg_urls)

        if args.dry_run:
            preview = "\n".join(m3u_text.splitlines()[:10])
            print("\n--- my_tv_clean.m3u (dry-run, первые 10 строк) ---")
            print(preview)
            print("\n--- playlist_report.txt (dry-run) ---")
            print(report_text)
            if not final:
                raise FatalError("ни один канал не прошёл проверку — плейлист был бы пустым")
            print(f"Готово за {elapsed:.1f} с.")
            return 0

        # Отчёт пишем всегда: он нужен, чтобы разобрать и неудачный прогон.
        atomic_write(report_path, report_text)
        print(f"Отчёт:    {report_path}")

        if not final:
            raise FatalError(
                "ни один канал не прошёл проверку — my_tv_clean.m3u не записан "
                f"(подробности в {report_path})"
            )

        atomic_write(output_path, m3u_text)
        print(f"Плейлист: {output_path} ({len(final)} каналов)")
        print(f"Готово за {elapsed:.1f} с.")
        return 0
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def collect_input_urls(values: list[str] | None) -> list[str]:
    """--input-url: список через запятую и/или повторённый флаг. Первый — основной."""
    if not values:
        return list(DEFAULT_INPUT_URLS)
    urls: list[str] = []
    for value in values:
        for part in value.split(","):
            url = part.strip()
            if url and url not in urls:
                urls.append(url)
    if not urls:
        raise FatalError("--input-url задан без URL")
    return urls


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="update_playlist.py",
        description="Собирает чистый IPTV-плейлист для Televizo из нескольких M3U-источников.",
    )
    parser.add_argument("--input-url", action="append", metavar="URL",
                        help="URL источника M3U; можно повторять флаг или перечислять через "
                             "запятую. Первый источник — основной (его каналы приоритетны). "
                             f"По умолчанию: {DEFAULT_INPUT_URLS[0]}, {DEFAULT_INPUT_URLS[1]}")
    parser.add_argument("--output", default=DEFAULT_OUTPUT,
                        help=f"путь к итоговому плейлисту (по умолчанию {DEFAULT_OUTPUT})")
    parser.add_argument("--report", default=DEFAULT_REPORT,
                        help=f"путь к отчёту (по умолчанию {DEFAULT_REPORT})")
    parser.add_argument("--concurrency", type=int, default=30,
                        help="сколько URL проверять одновременно (по умолчанию 30)")
    parser.add_argument("--limit", type=int, default=None,
                        help="обработать только первые N записей (быстрый тест)")
    parser.add_argument("--dry-run", action="store_true",
                        help="выполнить всё, но не писать файлы (отчёт в stdout)")
    return parser


def main(argv=None) -> int:
    _force_utf8_stdout()
    args = build_parser().parse_args(argv)

    if args.concurrency < 1:
        print("ОШИБКА: --concurrency должен быть >= 1", file=sys.stderr)
        return 2
    if args.limit is not None and args.limit < 1:
        print("ОШИБКА: --limit должен быть >= 1", file=sys.stderr)
        return 2

    try:
        args.input_urls = collect_input_urls(args.input_url)
    except FatalError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 2

    try:
        return run(args)
    except FatalError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nПрервано пользователем.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
