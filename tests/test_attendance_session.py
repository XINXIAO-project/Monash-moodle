import json
import ssl
import time
import urllib.error
from unittest.mock import Mock

import pytest

from woban import attendance as A, attendance_session as S, attendance_http as H, attendance_auto, browser_login as B, jobs, paths
from woban.local_state import file_lock


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setattr(A, 'CACHE_FILE', tmp_path / 'records.json')
    monkeypatch.setattr(H, 'CACHE_FILE', tmp_path / 'records.json')
    monkeypatch.setattr(A, 'STATE_FILE', tmp_path / 'application.json')
    monkeypatch.setattr(S, 'STATUS_FILE', tmp_path / 'auth.json')
    monkeypatch.setattr(attendance_auto, 'SESSION_FILE', tmp_path / 'lifetime.json')
    monkeypatch.setattr(S, 'load_settings', lambda: {})
    return tmp_path


def test_failed_session_is_throttled_and_replaced_state_is_rechecked(session, monkeypatch):
    monkeypatch.setattr(S, 'renew', Mock(side_effect=A.AttendanceAuthError('MFA required')))
    first = S.maintain()
    assert first['status'] == 'needs_login'
    assert S.maintain()['checked'] is False
    S.renew.assert_called_once()
    A.STATE_FILE.write_text('{}')
    check = Mock(return_value={'authenticated': True})
    monkeypatch.setattr(H, 'keepalive', check)
    assert S.maintain()['status'] == 'authenticated'
    check.assert_called_once()


def test_tls_fast_path_failure_uses_the_browser(session, monkeypatch):
    A.STATE_FILE.write_text('{}')
    monkeypatch.setattr(H, 'keepalive', Mock(side_effect=H.FastPathUnavailable('certificate chain')))
    browser = Mock(return_value={'authenticated': True})
    monkeypatch.setattr(A, 'keepalive', browser)
    assert S.maintain()['authenticated'] is True
    browser.assert_called_once()


def test_network_failures_are_not_classified_as_needing_login(session, monkeypatch):
    A.STATE_FILE.write_text('{}')
    monkeypatch.setattr(H, 'keepalive', Mock(side_effect=OSError('network down')))
    monkeypatch.setattr(S, 'renew', Mock())
    with pytest.raises(OSError):
        S.maintain()
    assert S.read_status() == {}
    S.renew.assert_not_called()


def test_expired_application_attempts_silent_local_recovery(session, monkeypatch):
    A.STATE_FILE.write_text('{}')
    monkeypatch.setattr(H, 'keepalive', Mock(side_effect=A.AttendanceAuthError('expired')))
    recovery = Mock(return_value={'status': 'recovered', 'authenticated': True})
    monkeypatch.setattr(S, 'renew', recovery)
    assert S.maintain()['status'] == 'recovered'
    recovery.assert_called_once()


PORTAL = {'domain': 'attendance.monash.edu.my', 'path': '/', 'secure': True}


@pytest.fixture
def window(session, monkeypatch):
    """假的登录窗口：停在 urls 上，页面上写着 text。started 里是它开过几次、是不是在后台。"""
    fake = Mock(urls=[A.ORIGIN + '/student/Default.aspx'], text='Attendance Units', started=[])
    fake.all_cookies.return_value = [
        {'name': 'StudentFedAuth', 'value': 'synthetic-app', 'expires': -1, 'httpOnly': True, 'session': True, 'priority': 'Medium', **PORTAL},
        {'name': 'idx', 'value': 'synthetic-okta', 'domain': 'monashuni.okta.com', 'path': '/', 'secure': True},
        {'name': 'other', 'value': 'x', 'domain': 'evil-attendance.monash.edu.my', 'path': '/'}]
    fake.page_urls.side_effect = lambda: fake.urls
    fake.run.side_effect = lambda host, script: fake.text if host == 'attendance.monash.edu.my' else None

    def start(url, headless=False, profile=None):
        fake.started.append((url, headless))
        return fake
    clock = [0.0]
    monkeypatch.setattr(B, 'Browser', start)
    monkeypatch.setattr(B, 'BROWSER_PROFILE', session / 'browser-profile')
    monkeypatch.setattr(paths, 'BROWSER_PROFILE', session / 'browser-profile')
    monkeypatch.setattr(B.time, 'sleep', lambda seconds: clock.__setitem__(0, clock[0] + seconds))
    monkeypatch.setattr(B.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(H, 'reach', Mock())
    monkeypatch.setattr(jobs, 'STATUS_FILE', session / 'status.json')
    (session / 'browser-profile' / 'Default').mkdir(parents=True)
    return fake


def test_the_shared_sign_in_brings_attendance_back(window):
    """和 Moodle 用同一个登录窗口：Okta 还认得它的话，考勤在后台就能登回去，只留下考勤网站自己的 cookie。"""
    assert S.renew()['status'] == 'recovered' and window.started == [(A.ORIGIN + '/student/Default.aspx', True)]
    state = json.loads(A.STATE_FILE.read_text())
    assert state == {'cookies': [{'name': 'StudentFedAuth', 'value': 'synthetic-app', 'expires': -1, 'httpOnly': True, 'sameSite': 'Lax', **PORTAL}], 'origins': []}
    assert 'okta' not in A.STATE_FILE.read_text() and S.read_status()['status'] == 'recovered'
    window.close.assert_called_once()


def test_signing_in_opens_a_window_only_when_it_has_to(window, session):
    assert A.login() == {'status': 'connected', 'saved': True} and [quiet for _, quiet in window.started] == [True]
    window.urls, window.started = ['https://monashuni.okta.com/app'], []

    def person():                                                       # 后台那次放弃以后，用户在窗口里登录
        if len(window.started) == 2:
            window.urls = [A.ORIGIN + '/student/Default.aspx']
        return window.urls
    window.page_urls.side_effect = person
    assert A.login()['saved'] and [quiet for _, quiet in window.started] == [True, False]
    assert B.okta_since(0) and S.read_status()['status'] == 'authenticated'
    (session / 'browser-profile' / 'Default').rmdir()                   # 从没登录过学校，不用先试
    window.started = []
    assert A.login()['saved'] and [quiet for _, quiet in window.started] == [False]


@pytest.mark.parametrize('urls, text', [(['https://monashuni.okta.com/app'], ''), ([A.ORIGIN + '/student/Default.aspx'], 'Your session has expired'),
                                        ([A.ORIGIN + '/student/Default.aspx'], None), (['https://attendance.monash.edu.my.example.edu/student/'], 'Attendance')])
def test_mfa_required_preserves_previous_application_state(window, urls, text):
    A.STATE_FILE.write_text('old application state')
    window.urls, window.text = urls, text
    with pytest.raises(A.AttendanceAuthError):
        S.renew(timeout=20)
    assert A.STATE_FILE.read_text() == 'old application state'
    window.close.assert_called_once()


def test_a_new_sign_in_before_the_old_one_ends(window):
    """登录还没过期也能换一份新的：先把窗口里旧的拿掉，不然网站直接就进去了。换不成的话，旧的照样能用，也不算过期。"""
    A.STATE_FILE.write_text('old application state')
    S.record('authenticated')
    before, window.urls = S.read_status(), ['https://monashuni.okta.com/app']
    with pytest.raises(A.AttendanceAuthError):
        S.renew(fresh=True)
    assert A.STATE_FILE.read_text() == 'old application state' and S.read_status() == before and attendance_auto._load() == {}
    window.urls = [A.ORIGIN + '/student/Default.aspx']
    assert S.renew(fresh=True)['status'] == 'recovered' and 'synthetic-app' in A.STATE_FILE.read_text()
    assert attendance_auto.hours_since_login() < 0.1 and window.started == [('about:blank', True)] * 2
    window.forget.assert_called_with('attendance.monash.edu.my')
    window.go.assert_called_with(A.ORIGIN + '/student/Default.aspx')


def test_no_network_is_not_a_failed_sign_in(window):
    H.reach.side_effect = urllib.error.URLError('no network')
    with pytest.raises(urllib.error.URLError):
        A.login()
    assert not window.started and S.read_status() == {}


def test_a_sign_in_elsewhere_ends_the_cooldown(window):
    """要本人登录以后一小时内不再试。可是刚在 Moodle 的登录窗口里登录过的话，马上就能登回去。"""
    window.urls = ['https://monashuni.okta.com/app']
    assert S.maintain()['status'] == 'needs_login' and S.maintain()['checked'] is False and len(window.started) == 1
    window.urls = [A.ORIGIN + '/student/Default.aspx']
    now = time.time()
    while time.time() < now + .001:             # Windows 上旧的 Python 时钟 16 毫秒才走一格，不等的话两件事是同一时刻
        pass
    B._okta_is_back()
    assert S.maintain()['status'] == 'recovered' and len(window.started) == 2


def test_another_sign_in_in_progress_is_not_an_expired_one(window, session):
    with file_lock(session / 'login-window.lock', timeout=0):
        with pytest.raises(B.LoginBusy):
            S.maintain()
    assert S.read_status() == {} and not window.started


@pytest.mark.parametrize('answer, error', [
    (urllib.error.URLError('no network'), urllib.error.URLError), (urllib.error.URLError(ssl.SSLCertVerificationError('chain')), None),
    (urllib.error.HTTPError(A.ORIGIN, 302, 'Found', {}, None), None), (None, None)])
def test_reaching_the_portal(monkeypatch, answer, error):
    monkeypatch.setattr(H, '_opener', lambda: Mock(open=Mock(side_effect=answer)))
    if error:
        with pytest.raises(error):
            H.reach()
    else:
        H.reach()


def test_materials_mode_cannot_recover_personal_sessions(session, monkeypatch):
    monkeypatch.setattr(S, 'load_settings', lambda: {'materials_only': True})
    with pytest.raises(PermissionError):
        S.maintain()
    with pytest.raises(PermissionError):
        S.renew()


def test_a_broken_file_does_not_block_attendance_for_good(session, monkeypatch):
    """Half-written or empty JSON: read the records again, sign in again."""
    monkeypatch.setattr(H, 'STATE_FILE', session / 'application.json')
    for path in (A.CACHE_FILE, attendance_auto.SESSION_FILE, H.STATE_FILE):
        path.write_bytes(bytes(40))
    assert A._load()['records'] == [] and attendance_auto._load() == {}
    with pytest.raises(A.AttendanceAuthError):
        H._state()
