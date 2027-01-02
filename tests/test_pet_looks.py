"""桌宠的形象和动作：每个都画得完整，换得了、关得掉，有事要提醒的时候不乱动。"""
import json
import re
import struct
import sys
import time

import pytest

from woban import desk, desk_pages, jobs, pet, pet_alerts, pet_art, pet_looks, pet_moves, shortcut, update_check
from woban.pet_looks import BODY_H, BODY_W, DEFAULT, LEFT, LOOKS, TOP, H, W
from woban.pet_moves import MOVES, PACKS, THINGS

from test_desk import Browser

HOUR = 3600


# ---------------------------------------------------------------- 画面

@pytest.mark.parametrize("look", LOOKS)
def test_every_look_is_complete_in_every_mood(look):
    calm = {look: pet_art.portrait(look=look) for look in LOOKS}
    assert [name for name, picture in calm.items() if picture == calm[look]] == [look]              # 和别的都不一样
    assert len({str(pet_art.frame(mood, look=look)) for mood in pet_art.MOODS}) == len(pet_art.MOODS)
    assert pet_art.frame(blink=True, look=look) != pet_art.frame(look=look)
    for mood in pet_art.MOODS:
        for step in range(4):
            for walking in (False, True):
                rows = pet_art.frame(mood, step, walking=walking, look=look)
                assert len(rows) == H and {len(row) for row in rows} == {W}
                assert pet_art.frame(mood, step, walking=walking, flip=True, look=look) == [row[::-1] for row in rows]
                drawn = [(x, y) for y, row in enumerate(rows) for x, colour in enumerate(row) if colour]
                assert len(drawn) > 300 and pet.Pet.KEY not in {colour for row in rows for colour in row}
                assert all(LEFT <= x < LEFT + BODY_W and TOP <= y < TOP + BODY_H for x, y in drawn), (mood, step, walking)      # 网页和图标上只留这一块


@pytest.mark.parametrize("move", MOVES)
def test_every_move_works_for_every_look(move, monkeypatch):
    """举着的、飞着的都在画面里，不会被窗口边切掉；每个动作真的会动。"""
    cut = set()

    class Watched(pet_looks.Grid):
        def box(self, x, y, w, h, colour):
            if x + self.dx < 0 or x + w + self.dx > W or y + self.dy < 0:            # 下面不算：趴着的时候身子本来就埋下去一截
                cut.add((x, y))
            super().box(x, y, w, h, colour)
    monkeypatch.setattr(pet_art, "Grid", Watched)
    m = MOVES[move]
    assert m.pack in PACKS and 0 <= m.still < m.length and 1.5 < m.length * m.ms / 1000 < 12
    for name, look in LOOKS.items():
        poses = list(dict.fromkeys(m.pose(n, look) for n in range(m.length)))
        assert len(poses) > 2, move
        for pose in poses if name == DEFAULT else poses[::4]:                        # 每个形象都画全太慢，别的隔几格看一眼
            rows = pet_art.draw(name, pose)
            assert len(rows) == H and {len(row) for row in rows} == {W} and pet.Pet.KEY not in {colour for row in rows for colour in row}
        for what, x, y in {(what, x + pose.x, y + pose.y) for pose in poses for what, x, y in pose.things}:
            kind = what.split("|")[0]
            if kind in THINGS:
                art = THINGS[kind][0]
                assert -LEFT < x and x + len(art[0]) < W - LEFT and -TOP < y and y + len(art) <= BODY_H, (move, name, what, x, y)       # 四周还要留一格描边
    assert not cut, (move, sorted(cut)[:5])


def test_everything_has_a_name_in_both_languages():
    for lang, words in desk_pages.WORDS.items():
        names = [words[key] for key in (*(f"look_{k}" for k in LOOKS), *(f"move_{k}" for k in MOVES), *(f"pack_{k}" for k in PACKS))]
        assert all(names) and len(set(names)) == len(names), lang
    assert {k for look in LOOKS.values() for k in [look.food]} <= set(THINGS) and all(rows and len({len(r) for r in rows}) == 1 for rows, _ in THINGS.values())
    assert sorted(k for pack in PACKS for k in pet_moves.of(pack)) == sorted(MOVES)


def test_pictures_and_icons_follow_the_look():
    data = pet_art.strip("koala", "read")
    assert data.startswith(b"\x89PNG") and struct.unpack(">II", data[16:24]) == (W * MOVES["read"].length, H)
    assert data != pet_art.strip("cat", "read") and pet_art.strip("koala", "read") is data            # 画过的不再画
    for make in (lambda look: pet_art.ico((16, 32), look), lambda look: pet_art.png(36, look), lambda look: pet_art.argb(22, look)):
        assert len({make(look) for look in LOOKS}) == len(LOOKS)


@pytest.mark.parametrize("look", LOOKS)
def test_icons_of_every_size_show_the_whole_animal(look):
    """任务栏右下角的只有 16 到 24，也要是完整的一只，不能切掉耳朵和帽子；桌面上的 48 要放得满，不能缩在中间。"""
    def shape(rows):
        xs, ys = zip(*((x, y) for y, row in enumerate(rows) for x, colour in enumerate(row) if colour))
        wide, tall = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        return wide / tall, len(xs) / (wide * tall), max(wide, tall)
    whole = shape(pet_art.portrait(look=look))
    for size in (16, 20, 22, 24, 30, 32, 36, 40, 48, 60, 64, 72, 96, 256):
        rows = pet_art._square(size, look)
        got = shape(rows)
        assert len(rows) == size and {len(row) for row in rows} == {size} and len(pet_art.argb(size, look)) == 4 * size * size
        assert abs(got[0] / whole[0] - 1) < 0.05 and abs(got[1] - whole[1]) < 0.06 and got[2] > 0.7 * size, (size, got, whole)


# ---------------------------------------------------------------- 网页

@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setattr(desk, "DATA_DIR", tmp_path)
    monkeypatch.setattr(jobs, "last_sync_at", lambda *a: "2026-09-14T01:00:00+00:00")
    saved = []
    d = desk.Desk({}, lambda: saved.append(json.dumps(d.state)), lang="en")
    try:
        yield d, Browser(d), saved
    finally:
        d.close()


def _pressed(text):
    return re.findall(r'name="value" value="(\w+)" aria-pressed="true"', text)


def test_choose_a_look_on_the_page(page):
    d, b, saved = page
    text = b.get("/pet")[2]
    assert _pressed(text) == [DEFAULT] and all(f">{desk_pages.WORDS['en'][f'look_{k}']}</button>" in text for k in LOOKS)
    before = text[text.index("<header"):text.index("</header>")]
    status, headers, _ = b.post("/do/set", key="look", value="koala", back="/pet", csrf=d.csrf)
    assert status == 303 and headers["Location"] == "/pet" and json.loads(saved[-1])["look"] == "koala"
    text = b.get("/pet")[2]
    assert _pressed(text) == ["koala"] and "/pet.png?look=koala&amp;move=read" in text and 'href="/favicon.ico?look=koala"' in text
    assert text[text.index("<header"):text.index("</header>")] != before                               # 每一页最上面的也换了
    b.post("/do/set", key="look", value="<dragon>", back="/pet", csrf=d.csrf)
    assert d.state["look"] == "koala"
    assert b.post("/do/set", key="look", value="cat", back="/pet", csrf="wrong")[0] == 403 and d.state["look"] == "koala"


def test_switch_groups_of_moves_and_try_one(page):
    d, b, _ = page
    text = b.get("/pet")[2]
    assert text.count('aria-checked="true"') == len(PACKS) and all(f'name="move" value="{k}"' in text for k in MOVES)
    for pack in ("music", "study", "music"):
        b.post("/do/set", key=f"pack-{pack}", value="0", back="/pet", csrf=d.csrf)
    assert d.state["still"] == ["study", "music"]
    assert b.get("/pet")[2].count('<section class="pack off"') == 2
    b.post("/do/set", key="pack-study", value="1", back="/pet", csrf=d.csrf)
    b.post("/do/set", key="pack-unknown", value="0", back="/pet", csrf=d.csrf)
    assert d.state["still"] == ["music"]
    assert b.post("/do/act", move="dance", csrf=d.csrf)[1]["Location"] == "/pet?did=dance" and d.wish == "dance"        # 关着的也能点来看
    assert b.get("/pet?did=dance")[2].count('class="film on"') == 1
    d.wish = ""
    assert b.post("/do/act", move="<script>", csrf=d.csrf)[1]["Location"] == "/pet" and not d.wish
    assert b.get("/pet?did=%3Cscript%3Ealert(1)%3C/script%3E")[2].count('class="film on"') == 0
    assert b.post("/do/act", move="dance", csrf="wrong")[0] == 403 and not d.wish


def test_pictures_are_only_drawn_for_known_names(page):
    _, b, _ = page
    status, headers, _ = b.get("/pet.png?look=cat&move=wave")
    assert status == 200 and headers["Content-Type"] == "image/png"
    assert {b.get(f"/pet.png?{q}")[0] for q in ("look=cat", "move=wave", "look=dragon&move=wave", "look=cat&move=fly", "")} == {404}
    icons = {b.get(f"/favicon.ico?look={k}")[2] for k in ("cat", "koala")}
    assert len(icons) == 2 and b.get("/favicon.ico?look=dragon")[2] == b.get("/favicon.ico")[2]


def test_the_page_opens_before_the_first_sync_and_leads_back(page, monkeypatch):
    d, b, _ = page
    monkeypatch.setattr(desk, "never_synced", lambda: True)
    text = b.get("/pet")[2]
    assert '<a class="do" href="/setup">Back to the guide</a>' in text and "<header" not in text
    d.state["name"] = "Biscuit"
    assert '<a href="/pet">Change its look</a>' in b.get("/setup")[2]
    monkeypatch.setattr(desk, "never_synced", lambda: False)
    assert 'href="/pet"' in b.get("/settings")[2] and "Back to the guide" not in b.get("/pet")[2]


# ---------------------------------------------------------------- 桌面上的那只

@pytest.fixture
def p(monkeypatch):
    if pet.problem():
        pytest.skip("No desktop")
    monkeypatch.setattr(pet, "presenting", lambda: False)
    monkeypatch.setattr(pet_alerts, "quiet_now", lambda now: False)
    monkeypatch.setattr(pet, "never_synced", lambda: False)
    monkeypatch.setattr(update_check, "info", lambda: None)
    try:
        p = pet.Pet(lambda: {"due": []}, lang="en", dark=False)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"No desktop: {type(e).__name__} {e}")
    p.data = {"due": []}
    p.place(300, 400)
    yield p
    try:
        p.root.destroy()
    except Exception:  # noqa: BLE001
        pass
    pet.STATE_FILE.unlink(missing_ok=True)


def _shown(p):
    return next(key for key, image in p.images.items() if image is p.label.image)


def _worn(monkeypatch, start):
    """start 做完以后，桌面上的图标依次换成了哪些形象。换图标的是另一个线程。"""
    worn = []
    monkeypatch.setattr(shortcut, "wear", lambda look: (time.sleep(0.05), worn.append(look)))
    count, end = start(), time.monotonic() + 10
    while len(worn) < count and time.monotonic() < end:
        time.sleep(0.01)
    return worn


def test_the_icons_on_the_desktop_change_too(p, monkeypatch):
    def change():
        for look in ("koala", "cat"):                           # 连着点了两个，最后留下的是后一个
            p.state["look"] = look
            p.tick()
        return 2
    assert _worn(monkeypatch, change)[-1] == "cat"
    for name in ("open_tray", "refresh", "tick", "later"):
        monkeypatch.setattr(p, name, lambda *a: None)
    monkeypatch.setattr(p.root, "mainloop", lambda: None)
    assert _worn(monkeypatch, lambda: p.run() or 1) == ["cat"]                # 从只有袋熊图标的版本更新来的，打开以后也就对了


def test_a_new_look_appears_at_once_and_waves(p):
    before = p.label.image
    dressed = []
    p.tray = type("Tray", (), {"shown": True, "place": "tray", "update": lambda *a: None, "dress": lambda self, icon, look: dressed.append((icon.read_bytes()[:4], look))})()
    p.state["look"] = "koala"                                   # 网页上点了考拉
    p.tick()
    assert p.look == "koala" and p.move == "wave" and p.label.image is not before and _shown(p)[0] == "koala" and len(dressed) == 1 and dressed[0][1] == "koala"
    p.play(MOVES["wave"].length)
    assert p.move is None and _shown(p)[0] == "koala"
    p.tray = None


def test_moves_play_to_the_end_then_it_stands_still(p):
    standing = p.pose()
    p.act("read")
    seen = []
    for beat in range(MOVES["read"].length):
        assert p.move == "read" and p.beat == beat and p.pose() == MOVES["read"].pose(beat, LOOKS[p.look])
        seen.append(_shown(p)[1])
        p.tick()                                                # 桌宠平时的那一拍不会打乱动作
        assert p.beat == beat
        p.play(beat + 1)
    assert p.move is None and len(set(seen)) > 3 and p.pose().things == () and p.pose().arms == standing.arms
    assert len(p.images) <= pet.KEEP_IMAGES


def test_it_moves_by_itself_when_that_does_not_disturb(p, monkeypatch):
    def due():
        p.rest()
        p.next_move = 0
        p.tick()
        moved = p.move or p.walk_until > time.time()
        p.rest()
        return bool(moved)
    assert due()
    assert p.next_move > time.time() + pet.EVERY[0] - 5
    p.state["mute_until"] = time.time() + HOUR                  # 说了今天别打扰
    assert not due()
    p.state["mute_until"] = 0
    monkeypatch.setattr(pet_alerts, "quiet_now", lambda now: True)
    assert p.mood() == "sleep" and not due()                    # 夜里
    monkeypatch.setattr(pet_alerts, "quiet_now", lambda now: False)
    p.show_card()
    assert not due()
    p.close("card")
    p.say({"course": "", "title": "x", "note": "y", "url": None, "plain": True})
    assert not due()
    p.close("bubble")
    p.hide(True)
    assert not due()
    p.hide(False)
    p.state["still"] = list(PACKS)                              # 全关掉了
    assert not due() and p.pick() == ""


def test_it_picks_from_what_is_on_and_not_twice_in_a_row(p):
    p.state["still"] = [pack for pack in PACKS if pack not in ("music", "rest")]
    picked = []
    for _ in range(60):
        p.last = p.pick()
        picked.append(p.last)
    assert set(picked) == {"listen", "dance", "yawn", "nap"} and all(a != b for a, b in zip(picked, picked[1:]))
    p.state["still"] = [pack for pack in PACKS if pack != "walk"]
    p.last = "walk"
    assert p.pick() == "walk"                                   # 只剩一个的时候就只能是它


def test_it_only_studies_when_something_is_due_soon(p):
    p.data = {"due": [{"id": 1, "course": "FIT2102", "activity": "Quiz", "kind": "due", "due_ts": time.time() + 2 * HOUR}]}
    assert p.mood() == "urgent"
    p.next_move = 0
    p.tick()
    assert p.bubble and p.move is None                          # 先把要交的说出来，收起来以后再动
    p.close("bubble")
    p.tick()
    assert p.move in pet_moves.of("study") and {p.pick() for _ in range(40)} <= set(pet_moves.of("study"))
    p.state["still"] = ["study"]
    assert p.pick() == ""
    p.data = {"due": []}
    assert p.pick()


def test_a_click_or_a_message_stops_the_move(p):
    click = type("Click", (), {"x_root": 310, "y_root": 420})()
    p.act("lift")
    p.press(click)
    assert p.move is None
    p.release(click)
    assert p.card is not None
    p.close("card")
    p.act("lift")
    p.say({"course": "", "title": "x", "note": "y", "url": None, "plain": True})
    assert p.move is None and p.bubble is not None


def test_a_move_picked_on_the_page_is_shown_even_when_minimised(p):
    p.tray = type("Tray", (), {"shown": True, "place": "tray", "update": lambda *a: None, "note": lambda *a: True})()
    p.minimise()
    assert p.hidden
    p.desk.wish = "bubble"
    p.tick()
    assert p.move == "bubble" and not p.hidden and not p.state["away"] and p.desk.wish == ""
    p.say({"course": "", "title": "x", "note": "y", "url": None, "plain": True})
    p.desk.wish = "dance"
    p.tick()
    assert p.move == "dance" and p.bubble                       # 还没看的提醒不会因为点了动作就没了
    p.close("bubble")
    p.act("nonsense")
    assert p.move is None
    p.hide(True)
    p.act("read")
    assert p.move is None                                       # 藏着的时候不用动
    p.tray = None


def test_the_window_has_room_around_the_pet_on_every_side_of_the_screen(p, monkeypatch):
    """窗口比形象大一圈；放在主屏左边、上边的显示器上，坐标是负的，也要在原来的地方。"""
    asked, move = [], p.root.geometry
    monkeypatch.setattr(p.root, "geometry", lambda text: (asked.append(text), move(text)))
    monkeypatch.setattr(p, "area", lambda: (-2000, -1000, 5000, 3000))
    monkeypatch.setattr(pet, "screen_at", lambda x, y: None)
    for x, y in ((300, 400), (0, 0), (-1500, 50), (200, -700)):
        p.place(x, y)
        p.root.update()
        left, top = x - LEFT * p.scale, y - TOP * p.scale
        assert asked[-1] == f"{W * p.scale}x{H * p.scale}+{left}+{top}"
        if sys.platform != "darwin" or top > 100:               # 苹果系统不让窗口盖住最上面的菜单栏，会自己往下挪
            assert (p.root.winfo_x(), p.root.winfo_y()) == (left, top)
        assert (p.root.winfo_width(), p.root.winfo_height()) == (W * p.scale, H * p.scale) and (p.w, p.h) == (BODY_W * p.scale, BODY_H * p.scale)
    if sys.platform != "darwin":
        p.show_card()
        p.root.update()
        assert abs(p.card.winfo_x() + p.card.winfo_width() - (200 + p.w)) < 30 and p.card.winfo_y() < 0


def test_a_damaged_choice_falls_back(monkeypatch):
    pet.STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        for look, still, want in (("dragon", ["music", "fly", 3], ["music"]), (None, "music", []), (["cat"], None, [])):
            pet.STATE_FILE.write_text(json.dumps({"look": look, "still": still}), encoding="utf-8")
            state = pet.load_state()
            assert state["look"] == DEFAULT and state["still"] == want
        pet.STATE_FILE.write_text(json.dumps({"look": "cat", "still": ["walk", "study"]}), encoding="utf-8")
        state = pet.load_state()
        assert state["look"] == "cat" and state["still"] == ["study", "walk"]
    finally:
        pet.STATE_FILE.unlink(missing_ok=True)
