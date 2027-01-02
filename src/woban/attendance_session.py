"""Attendance session checks and local-only silent SSO recovery.

The login window's profile stays on the login machine. Only the portal's own cookies are
exported by attendance.sign_in; no passwords, MFA or IdP state are pushed.
"""
from __future__ import annotations

import json
import time
from datetime import datetime

from . import attendance as A, paths
from .browser_login import okta_since
from .local_state import read_text
from .paths import DATA_DIR, load_settings, write_secret

STATUS_FILE = DATA_DIR / 'attendance' / 'authentication.json'
COOLDOWN = 3600          # 要本人登录以后，这么多秒内不再试；刚在别处登录过学校的话除外


def read_status():
    try:
        data = json.loads(read_text(STATUS_FILE))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _stamp():
    try:
        info = A.STATE_FILE.stat()
        return [info.st_mtime_ns, info.st_size]
    except OSError:
        return None


def record(status, **extra):
    data = {'status': status, 'checked_at': datetime.now(A.TZ).isoformat(),
            'application_state_stamp': _stamp(), **extra}
    write_secret(STATUS_FILE, json.dumps(data))
    return data


def _require_personal_mode():
    if load_settings().get('materials_only'):
        raise PermissionError('只导课程资料模式下不能维护个人考勤登录')


def renew(timeout=30, fresh=False):
    """Try the Okta sign-in kept in the login window's profile; never enter credentials or answer MFA.

    fresh: get a new sign-in even though the current one still works. If that fails, the current one stays.
    """
    _require_personal_mode()
    if not (paths.BROWSER_PROFILE / 'Default').is_dir():
        raise A.AttendanceAuthError('No local SSO profile; run monash attendance login on your computer')
    return A.sign_in(interactive=False, timeout=max(1, min(float(timeout), 120)), fresh=fresh)


def maintain(force=False):
    """Probe valid app sessions, then try local SSO once; persist a retry cooldown."""
    _require_personal_mode()
    old = read_status()
    same_state = old.get('application_state_stamp') == _stamp()
    next_probe = old.get('next_probe_at', 0)
    if not isinstance(next_probe, (int, float)):
        next_probe = 0
    if (not force and same_state and old.get('status') == 'needs_login' and time.time() < next_probe
            and not okta_since(next_probe - COOLDOWN)):
        return {**old, 'checked': False}
    if A.STATE_FILE.is_file():
        try:
            from . import attendance_http
            try:
                attendance_http.keepalive()
            except attendance_http.FastPathUnavailable:
                A.keepalive()
        except A.AttendanceAuthError:
            pass
        else:
            if old.get('status') == 'needs_login':
                from . import attendance_auto
                attendance_auto.record_login()
            return record('authenticated', authenticated=True, checked=True)
    try:
        return renew()
    except A.AttendanceAuthError:
        # An unavailable IdP session is not recovered by repeatedly using an expired app cookie.
        return record('needs_login', authenticated=False, checked=True,
                      next_probe_at=time.time() + COOLDOWN,
                      action='Run monash attendance login locally; complete Monash sign-in/MFA')
