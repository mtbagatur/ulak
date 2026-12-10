"""Grok's real approval layout, model discovery and remaining-percent cache."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app as api
from core import card_options, parse_approval, parse_limits, parse_prompt
from tools import grok_usage as usage

SCREEN = (Path(__file__).parent / 'fixtures/grok-approval.txt').read_text()


def test_grok_approval_never_confuses_always_with_once():
    p = parse_prompt(SCREEN, 'grok')
    assert p['kind'] == 'approval'
    assert p['question'] == 'Touch the temporary marker file again'
    assert p['details'] == 'python3 -c "from pathlib import Path; Path(\'/tmp/ulak-grok-deneme\').touch()"'
    assert [(o['n'], o['role'], o['keys']) for o in p['options']] == [
        (3, 'approve', ['3']), (1, 'always', ['1']), (4, 'deny', ['4'])]
    assert card_options(p) == []
    assert not any('Never allow' in o['label'] or 'anything' in o['label'] for o in p['options'])
    swapped = SCREEN.replace('3 (●)', '8 (●)').replace('1 (○)', '3 (○)')
    assert parse_approval(swapped, 'grok')['keys'] == {'always': '3', 'approve': '8', 'deny': '4'}
    assert parse_approval(swapped, 'grok')['fingerprint'] != p['fingerprint']


@pytest.mark.parametrize('screen', [
    SCREEN.replace('Yes, proceed', 'Yes, and always approve'),
    SCREEN.replace('4 (○)', '3 (○)'),
    SCREEN.replace('Tab:next option', 'Tab:elsewhere'),
    SCREEN.replace('┃  │ python3', '┃  python3'),
    SCREEN.replace('No, reject', 'Unknown'),
])
def test_grok_incomplete_or_ambiguous_approval_has_no_approve_action(screen):
    assert parse_approval(screen, 'grok') is None
    p = parse_prompt(screen, 'grok')
    assert p is None or not any(o['role'] == 'approve' for o in p['options'])


def test_grok_fingerprint_ignores_radio_selection_but_tracks_command():
    p = parse_approval(SCREEN, 'grok')
    # Selecting a radio row must not change the prompt identity.
    moved = SCREEN.replace('1 (○)', '1 (●)').replace('3 (●)', '3 (○)')
    assert parse_approval(moved, 'grok')['fingerprint'] == p['fingerprint']
    assert parse_approval(SCREEN.replace('ulak-grok-deneme', 'other-marker'), 'grok')['fingerprint'] != p['fingerprint']
    literal = SCREEN.replace('ulak-grok-deneme', 'marker-(○)')
    assert parse_approval(literal, 'grok')['fingerprint'] != parse_approval(literal.replace('marker-(○)', 'marker-(●)'), 'grok')['fingerprint']


@pytest.mark.parametrize('fallback', [False, True])
def test_grok_models_discovery_and_service_path(monkeypatch, fallback):
    api._models_cache.clear()
    calls = []
    def run(args, **kw):
        calls.append((args, kw))
        if fallback and args[0] == 'grok':
            raise FileNotFoundError()
        return subprocess.CompletedProcess(args, 0, '\x1b[32m  * grok-4.7 (default)\x1b[0m\n  - grok-4.6\n  - grok-evil;touch /tmp/x\n')
    monkeypatch.setattr(api.subprocess, 'run', run)
    assert api.tool_models('grok') == {'': '', 'grok-4.7': ' --model grok-4.7', 'grok-4.6': ' --model grok-4.6'}
    assert api.tool_models('grok')['grok-4.7'] and len(calls) == (2 if fallback else 1)
    if fallback:
        binary = Path.home() / '.grok/bin/grok'
        assert calls[-1][0] == [str(binary), 'models']
    api._models_cache.clear()


def test_grok_failed_models_returns_only_default(monkeypatch):
    api._models_cache.clear()
    def fail(*args, **kw):
        raise subprocess.CalledProcessError(1, args[0])
    monkeypatch.setattr(api.subprocess, 'run', fail)
    assert api.tool_models('grok') == {'': ''}
    api._models_cache.clear()


def test_grok_limits_provider_reads_remaining_percentage(monkeypatch, tmp_path):
    f = tmp_path / 'grok-usage.txt'
    f.write_text('SuperGrok\tWeekly Limit Remaining\t99%\t2026-12-15T15:55:00Z\n')
    monkeypatch.setattr(api, 'CONFIG', {'limit_files': {'grok': str(f)}})
    monkeypatch.setattr(api, 'codex_limits', lambda: None)
    monkeypatch.setattr(api, 'allowed_login', 'user@example.test')
    p = TestClient(api.app).get('/api/limits', headers={'Tailscale-User-Login': 'user@example.test'}).json()['providers']
    assert len(p) == 1 and p[0]['id'] == 'grok' and p[0]['label'] == 'Grok'
    assert p[0]['items'] == [{'label': 'SuperGrok · 7d', 'used': 1, 'resets_at': datetime(2026, 12, 15, 15, 55, tzinfo=timezone.utc).timestamp()}]
    assert p[0]['updated'] == f.stat().st_mtime


@pytest.fixture
def local_zone(monkeypatch):
    monkeypatch.setenv('TZ', 'Europe/Istanbul')
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_tui_used_percent_and_local_reset_convert_to_remaining_utc(local_zone):
    text = '\x1b[12;4HWeekly limit (SuperGrok)││░░░ 1%││Resets: December 15, 18:55│'
    now = datetime(2026, 12, 10, 16, tzinfo=timezone(timedelta(hours=3)))
    assert usage.parse_usage(text, now) == 'SuperGrok\tWeekly Limit Remaining\t99%\t2026-12-15T15:55:00Z\n'
    assert usage.parse_usage(text.replace('1%', '100%'), now).split('\t')[2] == '0%'
    assert usage.parse_usage(text.replace('1%', '0%'), now).split('\t')[2] == '100%'
    new_year = text.replace('December 15', 'January 2')
    assert '2027-01-02T15:55:00Z' in usage.parse_usage(new_year, now.replace(month=12, day=30))


@pytest.mark.parametrize('text', [
    'Weekly limit (SuperGrok) 101% Resets: December 15, 18:55',
    'Weekly limit (SuperGrok) 1% Resets: December 30, 18:55',
    'Weekly limit (SuperGrok) ?% Resets: December 15, 18:55',
    'Weekly limit (SuperGrok) 1% Resets: December 15, 25:55',
    'Loading usage…',
])
def test_collector_rejects_unknown_or_invalid_values(text, local_zone):
    with pytest.raises(ValueError):
        usage.parse_usage(text, datetime(2026, 12, 10, 16).astimezone())


def fake_grok(monkeypatch, tmp_path, *, stall=False):
    (tmp_path / 'projeler/ulak').mkdir(parents=True)
    binary = tmp_path / 'grok'
    reset = datetime.now().astimezone() + timedelta(days=3)
    month = list(usage.MONTHS)[reset.month - 1]
    screen = f'Weekly limit (SuperGrok)│░░░ 1%│Resets: {month} {reset.day}, {reset:%H:%M}'
    binary.write_text(f'''#!{sys.executable}
import os, sys, tty, time
tty.setraw(0)
open({str(tmp_path / 'child.pid')!r}, 'w').write(str(os.getpid()))
os.write(1, b'Grok 4.7 (high)')
text = b''
while b'/usage\\r' not in text:
    text += os.read(0, 100)
open({str(tmp_path / 'input')!r}, 'wb').write(text)
if {stall!r}:
    time.sleep(120)
else:
    os.write(1, {screen.encode()!r})
    while b'\\x11' not in os.read(0, 100): pass
''')
    binary.chmod(0o700)
    monkeypatch.setattr(usage.Path, 'home', lambda: tmp_path)
    monkeypatch.setattr(usage.shutil, 'which', lambda _: str(binary))
    return binary


def test_private_pty_sends_local_usage_and_reaps_child(monkeypatch, tmp_path):
    fake_grok(monkeypatch, tmp_path)
    result = usage.collect()
    assert result.split('\t')[2] == '99%'
    assert (tmp_path / 'input').read_bytes() == b'/usage\r'
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / 'child.pid').read_text()), 0)


def test_timeout_kills_child_and_keeps_old_cache(monkeypatch, tmp_path):
    fake_grok(monkeypatch, tmp_path, stall=True)
    monkeypatch.setattr(usage, 'ROOT', tmp_path)
    old = tmp_path / 'grok-usage.txt'
    old.write_text('old verified reading')
    before = old.stat().st_mtime_ns
    timer = signal.setitimer
    monkeypatch.setattr(usage.signal, 'setitimer', lambda kind, secs: timer(kind, 1.5 if secs else 0))
    assert usage.main() == 1
    assert old.read_text() == 'old verified reading' and old.stat().st_mtime_ns == before
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / 'child.pid').read_text()), 0)


def test_success_atomically_replaces_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(usage, 'ROOT', tmp_path)
    monkeypatch.setattr(usage, 'collect', lambda: 'verified\n')
    assert usage.main() == 0
    assert (tmp_path / 'grok-usage.txt').read_text() == 'verified\n'
    assert not list(tmp_path.glob('.grok-usage-*'))


def test_grok_approve_endpoint_sends_three_and_binds_to_screen(monkeypatch):
    from test_core import _setup2
    fake, client, headers = _setup2(monkeypatch, SCREEN, 'grok')
    fingerprint = parse_approval(SCREEN, 'grok')['fingerprint']
    route = '/api/sessions/w9:p1/approve'
    assert client.post(route, headers=headers, json={'decision': 'approve', 'fingerprint': 'old'}).status_code == 409
    assert fake.sent == []
    assert client.post(route, headers=headers, json={'decision': 'approve', 'fingerprint': fingerprint}).status_code == 200
    assert fake.sent == [['3']]
    fake.text = SCREEN.replace('ulak-grok-deneme', 'other-marker')
    assert client.post(route, headers=headers, json={'decision': 'approve', 'fingerprint': fingerprint}).status_code == 409
    assert fake.sent == [['3']]


def test_grok_dangerous_command_requires_two_seals_and_cannot_always_allow(monkeypatch):
    from test_core import _setup2
    screen = SCREEN.replace('python3 -c "from pathlib import Path; Path(\'/tmp/ulak-grok-deneme\').touch()"', 'git push origin main')
    fake, client, headers = _setup2(monkeypatch, screen, 'grok')
    fingerprint = parse_approval(screen, 'grok')['fingerprint']
    route = '/api/sessions/w9:p1/approve'
    response = client.post(route, headers=headers, json={'decision': 'approve', 'fingerprint': fingerprint})
    assert response.status_code == 200 and response.json()['confirm_required']
    assert fake.sent == []
    assert client.post(route, headers=headers, json={'decision': 'always', 'fingerprint': fingerprint}).status_code == 400
    assert fake.sent == []
