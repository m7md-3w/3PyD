"""
Worker module. Runs inside child processes (spawn).

RULES:
- Keep this module free of UI / app-startup imports: every child re-imports it.
- Everything the parent sends here must be plain data (str, dict, list, Path).
- Exceptions defined here must only take a single message argument, so they
  can be pickled back to the parent.
"""
import logging
import os
from typing import Optional

import yt_dlp
from yt_dlp.utils import DownloadError


class JobDownloadError(Exception):
    pass


class DownloadCancelled(Exception):
    pass


class EntryLogger(logging.LoggerAdapter):
    """Prefixes every message with the video id.
    Replace with your own version if it does more than this."""
    def process(self, msg, kwargs):
        return f"[{self.extra['vid']}] {msg}", kwargs


# Set once per child process by the pool's initializer.
_cancel = None


def init_worker(cancel_event) -> None:
    """Pool initializer: receives the multiprocessing.Event at process creation,
    which is the only way to hand a cross-process Event to a pool worker."""
    global _cancel
    _cancel = cancel_event


def _is_cancelled() -> bool:
    return _cancel is not None and _cancel.is_set()


def run_isolated_download(
    target_url: str,
    ydl_opts: dict,
    log_path: str,
    vid: str,
    entry_title: str,
) -> dict:
    """
    Standalone worker. Must stay at module top level (pickled by name).

    The logger is rebuilt here: it writes to the card's .out file, which the
    parent's tail_log_file() is already reading. Cancellation is cooperative:
    the progress hook raises once the shared event is set.
    """
    log = logging.getLogger(f"yt-dlp_worker.{os.getpid()}.{vid}")
    log.setLevel(logging.DEBUG)
    log.propagate = False
    handler = logging.FileHandler(log_path, encoding="utf-8")
    log.addHandler(handler)
    elog = EntryLogger(log, {"vid": vid})

    def _abort_if_cancelled(_progress: dict) -> None:
        if _is_cancelled():
            raise DownloadCancelled("Cancelled by user")

    opts = {
        **ydl_opts,
        "logger": elog,
        "progress_hooks": [*ydl_opts.get("progress_hooks", []), _abort_if_cancelled],
    }

    try:
        # Tasks queued in the pool before cancel was pressed never start.
        if _is_cancelled():
            raise DownloadCancelled("Cancelled by user")
        with yt_dlp.YoutubeDL(opts) as ydl:
            inf = ydl.extract_info(target_url, download=True)
            if not inf:
                raise DownloadError(f"No info returned for {entry_title}")
            return ydl.sanitize_info(inf)  # plain data, safe to send back
    except JobDownloadError:
        raise
    except DownloadCancelled:
        elog.info(f"Download cancelled: {entry_title}")
        raise JobDownloadError(f"Download cancelled: {entry_title}") from None
    except DownloadError as e:
        elog.error(f"Download failed for {entry_title}: {e}")
        raise JobDownloadError(f"Download failed: {e}") from None
    except Exception as e:
        elog.exception(f"Unexpected error downloading {entry_title}")
        raise JobDownloadError(f"Unexpected error: {e}") from None
    finally:
        log.removeHandler(handler)
        handler.close()