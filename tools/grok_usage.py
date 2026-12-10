#!/usr/bin/env python3
"""Grok /usage TUI -> atomic remaining-% TSV. No model prompt or direct API.

Standalone stdlib collector; the fixed PTY is private, never the live Herdr pane.
A failed/ambiguous read preserves the previous file and its freshness timestamp.
"""
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
from datetime import datetime, timedelta, timezone

ROOT = Path.home() / 'ortak/kokpit'
FALLBACK = Path.home() / '.grok/bin/grok'
ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)')
MONTHS = {m: i for i, m in enumerate(('January February March April May June July August September October November December').split(), 1)}
USAGE = re.compile(r'Weekly limit \(([^()\t\r\n]+)\)[^%]{0,300}?(?<![-\w.])(\d+(?:\.\d+)?)%[\s│]*Resets:\s*([A-Za-z]+) (\d{1,2}), (\d{1,2}):(\d{2})(?!\d)')


def parse_usage(text, now=None):
    """TUI percent is USED; reset omits year and is in the machine's local zone."""
    matches = list(USAGE.finditer(ANSI.sub('', text)))
    if not matches:
        raise ValueError('weekly usage not found')
    plan, used, month, day, hour, minute = matches[-1].groups()
    used = float(used)
    if not 0 <= used <= 100 or month not in MONTHS:
        raise ValueError('invalid weekly usage')
    now = now or datetime.now().astimezone()
    # Convert a naive wall clock using the local timezone's rules at reset time.
    # At New Year the upcoming weekly reset can be in the next calendar year.
    candidates = []
    for year in (now.year - 1, now.year, now.year + 1):
        try:
            reset = datetime(year, MONTHS[month], int(day), int(hour), int(minute)).astimezone()
        except ValueError:
            continue
        if now - timedelta(minutes=2) <= reset <= now + timedelta(days=8):
            candidates.append(reset)
    if len(candidates) != 1:
        raise ValueError('reset is not an unambiguous upcoming weekly date')
    reset = candidates[0].astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    return f'{plan}\tWeekly Limit Remaining\t{100 - used:g}%\t{reset}\n'


def collect():
    master, slave = pty.openpty()
    child = None
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
        binary = shutil.which('grok') or str(FALLBACK)
        env = dict(os.environ, TERM='xterm-256color')
        env['PATH'] = str(Path(binary).parent) + os.pathsep + env.get('PATH', '')
        child = subprocess.Popen([binary], cwd=Path.home() / 'projeler/ulak',
                                 stdin=slave, stdout=slave, stderr=slave,
                                 start_new_session=True, env=env)
        os.close(slave)
        slave = None
        raw, sent = b'', False
        while child.poll() is None:
            if select.select([master], [], [], .1)[0]:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                raw = (raw + chunk)[-500000:]
            screen = ANSI.sub('', raw.decode('utf-8', 'replace'))
            if not sent and re.search(r'Grok \d[\d.]* \([^)]+\)', screen):
                time.sleep(.4)
                os.write(master, b'/usage')
                time.sleep(.3)
                os.write(master, b'\r')
                raw, sent = b'', True
            if sent and USAGE.search(screen):
                result = parse_usage(screen)
                os.write(master, b'\x1b')  # close the local usage dialog
                time.sleep(.1)
                os.write(master, b'\x11')  # Ctrl+Q, never /quit sent as a prompt
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
                return result
        raise ValueError('Grok exited before a complete usage reading')
    finally:
        if child is not None:
            # Also reap any children left in its isolated process group.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=1)
        os.close(master)
        if slave is not None:
            os.close(slave)


def atomic_write(path, value):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.grok-usage-', delete=False) as f:
            tmp = f.name
            f.write(value)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)


def main():
    def expired(*_):
        raise TimeoutError('Grok usage timed out')
    old_handler = signal.signal(signal.SIGALRM, expired)
    # Reserve two seconds for killing/reaping the isolated child: total <45 s.
    signal.setitimer(signal.ITIMER_REAL, 43)
    try:
        with (ROOT / '.grok.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.utime(lock.name, None)
            atomic_write(ROOT / 'grok-usage.txt', collect())
        return 0
    except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
        print('Grok usage okunamadı; önceki dosya korundu.', file=sys.stderr)
        return 1
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_handler)


if __name__ == '__main__':
    sys.exit(main())
