"""Linux 面板图标：和真的面板一样，把字节发过来、解析发回去的字节。不需要 Linux，也不连真的总线。"""
import itertools
import queue
import time

import pytest

jeepney = pytest.importorskip("jeepney")

from jeepney import DBusAddress, HeaderFields, MessageType, Parser, new_error, new_method_call, new_method_return, new_signal  # noqa: E402

from woban import pet_art, tray_linux as T  # noqa: E402

ITEMS = [("update", "Update to 9"), ("", ""), ("away", "Mini_mise"), ("quit", "Quit")]


def _over_the_wire(message, serial):
    parser = Parser()
    parser.add_data(message.serialise(serial=serial))
    return parser.get_next_message()


class Bus:
    """总线和面板那一头。answer(member) 决定怎么回话。"""

    def __init__(self, answer=lambda member: True):
        self.outgoing_serial, self.serials = itertools.count(1), itertools.count(1000)
        self.inbox: queue.Queue = queue.Queue()
        self.sent, self.closed, self.answer = [], False, answer

    def send(self, message, serial=None):
        serial = next(self.outgoing_serial) if serial is None else serial
        message = _over_the_wire(message, serial)
        self.sent.append(message)
        if message.header.message_type is MessageType.method_call:
            member = message.header.fields[HeaderFields.member]
            self.give(new_method_return(message, "u", (77,)) if self.answer(member) else new_error(message, "org.freedesktop.DBus.Error.ServiceUnknown"))

    def give(self, message):
        self.inbox.put(_over_the_wire(message, next(self.serials)))

    def receive(self, timeout):
        try:
            return self.inbox.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError from None

    def close(self):
        self.closed = True

    def ask(self, path, interface, member, signature=None, body=()):
        """面板来问一句，返回回答。"""
        before = len(self.sent)
        self.give(new_method_call(DBusAddress(path, ":1.5", interface), member, signature, body))
        assert _until(lambda: len(self.sent) > before)
        return self.sent[-1]


def _until(ready):
    end = time.monotonic() + 3
    while not ready() and time.monotonic() < end:
        time.sleep(0.01)
    return ready()


@pytest.fixture
def make(tmp_path):
    made = []

    def build(bus, launcher=lambda: False):
        said = []
        made.append(T.Tray(tmp_path / "tray.png", "Dot", ITEMS, said.append, launcher, lambda: bus))
        return made[-1], said
    yield build
    for t in made:
        t.close()


def test_the_panel_can_draw_the_icon_and_open_the_menu(make):
    bus = Bus()
    tray, said = make(bus)
    assert tray.shown and tray.place == "panel"
    calls = {m.header.fields.get(HeaderFields.member): m for m in bus.sent}
    assert calls["RegisterStatusNotifierItem"].body == calls["RequestName"].body[:1] == (tray.name,)
    about = bus.ask("/StatusNotifierItem", T.PROPERTIES, "GetAll", "s", ("org.kde.StatusNotifierItem",)).body[0]
    assert about["Title"] == ("s", "Dot") and about["Menu"] == ("o", "/MenuBar") and about["ItemIsMenu"] == ("b", False)
    partly = {255 * n // whole for whole in (4, 9) for n in range(whole + 1)}           # 放大一倍半这种大小，边上的像素只盖住一部分
    for w, h, pixels in about["IconPixmap"][1]:
        assert len(pixels) == w * h * 4 and {0, 255} <= set(pixels[::4]) <= partly      # 透明度在每个像素的第一个字节
    assert bus.ask("/StatusNotifierItem", T.PROPERTIES, "Get", "ss", ("org.kde.StatusNotifierItem", "Status")).body == (("s", "Active"),)
    version, (root, props, children) = bus.ask("/MenuBar", "com.canonical.dbusmenu", "GetLayout", "iias", (0, -1, [])).body
    assert root == 0 and props == {"children-display": ("s", "submenu")}
    rows = [child[1] for child in children]
    assert [r[1].get("label", ("s", "-"))[1] for r in rows] == ["Update to 9", "-", "Mini__mise", "Quit"] and rows[1][1]["type"] == ("s", "separator")
    click = {r[1]["label"][1]: r[0] for r in rows if "label" in r[1]}
    bus.ask("/MenuBar", "com.canonical.dbusmenu", "Event", "isvu", (click["Quit"], "hovered", ("s", ""), 0))
    bus.ask("/MenuBar", "com.canonical.dbusmenu", "Event", "isvu", (click["Quit"], "clicked", ("s", ""), 0))
    bus.ask("/StatusNotifierItem", "org.kde.StatusNotifierItem", "Activate", "ii", (5, 5))
    assert said == ["quit", "open"]
    tray.update("Dot", ITEMS[2:])                                                       # 菜单短了，编号不能跟着错位
    assert _until(lambda: bus.sent[-1].header.fields.get(HeaderFields.member) == "LayoutUpdated") and bus.sent[-1].body == (version + 1, 0)
    bus.ask("/MenuBar", "com.canonical.dbusmenu", "Event", "isvu", (click["Quit"], "clicked", ("s", ""), 0))
    bus.ask("/MenuBar", "com.canonical.dbusmenu", "Event", "isvu", (click["Update to 9"], "clicked", ("s", ""), 0))
    assert said == ["quit", "open", "quit"]
    for member, signature, body in (("AboutToShow", "i", (0,)), ("GetGroupProperties", "aias", ([], [])), ("GetProperty", "is", (click["Quit"], "label")),
                                    ("AboutToShowGroup", "ai", ([0],)), ("EventGroup", "a(isvu)", ([(click["Quit"], "clicked", ("s", ""), 0)],))):
        assert bus.ask("/MenuBar", "com.canonical.dbusmenu", member, signature, body).header.message_type is MessageType.method_return, member
    assert bus.ask("/MenuBar", "com.canonical.dbusmenu", "Nonsense").header.message_type is MessageType.error and tray.shown


def test_a_desktop_without_a_panel_for_icons(make):
    bus, here = Bus(lambda member: member != "RegisterStatusNotifierItem"), [False]
    tray, said = make(bus, lambda: here[0])
    assert not tray.shown                                                               # 藏起来就找不到了，所以不让藏
    here[0] = True
    assert tray.shown and tray.place == "apps"                                          # 应用列表里有安伴
    bus.answer = lambda member: True
    bus.give(new_signal(DBusAddress("/org/freedesktop/DBus", interface="org.freedesktop.DBus"), "NameOwnerChanged", "sss",
                        ("org.kde.StatusNotifierWatcher", "", ":1.9")))
    assert _until(lambda: tray.registered) and tray.place == "panel"                    # 面板后来才启动


def test_notifications_can_be_clicked(make):
    bus = Bus()
    tray, said = make(bus)
    assert tray.note("Due soon", "a < b & c", "To do")
    assert _until(lambda: tray.notes == {77})
    sent = next(m for m in bus.sent if m.header.fields.get(HeaderFields.member) == "Notify")
    assert sent.body[3:6] == ("Due soon", "a &lt; b &amp; c", ["default", "To do"])          # 没有字的话，Xfce 上是个空白按钮
    for number in (5, 77):
        bus.give(new_signal(T.NOTES, "ActionInvoked", "us", (number, "default")))
    assert _until(lambda: said == ["note"])


def test_the_pet_shows_itself_when_the_bus_goes_away(make):
    bus = Bus()
    tray, _ = make(bus, lambda: True)

    def gone(timeout):
        raise ConnectionResetError
    bus.receive = gone
    assert _until(lambda: not tray.shown) and bus.closed and tray.note("x", "y", "z") is False


def test_the_icon_changes_with_the_look(make, tmp_path):
    bus = Bus()
    tray, _ = make(bus)
    before = tray._item_properties()["IconPixmap"]
    tray.dress(tmp_path / "tray.png", "koala")
    assert _until(lambda: any(m.header.fields.get(HeaderFields.member) == "NewIcon" for m in bus.sent))
    assert tray._item_properties()["IconPixmap"] != before and tray.pixmaps[0][2] == pet_art.argb(22, "koala")


def test_icon_pixels_match_the_picture():
    assert len(pet_art.argb(32)) == 32 * 32 * 4 and pet_art.argb(22).count(b"\xff\x24\x47\xd6") > 5      # 学士帽的蓝色
