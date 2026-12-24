"""試験用の偽BlueZ。引数で指定したシナリオの相手機器を演じ、受けた操作を標準出力に記録する。"""

import sys
from collections.abc import Callable
from typing import Any

from gi.repository import Gio, GLib

SCENARIO = sys.argv[1]
ADAPTER = "/org/bluez/hci0"
KEYBOARD = f"{ADAPTER}/dev_AA_00_00_00_00_01"
MOUSE = f"{ADAPTER}/dev_AA_00_00_00_00_02"
HID_UUID = "00001812-0000-1000-8000-00805f9b34fb"
SIGNATURES = {bool: "b", str: "s", list: "as"}

bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
agent: dict[str, str] = {}


def new_device(address: str, name: str, icon: str) -> dict[str, Any]:
    """未登録の機器の属性を作る。"""
    return {"Address": address, "Name": name, "Alias": name, "Icon": icon, "UUIDs": [HID_UUID],
            "Paired": False, "Bonded": False, "Trusted": False, "Connected": False}


devices = {KEYBOARD: new_device("AA:00:00:00:00:01", "TestKB", "input-keyboard"),
           MOUSE: new_device("AA:00:00:00:00:02", "TestMouse", "input-mouse")}
if SCENARIO == "registered":
    devices[KEYBOARD].update(Paired=True, Bonded=True)
if SCENARIO == "noicon":
    del devices[KEYBOARD]["Icon"]


def log(*values: object) -> None:
    """操作の記録を1行出力する。"""
    print(*values, flush=True)


def to_variants(props: dict[str, Any]) -> dict[str, GLib.Variant]:
    """属性をD-Busの値に変換する。"""
    return {key: GLib.Variant(SIGNATURES[type(value)], value) for key, value in props.items()}


def ask(method: str, args: GLib.Variant, done: Callable[[str], None]) -> None:
    """エージェントに要求を送り、応答（拒否ならエラー名）をdoneに渡す。"""
    def finish(_bus: Gio.DBusConnection, result: Gio.AsyncResult) -> None:
        try:
            reply = f"accepted {bus.call_finish(result).unpack()}"
        except GLib.Error as error:
            reply = Gio.DBusError.get_remote_error(error)
        log("agent", method, reply)
        done(reply)

    bus.call(agent["owner"], agent["path"], "org.bluez.Agent1", method, args, None, 0, 60_000, None, finish)


def toggle_connection() -> bool:
    """接続と切断を交互に繰り返す。"""
    devices[KEYBOARD]["Connected"] = not devices[KEYBOARD]["Connected"]
    return True


def complete_pairing(invocation: Gio.DBusMethodInvocation) -> None:
    """ペアリングを成功させる。"""
    devices[KEYBOARD].update(Paired=True, Bonded=SCENARIO != "nobond", Connected=True)
    if SCENARIO == "flap":
        GLib.timeout_add(700, toggle_connection)
    invocation.return_value(None)


def pair(invocation: Gio.DBusMethodInvocation) -> None:
    """シナリオに応じた認証を求め、応答に従ってペアリングを終える。"""
    def settle(reply: str) -> None:
        if reply.startswith("accepted"):
            complete_pairing(invocation)
        else:
            invocation.return_dbus_error("org.bluez.Error.AuthenticationRejected", "Authentication Rejected")

    if SCENARIO in ("passkey", "registered", "flap", "noicon", "nobond"):
        ask("DisplayPasskey", GLib.Variant("(ouq)", (KEYBOARD, 42, 0)),
            lambda _: ask("DisplayPasskey", GLib.Variant("(ouq)", (KEYBOARD, 42, 3)), settle))
    elif SCENARIO == "legacy":
        ask("DisplayPinCode", GLib.Variant("(os)", (KEYBOARD, "012345")), settle)
    elif SCENARIO == "legacyreq":
        ask("RequestPinCode", GLib.Variant("(o)", (KEYBOARD,)), settle)
    elif SCENARIO in ("confirm_y", "confirm_n"):
        ask("RequestConfirmation", GLib.Variant("(ou)", (KEYBOARD, 7)), settle)
    elif SCENARIO == "stranger":
        ask("RequestAuthorization", GLib.Variant("(o)", (MOUSE,)),
            lambda _: ask("RequestAuthorization", GLib.Variant("(o)", (KEYBOARD,)), settle))
    elif SCENARIO == "fail":
        invocation.return_dbus_error("org.bluez.Error.AuthenticationFailed", "Authentication Failed")
    else:
        complete_pairing(invocation)


def remove_device(path: str) -> None:
    """機器の登録を消す。registeredでは、1.5秒後に未登録の機器として再び見つかる。"""
    device = devices.pop(path)
    if SCENARIO == "registered":
        device.update(Paired=False, Bonded=False, Connected=False)
        GLib.timeout_add(1500, lambda: devices.update({path: device}))


def handle(_bus: Gio.DBusConnection, sender: str, path: str, _iface: str, method: str,
           params: GLib.Variant, invocation: Gio.DBusMethodInvocation) -> None:
    """BlueZのメソッド呼び出しに応じる。"""
    args = params.unpack()
    if method == "GetManagedObjects":
        found = {ADAPTER: {"org.bluez.Adapter1": to_variants({"Powered": SCENARIO != "off"})}}
        found |= {p: {"org.bluez.Device1": to_variants(device)} for p, device in devices.items()}
        invocation.return_value(GLib.Variant("(a{oa{sa{sv}}})", (found,)))
        return
    log("call", method, *args)
    if method == "Pair":
        pair(invocation)
        return
    if method == "Connect" and SCENARIO == "inprogress":
        invocation.return_dbus_error("org.bluez.Error.InProgress", "In Progress")
        return
    if method == "RegisterAgent":
        agent.update(owner=sender, path=args[0])
    elif method == "RemoveDevice":
        remove_device(args[0])
    invocation.return_value(None)


def set_property(_bus: Gio.DBusConnection, message: Gio.DBusMessage, incoming: bool) -> Gio.DBusMessage | None:
    """Properties.Setに応じる。GIOの組み込み処理に取られるため、メッセージの段階で受ける。"""
    if not incoming or message.get_member() != "Set":
        return message
    _iface, name, value = message.get_body().unpack()
    log("call Set", name, value)
    devices[message.get_path()][name] = value
    bus.send_message(Gio.DBusMessage.new_method_reply(message), Gio.DBusSendMessageFlags.NONE)
    return None


def export(path: str, interface: str, methods: str) -> None:
    """インターフェースを公開する。methodsは「名前:引数の型」を空白で区切ったもの。"""
    body = ""
    for method in methods.split():
        name, _, types = method.partition(":")
        body += f'<method name="{name}">' + "".join(f'<arg type="{t}"/>' for t in types) + "</method>"
    body = body.replace('<method name="GetManagedObjects">',
                        '<method name="GetManagedObjects"><arg type="a{oa{sa{sv}}}" direction="out"/>')
    node = Gio.DBusNodeInfo.new_for_xml(f'<node><interface name="{interface}">{body}</interface></node>')
    bus.register_object(path, node.interfaces[0], handle, None, None)


export("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
export("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent:os RequestDefaultAgent:o")
export(ADAPTER, "org.bluez.Adapter1", "StartDiscovery StopDiscovery RemoveDevice:o")
for device_path in (KEYBOARD, MOUSE):
    export(device_path, "org.bluez.Device1", "Pair Connect")
bus.add_filter(set_property)
Gio.bus_own_name_on_connection(bus, "org.bluez", 0, None, None)
log("ready")
GLib.MainLoop().run()
