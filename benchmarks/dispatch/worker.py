"""Synchronous POSIX transport for single-shot and persistent dispatch processes."""

from __future__ import annotations

from contextlib import suppress
import math
import os
from pathlib import Path
import re
import select
import struct
import subprocess
import time


_LENGTH = struct.Struct('<I')
_READY = b'READY\n'
_MAX_REQUEST = 16 * 1024 * 1024
_MAX_RESPONSE = 1024 * 1024
_STARTUP_TIMEOUT = 3.0
_RESPONSE_TIMEOUT = 0.150


def _remaining(deadline, phase):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError(f'worker timed out during {phase}')
    return remaining


def _wait(fd, event, deadline, phase):
    poller = select.poll()
    poller.register(fd, event)
    # HUP/ERR also wake poll; the next read/write reports EOF or broken pipe.
    poller.poll(math.ceil(_remaining(deadline, phase) * 1000))


def _write_all(fd, data, deadline):
    pending = memoryview(data)
    while pending:
        _remaining(deadline, 'request write')
        try:
            sent = os.write(fd, pending)
        except BlockingIOError:
            _wait(fd, select.POLLOUT, deadline, 'request write')
            continue
        if not sent:
            raise BrokenPipeError('worker stopped accepting input')
        pending = pending[sent:]


def _read_exact(fd, size, deadline, phase):
    data = bytearray()
    while len(data) < size:
        _remaining(deadline, phase)
        try:
            chunk = os.read(fd, min(size - len(data), 65536))
        except BlockingIOError:
            _wait(fd, select.POLLIN, deadline, phase)
            continue
        if not chunk:
            raise EOFError(f'worker EOF during {phase}: got {len(data)} of {size} bytes')
        data.extend(chunk)
    _remaining(deadline, phase)
    return bytes(data)


def _check_request(data):
    if not isinstance(data, bytes):
        raise TypeError('worker payload must be bytes')
    if not data:
        raise ValueError('empty worker request')
    if len(data) > _MAX_REQUEST:
        raise ValueError('worker request exceeds 16 MiB')


def _abort(proc):
    # Cleanup after a failure must not replace the original exception.
    with suppress(OSError):
        proc.kill()
    for pipe in (proc.stdin, proc.stdout):
        if pipe is not None:
            with suppress(OSError):
                pipe.close()
    with suppress(OSError, subprocess.TimeoutExpired):
        proc.wait(timeout=1)


def _start(command, startup_timeout, data=None):
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            bufsize=0, env={})
    try:
        deadline = time.monotonic() + startup_timeout
        os.set_blocking(proc.stdin.fileno(), False)
        os.set_blocking(proc.stdout.fileno(), False)
        if data is not None:
            # Single-shot dispatch reads the unframed request to EOF before READY.
            _write_all(proc.stdin.fileno(), data, deadline)
            proc.stdin.close()
            proc.stdin = None  # communicate() would try to flush the closed pipe.
        if _read_exact(proc.stdout.fileno(), len(_READY), deadline, 'startup') != _READY:
            raise ValueError('expected worker READY line')
        return proc
    except BaseException:
        _abort(proc)
        raise


def _check_exit(proc):
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, proc.args)


def run_once(binary: Path | str, mode: str, data: bytes) -> bytes:
    """Run one unframed request and return everything after READY for validation."""
    _check_request(data)
    proc = _start([binary, mode], _STARTUP_TIMEOUT, data)
    try:
        raw, _ = proc.communicate(timeout=_RESPONSE_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        _abort(proc)
        raise TimeoutError('worker timed out during single-shot response') from exc
    except BaseException:
        _abort(proc)
        raise
    _check_exit(proc)
    if len(raw) > _MAX_RESPONSE:
        raise ValueError('worker response exceeds 1 MiB')
    return raw


class Worker:
    """One child, one request at a time. Timeouts are in seconds.

    Any failed exchange closes the worker. Responses are returned as raw bytes,
    without the length prefix or startup banner.
    """

    def __init__(self, executable: Path | str, mode='candidate', *, timeout=_RESPONSE_TIMEOUT,
                 startup_timeout=_STARTUP_TIMEOUT):
        self._command = [executable, mode, '--worker']
        self._timing = re.compile(rb'[0-9]+ [0-9]+\n' if mode == 'profile' else rb'[0-9]+\n')
        self._timeout = timeout
        self._startup_timeout = startup_timeout
        self._proc = None

    def __enter__(self):
        if self._proc is not None:
            raise RuntimeError('worker already running')
        self._proc = _start(self._command, self._startup_timeout)
        return self

    def request(self, payload: bytes) -> bytes:
        proc = self._proc
        if proc is None:
            raise RuntimeError('worker is not running')
        try:
            _check_request(payload)

            # No buffered I/O or per-chunk timeout resets, including under backpressure.
            stdin, stdout = proc.stdin.fileno(), proc.stdout.fileno()
            deadline = time.monotonic() + self._timeout
            _write_all(stdin, _LENGTH.pack(len(payload)), deadline)
            _write_all(stdin, payload, deadline)
            header = _read_exact(stdout, _LENGTH.size, deadline, 'response length')
            size, = _LENGTH.unpack(header)
            if size > _MAX_RESPONSE:
                raise ValueError('worker response exceeds 1 MiB')
            raw = _read_exact(stdout, size, deadline, 'response body')
            # Check only the envelope. The benchmark validates timing and decisions.
            if not self._timing.match(raw) or not raw.endswith(b'\nEND\n'):
                raise ValueError('invalid worker response envelope')
            return raw
        except BaseException:
            self._close(failed=True)
            raise

    def __exit__(self, exc_type, exc, tb):
        self._close(failed=exc_type is not None)

    def _close(self, *, failed):
        proc, self._proc = self._proc, None
        if proc is None:
            return
        if failed:
            _abort(proc)
            return
        try:
            proc.stdin.close()
            proc.stdout.close()
            proc.wait(timeout=0.1)  # Allow a clean exit on stdin EOF.
        except subprocess.TimeoutExpired as exc:
            _abort(proc)
            raise TimeoutError('worker timed out during shutdown') from exc
        except BaseException:
            _abort(proc)
            raise
        _check_exit(proc)
