"""Run with python3 -m unittest discover -s benchmarks/dispatch -p test_worker.py."""

from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

if __package__:
    from . import worker as transport
else:
    import worker as transport


# Substitute a real Python child for the binary without creating any fixture files.
_PREAMBLE = r'''
import os, sys, time

def send(data):
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()

def receive():
    header = sys.stdin.buffer.read(4)
    assert len(header) == 4
    size = int.from_bytes(header, 'little')
    data = sys.stdin.buffer.read(size)
    assert len(data) == size
    return data

def reply(data):
    send(len(data).to_bytes(4, 'little') + data)
'''
_READY = "send(b'READY\\n')\n"
_EXCHANGE = _READY + 'receive()\n'
_STALL = 'time.sleep(5)\n'
_RESPONSE = b'123456\nI 1 42\nE 0\nD 0\n0 42 0\nEND\n'


class WorkerTests(unittest.TestCase):
    @contextmanager
    def fake_binary(self, code):
        popen = subprocess.Popen

        def spawn(command, **options):
            self.assertEqual(options.get('env'), {})
            self.child = popen([sys.executable, '-I', '-S', '-B', '-c', _PREAMBLE + code,
                                *command], **options)
            self.stdin = self.child.stdin
            return self.child

        with patch.object(subprocess, 'Popen', side_effect=spawn) as self.launch:
            yield

    @contextmanager
    def fake(self, code, executable='dispatch', **kwargs):
        with self.fake_binary(code), transport.Worker(executable, **kwargs) as worker:
            yield worker

    def assertClosed(self):
        self.assertEqual(self.launch.call_count, 1)
        self.assertTrue(self.stdin.closed)
        self.assertTrue(self.child.stdout.closed)
        self.assertIsNotNone(self.child.returncode)
        with self.assertRaises(ChildProcessError):
            os.waitpid(self.child.pid, os.WNOHANG)

    def test_fragmented_startup_and_frames_reuse_one_child(self):
        code = r'''
assert sys.argv[1:] == ['folder with spaces/dispatch', 'reference', '--worker']
send(b'RE')
time.sleep(.01)
send(b'ADY\n')
for expected in (b'first\n\x00\xff', b'second\n'):
    assert receive() == expected
    response = b'123456\nI 1 42\nE 0\nD 0\n0 42 0\nEND\n'
    header = len(response).to_bytes(4, 'little')
    send(header[:1])
    time.sleep(.005)
    send(header[1:] + response[:7])
    time.sleep(.005)
    send(response[7:])
assert sys.stdin.buffer.read() == b''
'''
        with self.fake(code, Path('folder with spaces/dispatch'), mode='reference') as worker:
            self.assertEqual(worker.request(b'first\n\x00\xff'), _RESPONSE)
            self.assertEqual(worker.request(b'second\n'), _RESPONSE)
        self.assertClosed()
        self.assertEqual(self.child.returncode, 0)

    def test_inclusive_limits_and_default_command(self):
        code = _READY + r'''
assert sys.argv[1:] == ['dispatch', 'candidate', '--worker']
assert receive() == b'x' * (16 << 20)
reply(b'1\n' + b'x' * ((1 << 20) - 7) + b'\nEND\n')
'''
        with self.fake(code, timeout=3) as worker:
            raw = worker.request(b'x' * (16 << 20))
            self.assertEqual(len(raw), 1 << 20)
        self.assertClosed()

    def test_startup_failure(self):
        for code, error in [("send(b'WRONG\\n')\n" + _STALL, ValueError),
                            ("send(b'REA')", EOFError), (_STALL, TimeoutError)]:
            with self.subTest(error=error):
                worker = self.fake(code, startup_timeout=.15 if error is TimeoutError else 3)
                with self.assertRaises(error), worker:
                    self.fail('unexpected successful startup')
                self.assertClosed()

    def checkFailure(self, code, error, payload=b'test', phase=None, *, mode='candidate'):
        with self.fake(code, mode=mode) as worker:
            start = time.monotonic()
            with self.assertRaisesRegex(error, phase or '.*'):
                worker.request(payload)
            self.assertLess(time.monotonic() - start, 2)
            self.assertClosed()  # Even if the caller catches the error inside the context.
            with self.assertRaises(RuntimeError):
                worker.request(b'no retry')
        self.assertClosed()

    def test_empty_request(self):
        self.checkFailure(_READY + _STALL, ValueError, b'')

    def test_oversized_request(self):
        self.checkFailure(_READY + _STALL, ValueError, b'x' * ((16 << 20) + 1))

    def test_oversized_response_rejected_before_body(self):
        self.checkFailure(_EXCHANGE + "send(((1 << 20) + 1).to_bytes(4, 'little'))\n" + _STALL,
                          ValueError)

    def test_truncated_frames(self):
        for data in (b'', b'\x08\0', b'\x08\0\0\0' + b'1\nEND\n'):
            with self.subTest(data=data):
                self.checkFailure(_EXCHANGE + f'send({data!r})', EOFError)

    def test_profile_timing_only_in_profile_mode(self):
        raw = _RESPONSE.replace(b'123456', b'123456 789')
        code = _EXCHANGE + f'reply({raw!r})'
        with self.fake(code, mode='profile') as worker:
            self.assertEqual(worker.request(b'x'), raw)
        self.assertClosed()
        for mode in ('candidate', 'reference'):
            with self.subTest(mode=mode):
                self.checkFailure(code, ValueError, mode=mode)

    def test_profile_requires_exactly_two_decimal_fields(self):
        for timing in (b'1', b'1 2 3', b'1  2', b'1\t2', b'1 -2', b'x 2', b' 2', b'1 '):
            with self.subTest(timing=timing):
                raw = _RESPONSE.replace(b'123456', timing)
                self.checkFailure(_EXCHANGE + f'reply({raw!r})', ValueError, mode='profile')

    def test_bad_envelope(self):
        for raw in (b'', b'READY\n' + _RESPONSE, b'1x\nEND\n', b'1\nNOEND\n',
                    _RESPONSE[:-1], _RESPONSE + b'trailing'):
            with self.subTest(raw=raw):
                self.checkFailure(_EXCHANGE + f'reply({raw!r})\n' + _STALL, ValueError)

    def test_closed_stdin(self):
        self.checkFailure('os.close(0)\n' + _READY + _STALL, BrokenPipeError)

    def test_blocked_write(self):
        self.checkFailure(_READY + _STALL, TimeoutError, b'x' * (16 << 20), 'request write')

    def test_partial_header_and_body_stalls(self):
        for data, phase in [(b'\x08', 'response length'), (b'\x08\0\0\0x', 'response body')]:
            with self.subTest(phase=phase):
                self.checkFailure(_EXCHANGE + f'send({data!r})\n' + _STALL, TimeoutError,
                                  phase=phase)

    def test_single_deadline_across_write_and_reads(self):
        # The first delay starts after the watchdog and backpressures the writer.
        code = _READY + r'''
assert sys.stdin.buffer.peek(1)
time.sleep(.09)
receive()
send(b'\x06\x00\x00\x00')
time.sleep(.09)
send(b'1\nEND\n')
'''
        self.checkFailure(code, TimeoutError, b'x' * (4 << 20))

    def test_exit_kills_child_ignoring_eof(self):
        with self.assertRaisesRegex(TimeoutError, 'shutdown'), self.fake(_READY + _STALL):
            pass
        self.assertClosed()
        self.assertLess(self.child.returncode, 0)

    def test_nonzero_exit_after_successful_request(self):
        code = _EXCHANGE + f'reply({_RESPONSE!r})\nsys.stdin.buffer.read()\nsys.exit(7)'
        with self.assertRaises(subprocess.CalledProcessError) as error:
            with self.fake(code) as worker:
                self.assertEqual(worker.request(b'test'), _RESPONSE)
        self.assertEqual(error.exception.returncode, 7)
        self.assertClosed()

    def test_failed_context_preserves_original_error(self):
        with self.assertRaisesRegex(ValueError, 'parent validation'), self.fake(_READY + _STALL):
            raise ValueError('parent validation')
        self.assertClosed()

    def test_once_unframed_request_eof_and_fragmented_ready(self):
        code = r'''
assert sys.argv[1:] == ['folder with spaces/dispatch', 'profile']
assert sys.stdin.buffer.read() == b'abc\x00\xff' * 100000
send(b'REA')
time.sleep(.01)
send(b'DY\n123456 7\nI 1 42\nE 0\nD 0\n0 42 0\nEND\n')
'''
        with self.fake_binary(code):
            raw = transport.run_once(Path('folder with spaces/dispatch'), 'profile',
                                     b'abc\x00\xff' * 100000)
        self.assertEqual(raw, _RESPONSE.replace(b'123456', b'123456 7'))
        self.assertClosed()

    def test_once_startup_timeouts(self):
        for code, phase in [(_STALL, 'request write'),
                            ("sys.stdin.buffer.read()\nsend(b'REA')\n" + _STALL, 'startup')]:
            with self.subTest(phase=phase), self.fake_binary(code):
                with patch.object(transport, '_STARTUP_TIMEOUT', .3):
                    start = time.monotonic()
                    with self.assertRaisesRegex(TimeoutError, phase):
                        transport.run_once('dispatch', 'candidate', b'x' * (4 << 20))
                    self.assertLess(time.monotonic() - start, 2)
                self.assertClosed()

    def test_once_invalid_banner(self):
        with self.fake_binary("sys.stdin.buffer.read()\nsend(b'WRONG\\n')\n" + _STALL):
            with self.assertRaisesRegex(ValueError, 'READY'):
                transport.run_once('dispatch', 'candidate', b'test')
        self.assertClosed()

    def test_once_timeout_waiting_for_output_or_exit(self):
        for output in ("send(b'123')\n", f'send({_RESPONSE!r})\nos.close(1)\n'):
            with self.subTest(output=output), self.fake_binary(_READY + output + _STALL):
                start = time.monotonic()
                with self.assertRaisesRegex(TimeoutError, 'response'):
                    transport.run_once('dispatch', 'candidate', b'test')
                self.assertLess(time.monotonic() - start, 2)
                self.assertClosed()

    def test_once_nonzero_exit_despite_valid_output(self):
        with self.fake_binary(_READY + f'send({_RESPONSE!r})\nsys.exit(9)'):
            with self.assertRaises(subprocess.CalledProcessError) as error:
                transport.run_once('dispatch', 'candidate', b'test')
        self.assertEqual(error.exception.returncode, 9)
        self.assertClosed()

    def test_once_oversized_output(self):
        with self.fake_binary(_READY + "send(b'x' * ((1 << 20) + 1))"):
            with self.assertRaisesRegex(ValueError, '1 MiB'):
                transport.run_once('dispatch', 'candidate', b'test')
        self.assertClosed()


if __name__ == '__main__':
    unittest.main()
