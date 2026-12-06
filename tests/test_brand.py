"""LK IHC as a brand: a project as the controller gives it, and its notifications, through the real manager."""
import json
import threading
import time

import pytest
from ovos_bus_client.message import Message

from ovos_home_plugin_ihc import IHCBrand, address, read_project, value_state
from ovos_phal_plugin_home import BrandStorage, HomePlugin

PROJECT = """<?xml version="1.0" encoding="UTF-8"?>
<utcs_project version="3.0">
 <groups>
  <group name="Stue" id="_0x1a">
   <product_airlink product_identifier="_0x4406" id="_0x100" name="Combi dimmer 4 tryk" position="Loftlampe">
    <airlink_dimming id="_0x101" name="Dæmper"/>
   </product_airlink>
   <product_dataline product_identifier="_0x2124" id="_0x110" name="Temperaturføler" note="Ved sofaen">
    <resource_temperature id="_0x111"/>
   </product_dataline>
   <product_dataline product_identifier="_0x210e" id="_0x120" name="PIR" position="Bevægelse">
    <dataline_input id="_0x121"/>
    <dataline_input id="_0x122"/>
   </product_dataline>
   <product_dataline product_identifier="_0x9999" id="_0x130" name="Ukendt produkt"/>
  </group>
  <group name="Køkken" id="_0x2b">
   <product_dataline product_identifier="_0x2201" id="_0x200" name="Stikkontakt" position="Kaffemaskine">
    <dataline_output id="_0x201"/>
   </product_dataline>
   <product_dataline product_identifier="_0x2109" id="_0x210" name="Magnetkontakt" position="Vindue">
    <dataline_input id="_0x211"/>
   </product_dataline>
   <product_dataline product_identifier="_0x210c" id="_0x220" name="Vandføler">
    <dataline_input id="_0x221"/>
    <dataline_input id="_0x222" setting="yes"/>
   </product_dataline>
  </group>
  <group name="Bryggers" id="_0x3c"/>
 </groups>
</utcs_project>"""


class FakeController:
    def __init__(self, url, user, password):
        self.ok = (url, user, password) == ("http://192.168.1.3", "admin", "hemmelig")
        self.values = {0x101: 60, 0x111: 21.25, 0x121: False, 0x201: False, 0x211: True, 0x221: False}
        self.set_calls, self.listeners = [], {}

    def authenticate(self):
        return self.ok

    def disconnect(self, timeout=None):
        pass

    def get_project(self):
        return PROJECT

    def get_runtime_values(self, ids):
        return {i: self.values[i] for i in ids if i in self.values}

    def add_notify_event(self, rid, callback, delayed=False):
        self.listeners[rid] = callback
        return True

    def set_runtime_value_int(self, rid, value):
        self.set_calls.append((rid, value))
        return True

    def set_runtime_value_bool(self, rid, value):
        self.set_calls.append((rid, value))
        return True

    def notify(self, rid, value):      # as ihcsdk's notify thread does
        threading.Thread(target=self.listeners[rid], args=(rid, value)).start()


class Bus:
    def __init__(self):
        self.handlers, self.emitted, self.lock = {}, [], threading.Lock()

    def on(self, t, h):
        self.handlers.setdefault(t, []).append(h)

    def once(self, t, h):
        self.on(t, h)

    def remove(self, t, h):
        pass

    def emit(self, m):
        json.dumps(m.data)
        with self.lock:
            self.emitted.append(m)
        for h in list(self.handlers.get(m.msg_type, [])):
            h(m)

    def last(self, t):
        with self.lock:
            return next((m for m in reversed(self.emitted) if m.msg_type == t), None)


def ask(bus, t, data=None):
    bus.emit(Message(t, data or {}))
    return bus.last(t + ".response").data


def wait(check, seconds=3):
    end = time.time() + seconds
    while not check() and time.time() < end:
        time.sleep(0.02)
    return check()


def make(tmp_path, password="hemmelig"):
    bus = Bus()
    storage = BrandStorage(tmp_path, "ihc")
    storage.save({"url": "192.168.1.3", "username": "admin", "password": password})
    brand = IHCBrand({}, storage, controller_factory=FakeController)
    p = HomePlugin(bus=bus, config={"data_dir": str(tmp_path)}, brands={"ihc": brand})
    return bus, brand, p


@pytest.fixture
def home(tmp_path):
    bus, brand, p = make(tmp_path)
    assert wait(lambda: p.status.get("ihc") == "ok")
    yield bus, brand, p
    p.shutdown()


def test_the_project():
    home, resources = read_project(PROJECT)
    d = {x.name: x for x in home.devices}
    # an unknown product, and a resource that is a setting, are left out; so is a room with nothing in it
    assert set(d) == {"Loftlampe", "Ved sofaen", "Bevægelse", "Kaffemaskine", "Vindue", "Vandføler"}
    assert [r.name for r in home.rooms] == ["Stue", "Køkken"]
    assert d["Loftlampe"].kind == "light" and set(d["Loftlampe"].capabilities) == {"on_off", "brightness"}
    assert d["Kaffemaskine"].kind == "outlet" and d["Vindue"].capabilities == {"contact": {}}
    assert d["Bevægelse"].capabilities == {"motion": {}} and 0x122 not in resources
    assert resources[0x101] == (str(0x100), "brightness", None) and 0x222 not in resources


def test_values():
    assert value_state("brightness", None, 0) == {"brightness": 0, "on": False}
    assert value_state("open", True, True) == {"open": False}      # a magnet contact: closed when true
    assert value_state("temperature", None, 21.25) == {"temperature": 21.2}
    assert address("192.168.1.3") == "http://192.168.1.3"


def test_a_wrong_password_says_so(tmp_path):
    bus, brand, p = make(tmp_path, password="forkert")
    assert wait(lambda: p.status.get("ihc") == "error")
    p.shutdown()


def test_through_the_manager(home):
    bus, brand, p = home
    got = {d["name"]: d for d in ask(bus, "ovos.home.get")["devices"]}
    lamp = got["Loftlampe"]
    assert lamp["room"] == "home:stue" and lamp["state"] == {"brightness": 60, "on": True}
    assert got["Vindue"]["state"] == {"open": False} and got["Ved sofaen"]["state"] == {"temperature": 21.2}
    assert ask(bus, "ovos.home.set", {"target": {"devices": [lamp["id"]]}, "set": {"brightness": 30}})["ok"]
    assert ask(bus, "ovos.home.set", {"target": {"devices": [lamp["id"]]}, "set": {"on": False}})["ok"]
    assert ask(bus, "ovos.home.set", {"target": {"devices": [got["Kaffemaskine"]["id"]]}, "set": {"on": True}})["ok"]
    assert brand.ihc.set_calls == [(0x101, 30), (0x101, 0), (0x201, True)]


def test_notifications(home):
    bus, brand, p = home
    ask(bus, "ovos.home.get")
    brand.ihc.notify(0x211, False)          # the window opens
    assert wait(lambda: bus.last("ovos.home.event") is not None)
    ev = bus.last("ovos.home.event").data
    assert (ev["type"], ev["room"]) == ("contact.opened", "home:køkken")
    brand.ihc.notify(0x221, True)
    assert wait(lambda: bus.last("ovos.home.event").data["type"] == "leak.detected")
    assert bus.last("ovos.home.event").data["severity"] == "alarm"
    brand.ihc.notify(0x101, 0)
    assert wait(lambda: ask(bus, "ovos.home.device.get", {"id": f"ihc:{0x100}"})["device"]["state"]["on"] is False)
