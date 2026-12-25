"""Linux 面板里的图标，用各家桌面都认的 StatusNotifierItem 和 dbusmenu，经 D-Bus 说话（jeepney，纯 Python）。

KDE、Xfce、Cinnamon、MATE、LXQt、Budgie 和 Ubuntu 自带的 GNOME 都会显示它。没装扩展的 GNOME 不显示，
这时 shown 看应用列表里有没有窝伴：有的话藏起来也能从那里叫回来。提醒走系统通知，和图标在不在没关系。

连接只归这里的线程用，别的线程要发什么就放进 outbox。
"""
from __future__ import annotations

import html
import os
import threading
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jeepney import (DBusAddress, HeaderFields, MatchRule, Message, MessageFlag, MessageType, message_bus, new_error,
                     new_method_call, new_method_return, new_signal)
from jeepney.io.blocking import open_dbus_connection

from . import pet_art
from .pet_looks import DEFAULT

WATCHER = DBusAddress("/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher", "org.kde.StatusNotifierWatcher")
NOTES = DBusAddress("/org/freedesktop/Notifications", "org.freedesktop.Notifications", "org.freedesktop.Notifications")
ITEM = DBusAddress("/StatusNotifierItem", interface="org.kde.StatusNotifierItem")
MENU = DBusAddress("/MenuBar", interface="com.canonical.dbusmenu")
PROPERTIES, INTROSPECT = "org.freedesktop.DBus.Properties", "org.freedesktop.DBus.Introspectable"
SIZES = (22, 24, 32, 48, 64)
WAIT = 0.2                         # 多久看一眼有没有要发的


class Tray:
    def __init__(self, icon: Path, tip: str, items: list[tuple[str, str]], put: Callable[[str], None],
                 launcher: Callable[[], bool] = lambda: False, connect: Callable[[], Any] = open_dbus_connection, look: str = DEFAULT):
        self.icon, self.tip, self.items, self.put, self.launcher = icon, tip, items, put, launcher
        self.registered = self.closing = False
        self.revision = 1
        self.numbers: dict[str, int] = {}                # 菜单项的词 -> 编号，换了菜单也不变，点的时候不会错位
        self.outbox: deque[tuple[Message, str]] = deque()
        self.waiting: dict[int, str] = {}                # 发出去的序号 -> 在等什么的回话
        self.notes: set[int] = set()
        self.pixmaps = [(n, n, pet_art.argb(n, look)) for n in SIZES]
        self.conn = connect()
        self.name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self.outbox.append((message_bus.RequestName(self.name), ""))
        for rule in (MatchRule(type="signal", interface="org.freedesktop.DBus", member="NameOwnerChanged"),
                     MatchRule(type="signal", interface=NOTES.interface, member="ActionInvoked")):
            if rule.header_fields["member"] == "NameOwnerChanged":
                rule.add_arg_condition(0, WATCHER.bus_name)
            self.outbox.append((message_bus.AddMatch(rule), ""))
        self._register()
        self.asked = threading.Event()                   # 面板回过话了（收下了，或者说没有面板）
        self.thread = threading.Thread(target=self._run, name="woban-tray", daemon=True)
        self.thread.start()
        self.asked.wait(3)

    # ---- 桌宠的线程来叫

    @property
    def alive(self) -> bool:
        return self.thread.is_alive() and not self.closing

    @property
    def shown(self) -> bool:
        return self.alive and (self.registered or self.launcher())

    @property
    def place(self) -> str:
        return "panel" if self.registered else "apps"

    def update(self, tip: str, items: list[tuple[str, str]]) -> None:
        if tip != self.tip:
            self.tip = tip
            for name in ("NewTitle", "NewToolTip"):
                self.outbox.append((new_signal(ITEM, name), ""))
        if items != self.items:
            self.items = items
            self.revision += 1
            self.outbox.append((new_signal(MENU, "LayoutUpdated", "ui", (self.revision, 0)), ""))

    def dress(self, icon: Path, look: str) -> None:
        self.icon, self.pixmaps = icon, [(n, n, pet_art.argb(n, look)) for n in SIZES]
        self.outbox.append((new_signal(ITEM, "NewIcon"), ""))

    def note(self, title: str, text: str, button: str) -> bool:
        """系统通知，点它会放进来一个 "note"。有的桌面（Xfce）还会多画一个按钮，button 是上面的字。"""
        if self.alive:
            body = ("Woban", 0, str(self.icon), title, html.escape(text, quote=False), ["default", button], {"desktop-entry": ("s", "woban")}, -1)
            self.outbox.append((new_method_call(NOTES, "Notify", "susssasa{sv}i", body), "note"))
        return self.alive

    def close(self) -> None:
        self.closing = True
        self.thread.join(3)

    # ---- 自己的线程

    def _register(self) -> None:
        self.outbox.append((new_method_call(WATCHER, "RegisterStatusNotifierItem", "s", (self.name,)), "register"))

    def _run(self) -> None:
        try:
            while not self.closing:
                while self.outbox:
                    message, why = self.outbox.popleft()
                    number = next(self.conn.outgoing_serial)
                    if why:
                        self.waiting[number] = why
                    self.conn.send(message, serial=number)
                try:
                    message = self.conn.receive(timeout=WAIT)
                except TimeoutError:
                    continue
                self._handle(message)
        except Exception:  # noqa: BLE001  总线断了（注销、桌面崩了）：图标没了，桌宠自己会露出来
            pass
        finally:
            self.registered = False
            self.asked.set()
            self.conn.close()

    def _handle(self, message: Message) -> None:
        kind, fields = message.header.message_type, message.header.fields
        if kind is MessageType.method_call:
            answer = self._answer(fields.get(HeaderFields.interface), fields[HeaderFields.member], message.body)
            if not message.header.flags & MessageFlag.no_reply_expected:
                reply = new_error(message, "org.freedesktop.DBus.Error.UnknownMethod") if answer is None else new_method_return(message, *answer)
                self.conn.send(reply)
        elif kind is MessageType.signal:
            member = fields.get(HeaderFields.member)
            if member == "NameOwnerChanged" and message.body[0] == WATCHER.bus_name:
                self.registered = False
                if message.body[2]:                      # 面板比桌宠晚启动，或者重开过
                    self._register()
            elif member == "ActionInvoked" and message.body[0] in self.notes:
                self.put("note")
        else:
            why = self.waiting.pop(fields.get(HeaderFields.reply_serial, -1), "")
            good = kind is MessageType.method_return
            if why == "register":
                self.registered = good
                self.asked.set()
            elif why == "note" and good:
                self.notes.add(message.body[0])

    def _answer(self, interface: str | None, member: str, body: tuple) -> tuple | None:
        """别人来问或者来点。返回 (类型, 内容)；不认识的返回 None。"""
        if interface == PROPERTIES and member in ("Get", "GetAll"):
            found = self._item_properties() if body[0] == ITEM.interface else self._menu_properties() if body[0] == MENU.interface else {}
            if member == "GetAll":
                return "a{sv}", (found,)
            return ("v", (found[body[1]],)) if body[1] in found else None
        if interface == INTROSPECT:
            return "s", ('<node><interface name="org.kde.StatusNotifierItem"/><interface name="com.canonical.dbusmenu"/></node>',)
        if interface in (ITEM.interface, None) and member in ("Activate", "SecondaryActivate", "ContextMenu", "Scroll"):
            if member in ("Activate", "SecondaryActivate"):
                self.put("open")
            return ()
        return self._answer_menu(member, body) if interface in (MENU.interface, None) else None

    def _answer_menu(self, member: str, body: tuple) -> tuple | None:
        rows = self._rows()
        if member == "GetLayout":
            parent = body[0]
            children: list = [("(ia{sv}av)", (n, about, [])) for n, about in rows.items()] if parent == 0 and body[1] != 0 else []
            about = {"children-display": ("s", "submenu")} if parent == 0 else rows.get(parent, {})
            return "u(ia{sv}av)", (self.revision, (parent, about, children))
        if member == "GetGroupProperties":
            return "a(ia{sv})", ([(n, about) for n, about in rows.items() if not body[0] or n in body[0]],)
        if member == "GetProperty":
            found = rows.get(body[0], {}).get(body[1])
            return ("v", (found,)) if found else None
        if member in ("Event", "EventGroup"):
            for number, event, *_ in [body] if member == "Event" else body[0]:
                if event == "clicked":
                    self._clicked(number)
            return () if member == "Event" else ("ai", ([],))
        if member == "AboutToShow":
            return "b", (False,)
        if member == "AboutToShowGroup":
            return "aiai", ([], [])
        return None

    def _clicked(self, number: int) -> None:
        word = next((w for w, n in self.numbers.items() if n == number), None)
        if word in [w for w, _ in self.items]:           # 菜单打开着的时候那一项刚好没了
            self.put(word)

    def _rows(self) -> dict[int, dict[str, tuple[str, Any]]]:
        """编号 -> 这一项的样子。下划线在这里表示快捷键，要写两个。"""
        rows: dict[int, dict[str, tuple[str, Any]]] = {}
        for at, (word, label) in enumerate(self.items):
            if label:
                rows[self.numbers.setdefault(word, len(self.numbers) + 1)] = {"label": ("s", label.replace("_", "__"))}
            else:
                rows[1000 + at] = {"type": ("s", "separator")}
        return rows

    def _item_properties(self) -> dict[str, tuple[str, Any]]:
        return {"Category": ("s", "ApplicationStatus"), "Id": ("s", "woban"), "Title": ("s", self.tip), "Status": ("s", "Active"),
                "WindowId": ("i", 0), "IconName": ("s", ""), "IconThemePath": ("s", ""), "IconPixmap": ("a(iiay)", self.pixmaps),
                "OverlayIconName": ("s", ""), "OverlayIconPixmap": ("a(iiay)", []), "AttentionIconName": ("s", ""),
                "AttentionIconPixmap": ("a(iiay)", []), "AttentionMovieName": ("s", ""),
                "ToolTip": ("(sa(iiay)ss)", ("", [], self.tip, "")), "ItemIsMenu": ("b", False), "Menu": ("o", MENU.object_path)}

    def _menu_properties(self) -> dict[str, tuple[str, Any]]:
        return {"Version": ("u", 3), "TextDirection": ("s", "ltr"), "Status": ("s", "normal"), "IconThemePath": ("as", [])}
