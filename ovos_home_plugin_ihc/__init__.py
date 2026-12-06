"""ovos-home-plugin-ihc: LK IHC as one brand of the home.

The lights, outlets and sensors of an IHC installation become part of the one
home (ovos-PHAL-plugin-home), read from the project on the controller itself:
its groups are rooms, and its LK products – wireless and dataline dimmers,
relays and plug outlets, temperature, humidity and light sensors, magnet
contacts, PIR sensors, smoke and leak detectors – are devices. Which product
is what follows Home Assistant's IHC integration (its ihc_auto_setup.yaml).

It talks to the controller's own SOAP API on the LAN through ihcsdk, and
gets the controller's notifications when something changes. The controller's
address, user and password go in the form "Connect a brand" on the control
panel's page Home.
"""
from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
from functools import partial
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from ovos_phal_plugin_home import BrandError, BrandHome, Device, HomeBrand, Result, Room
from ovos_utils.log import LOG

# What each LK product is, by (element, product identifier): (what, its resource
# element(s), how). From Home Assistant's ihc_auto_setup.yaml (Apache-2.0).
DIMMER, RELAY_LIGHT, OUTLET, SENSOR, BINARY = "dimmer", "relay_light", "outlet", "sensor", "binary"
PRODUCTS: dict[tuple[str, str], list[tuple[str, str, Any]]] = {}


def _add(element, ids, what, node, how=None):
    for i in ids:
        PRODUCTS.setdefault((element, i), []).append((what, node, how))


_add("product_airlink", ["_0x4301", "_0x4302", "_0x4305", "_0x4307", "_0x4308", "_0x4406", "_0x4402", "_0x4401",
                         "_0x4304", "_0x4306", "_0x4303"], DIMMER, "airlink_dimming")
_add("rs485_led_dimmer_channel", ["_0x4410"], DIMMER, "airlink_dimming")
_add("product_airlink", ["_0x4202", "_0x4404", "_0x4403"], RELAY_LIGHT, "airlink_relay")
_add("product_dataline", ["_0x2202"], RELAY_LIGHT, "dataline_output")
_add("product_airlink", ["_0x4201", "_0x4203", "_0x4204"], OUTLET, "airlink_relay")
_add("product_dataline", ["_0x2201"], OUTLET, "dataline_output")
_add("product_dataline", ["_0x2109"], BINARY, "dataline_input", ("open", True))        # magnet contact (turned round)
_add("product_dataline", ["_0x210e", "_0x0"], BINARY, "dataline_input[1]", ("motion", False))   # PIR
_add("product_dataline", ["_0x210f"], BINARY, "dataline_input", ("motion", False))     # PIR alarm
_add("product_dataline", ["_0x210a"], BINARY, "dataline_input", ("smoke", False))
_add("product_dataline", ["_0x210c"], BINARY, "dataline_input", ("leak", False))
_add("product_dataline", ["_0x2124"], SENSOR, "resource_temperature", "temperature")
_add("product_dataline", ["_0x2135"], SENSOR, "resource_humidity_level", "humidity")
_add("product_dataline", ["_0x2135"], SENSOR, "resource_temperature", "temperature")
_add("product_dataline", ["_0x2136"], SENSOR, "resource_light", "illuminance")
_add("product_dataline", ["_0x2136"], SENSOR, "resource_temperature", "temperature")

EVENTS = {"open": ("contact.opened", "contact.closed"), "motion": ("motion.detected", "motion.cleared"),
          "smoke": ("smoke.detected", "smoke.cleared"), "leak": ("leak.detected", "leak.cleared")}


def address(text: str) -> str:
    text = (text or "").strip().rstrip("/")
    if not text:
        return ""
    return text if "://" in text else f"http://{text}"


def _id(text: str) -> int:
    return int((text or "0").strip("_"), 0)


# ---- the IHC project -> the contract (pure, tested on their own) ---------------

def read_project(project_xml: str):
    """(home, resources): the home the project describes, and resource id -> (device id, field, how)."""
    root = ET.fromstring(project_xml)
    rooms, devices, resources = [], [], {}
    for group in root.iter("group"):
        gname = (group.get("name") or "").strip()
        gid = group.get("id") or gname
        used = False
        for product in group.iter():
            key = (product.tag, product.get("product_identifier") or "")
            if key not in PRODUCTS:
                continue
            did = str(_id(product.get("id")))
            caps: dict[str, dict] = {}
            kind = "sensor"
            for what, node, how in PRODUCTS[key]:
                for res in product.findall(node):
                    if res.get("setting") == "yes":
                        continue
                    rid = _id(res.get("id"))
                    if what == DIMMER:
                        caps.update({"on_off": {}, "brightness": {}})
                        kind, resources[rid] = "light", (did, "brightness", None)
                    elif what in (RELAY_LIGHT, OUTLET):
                        caps["on_off"] = {}
                        kind = "light" if what == RELAY_LIGHT else "outlet"
                        resources[rid] = (did, "on", None)
                    elif what == BINARY:
                        field, inverting = how
                        caps["contact" if field == "open" else field] = {}
                        resources[rid] = (did, field, inverting)
                    elif what == SENSOR:
                        caps[how] = {}
                        resources[rid] = (did, how, None)
            if not caps:
                continue
            name = (product.get("position") or product.get("note") or product.get("name") or did).strip()
            devices.append(Device(did, name, kind, caps, {}, gid))
            used = True
        if used:
            rooms.append(Room(gid, gname or gid))
    return BrandHome(rooms, devices), resources


def value_state(field: str, how: Any, value: Any) -> dict:
    """The contract's state fields for one resource's value."""
    if value is None:
        return {}
    if field == "brightness":
        try:
            v = int(round(float(value)))
        except (TypeError, ValueError):
            return {}
        return {"brightness": v, "on": v > 0}
    if field == "on":
        return {"on": bool(value)}
    if field in EVENTS:
        return {field: (not bool(value)) if how else bool(value)}
    try:
        return {field: round(float(value), 1)}
    except (TypeError, ValueError):
        return {}


# ---- the brand ------------------------------------------------------------------

def _controller(url: str, user: str, password: str):
    from ihcsdk.ihccontroller import IHCController
    return IHCController(url, user, password)


class IHCBrand(HomeBrand):
    name = "ihc"
    display_name = "LK IHC"
    settings = {"address": "url", "user": "username", "key": "password"}

    def __init__(self, config: Optional[dict] = None, storage=None,
                 controller_factory: Optional[Callable[[str, str, str], Any]] = None):
        super().__init__(config, storage)
        self._factory = controller_factory or _controller
        self.ihc = None
        self.home = BrandHome()
        self.resources: dict[int, tuple[str, str, Any]] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._listening: set[int] = set()

    @property
    def url(self) -> str:
        return address(self.setting("url"))

    @property
    def paired(self) -> bool:
        return bool(self.url and self.setting("username") and self.setting("password"))

    @property
    def hosts(self) -> list[str]:
        return [urlparse(self.url).hostname] if self.paired else []

    async def _call(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(None, partial(fn, *args))

    async def start(self) -> None:
        if not self.paired:
            return
        self._loop = asyncio.get_running_loop()
        self._listening = set()
        self.ihc = self._factory(self.url, self.setting("username"), self.setting("password"))
        if not await self._call(self.ihc.authenticate):
            self.ihc = None
            raise BrandError("refused", "the IHC controller refused the user or password")

    async def stop(self) -> None:
        if self.ihc is not None:
            ihc, self.ihc = self.ihc, None
            await self._call(ihc.disconnect, 5)

    # ---- the home -------------------------------------------------------------

    async def get_home(self) -> BrandHome:
        if self.ihc is None:
            raise BrandError("unavailable", "not connected to the IHC controller")
        project = await self._call(self.ihc.get_project)
        if not project:
            raise BrandError("unavailable", "the IHC controller didn't give its project")
        self.home, self.resources = read_project(project)
        ids = list(self.resources)
        values = await self._call(self.ihc.get_runtime_values, ids) if ids else {}
        for rid, value in (values or {}).items():
            did, field, how = self.resources.get(rid, (None, None, None))
            dev = self._device(did) if did else None
            if dev is not None:
                dev.state.update(value_state(field, how, value))
        for rid in ids:
            if rid not in self._listening:
                await self._call(self.ihc.add_notify_event, rid, self._notified, True)
                self._listening.add(rid)
        return self.home

    def _device(self, did: str) -> Optional[Device]:
        return next((d for d in self.home.devices if d.id == did), None)

    def _notified(self, rid: int, value: Any) -> None:
        """From ihcsdk's notify thread: over to the brand's loop."""
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self.on_value, rid, value)

    def on_value(self, rid: int, value: Any) -> None:
        if rid not in self.resources:
            return
        did, field, how = self.resources[rid]
        dev = self._device(did)
        if dev is None:
            return
        before = dict(dev.state)
        changed = {k: v for k, v in value_state(field, how, value).items() if before.get(k) != v}
        if not changed:
            return
        dev.state.update(changed)
        self.update(did, changed)
        if field in EVENTS and field in changed and field in before:
            self.event(EVENTS[field][0] if changed[field] else EVENTS[field][1], did)

    async def set(self, changes, transition_ms=None):
        results = []
        for did, values in changes.items():
            dev = self._device(did)
            mine = {f: rid for rid, (d, f, _) in self.resources.items() if d == did}
            if dev is None:
                results.append(Result(did, False, "unknown_device"))
                continue
            try:
                if "brightness" in mine:
                    if values.get("on") is False:
                        level = 0
                    else:
                        level = values.get("brightness") or dev.state.get("brightness") or 100
                    ok = await self._call(self.ihc.set_runtime_value_int, mine["brightness"], int(level))
                elif "on" in mine and "on" in values:
                    ok = await self._call(self.ihc.set_runtime_value_bool, mine["on"], bool(values["on"]))
                else:
                    results.append(Result(did, False, "not_supported"))
                    continue
                results.append(Result(did) if ok else Result(did, False, "brand_error"))
            except Exception as e:  # noqa: BLE001
                LOG.error(f"ihc brand: {did}: {e}")
                results.append(Result(did, False, "unavailable"))
        return results
