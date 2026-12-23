"""USB connection to the iPhone, built on pymobiledevice3. No root, no app on the phone."""
from __future__ import annotations

import asyncio
import contextlib
import io
from typing import Any

from PIL import Image
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.remote.core_device.app_service import AppServiceService
from pymobiledevice3.remote.core_device.hid_service import (
    DIGITIZER_EDGE_LEFT, DIGITIZER_EDGE_TOP, HID_BUTTON_STATE_DOWN, HID_BUTTON_STATE_UP, KEY_BACKSPACE, KEY_DOWN,
    KEY_ENTER, KEY_ESC, KEY_LEFT, KEY_LEFT_GUI, KEY_RIGHT, KEY_SPACE, KEY_TAB, KEY_UP, KEY_V, IndigoHIDService,
    UniversalHIDServiceService, touch_session,
)
from pymobiledevice3.remote.core_device.pasteboard_service import PasteboardService
from pymobiledevice3.remote.core_device.screen_capture_service import ScreenCaptureService
from pymobiledevice3.remote.userspace_tunnel import UserspaceRsdTunnel
from pymobiledevice3.services.installation_proxy import InstallationProxyService
from pymobiledevice3.services.mobile_image_mounter import MobileImageMounterService, auto_mount
from pymobiledevice3.services.springboard import SpringBoardServicesService
from pymobiledevice3.usbmux import list_devices

SCREENSHOT_HEIGHT = 1200
KEYS = {
    "enter": KEY_ENTER, "escape": KEY_ESC, "backspace": KEY_BACKSPACE, "tab": KEY_TAB, "space": KEY_SPACE,
    "left": KEY_LEFT, "right": KEY_RIGHT, "up": KEY_UP, "down": KEY_DOWN,
}
# name -> start, end, screen edge the gesture belongs to
PANELS = {
    "notifications": ((0.2, 0.001), (0.2, 0.7), DIGITIZER_EDGE_TOP),
    "control_center": ((0.93, 0.001), (0.93, 0.5), DIGITIZER_EDGE_TOP),
    "back": ((0.001, 0.5), (0.7, 0.5), DIGITIZER_EDGE_LEFT),
}
VOLUME = {"up": 0xE9, "down": 0xEA}


class NotReady(Exception):
    """The phone cannot be used yet; the message says what to do."""


class Phone:
    def __init__(self) -> None:
        self._tunnel: UserspaceRsdTunnel | None = None
        self.lock = asyncio.Lock()

    async def _usb_serial(self) -> str:
        devices = [d for d in await list_devices() if d.connection_type == "USB"]
        if not devices:
            raise NotReady(
                "No iPhone on USB. Use a cable that carries data, plug it straight into the Mac, "
                "unlock the phone and accept any prompt."
            )
        if len(devices) > 1:
            raise NotReady("More than one iOS device is on USB. Leave only the iPhone connected.")
        return devices[0].serial

    @contextlib.asynccontextmanager
    async def lockdown(self):
        client = await create_using_usbmux(serial=await self._usb_serial(), pair_timeout=60)
        try:
            yield client
        finally:
            await client.close()

    async def rsd(self) -> Any:
        serial = await self._usb_serial()
        if self._tunnel is None:
            tunnel = UserspaceRsdTunnel(serial=serial, remotepairing_fallback=False)
            await tunnel.aopen()
            self._tunnel = tunnel
        return self._tunnel.rsd

    async def close(self) -> None:
        tunnel, self._tunnel = self._tunnel, None
        if tunnel is not None:
            with contextlib.suppress(Exception):
                await tunnel.aclose()

    async def _service(self, cls: Any) -> Any:
        rsd = await self.rsd()
        if cls.SERVICE_NAME not in (rsd.peer_info or {}).get("Services", {}):
            raise NotReady(
                f"The iPhone does not offer {cls.SERVICE_NAME}. It needs iOS 27 or later, Developer Mode on, "
                "and the developer image mounted. Run iphone_status."
            )
        return cls(rsd)

    async def status(self) -> dict[str, Any]:
        """Collect state step by step, so a failure still reports what came before it."""
        out: dict[str, Any] = {"usb": False}
        try:
            async with self.lockdown() as client:
                out.update(usb=True, paired=True, ios=client.product_version, model=client.product_type)
                async with MobileImageMounterService(client) as mounter:
                    out["developer_mode"] = await mounter.query_developer_mode_status()
            services = ((await self.rsd()).peer_info or {}).get("Services", {})
            out["screen"] = ScreenCaptureService.SERVICE_NAME in services
            out["touch"] = IndigoHIDService.SERVICE_NAME in services
        except Exception as error:
            out["problem"] = f"{type(error).__name__}: {error}"
        out["ready"] = bool(out.get("screen") and out.get("touch"))
        return out

    async def mount_developer_image(self) -> None:
        await auto_mount(await self.rsd())
        await self.close()  # the service list is only read when connecting

    async def screenshot(self) -> bytes:
        async with await self._service(ScreenCaptureService) as service:
            shot = await service.capture_screenshot(await service.active_display_unique_id())
        return bytes(shot["image"])

    async def tap(self, x: float, y: float, hold: float = 0.05) -> None:
        async with await self._service(IndigoHIDService) as hid:
            await hid.tap(x, y, hold=hold)

    async def swipe(self, x1: float, y1: float, x2: float, y2: float, duration: float) -> None:
        async with await self._service(IndigoHIDService) as hid:
            await hid.drag(x1, y1, x2, y2, duration=duration)

    async def double_tap(self, x: float, y: float) -> None:
        async with await self._service(IndigoHIDService) as hid:
            await hid.tap(x, y)
            await asyncio.sleep(0.1)
            await hid.tap(x, y)

    async def pinch(self, x: float, y: float, start: float, end: float) -> None:
        """Two fingers side by side, moving from ``start`` to ``end`` apart (fractions of the width)."""
        async with await self._service(IndigoHIDService) as hid:
            await hid.drag(x - start / 2, y, x - end / 2, y, duration=0.5,
                           second=(x + start / 2, y, x + end / 2, y))

    async def panel(self, name: str) -> None:
        (x1, y1), (x2, y2), edge = PANELS[name]
        async with await self._service(IndigoHIDService) as hid:
            await hid.drag(x1, y1, x2, y2, duration=0.35, edge=edge)

    async def drag_item(self, points: list[tuple[float, float, float]]) -> None:
        """Press the first point, then visit each one, pausing there for its seconds, and release at the last."""
        async with await self._service(IndigoHIDService) as hid:
            x, y, pause = points[0]
            await hid.send_digitizer(x, y, 0)
            try:
                await asyncio.sleep(pause)
                for nx, ny, pause in points[1:]:
                    for i in range(1, 26):
                        await hid.send_digitizer(x + (nx - x) * i / 25, y + (ny - y) * i / 25, 1)
                        await asyncio.sleep(0.025)
                    x, y = nx, ny
                    await asyncio.sleep(pause)
            finally:
                await hid.send_digitizer(x, y, 2)

    async def volume(self, direction: str) -> None:
        async with await self._service(IndigoHIDService) as hid:
            await hid.send_button(0x0C, VOLUME[direction], HID_BUTTON_STATE_DOWN)
            await asyncio.sleep(0.05)
            await hid.send_button(0x0C, VOLUME[direction], HID_BUTTON_STATE_UP)

    @contextlib.asynccontextmanager
    async def _keyboard(self):
        (await self._service(UniversalHIDServiceService))  # raises NotReady when missing
        async with touch_session(await self.rsd()) as hid:
            service_id = await hid.create_keyboard_service()

            async def press(*usages: int) -> None:
                for i in range(1, len(usages) + 1):  # modifiers first
                    await hid.send_keyboard(service_id, usages[:i])
                    await asyncio.sleep(0.05)
                await hid.send_keyboard(service_id, ())
                await asyncio.sleep(0.05)

            yield press

    async def press_key(self, key: str, count: int = 1) -> None:
        async with self._keyboard() as press:
            for _ in range(count):
                await press(KEYS[key])

    async def paste_text(self, text: str) -> None:
        """Insert text with the clipboard, so accents and emoji work, then put the old clipboard back."""
        async with await self._service(PasteboardService) as board:
            before = ((await board.get()).get("pasteboard") or {}).get("items") or []
            await board.set_text(text)
            try:
                async with self._keyboard() as press:
                    await press(KEY_LEFT_GUI, KEY_V)
                    await asyncio.sleep(0.7)
            finally:
                await board.set(before)

    async def home(self, presses: int = 1) -> None:
        """Press Home once, or twice for the app switcher."""
        async with await self._service(IndigoHIDService) as hid:
            for _ in range(presses):
                await hid.send_button(0x0C, 0x40, HID_BUTTON_STATE_DOWN)
                await asyncio.sleep(0.05)
                await hid.send_button(0x0C, 0x40, HID_BUTTON_STATE_UP)
                await asyncio.sleep(0.12)

    async def launch(self, bundle_id: str) -> None:
        async with await self._service(AppServiceService) as apps:
            await apps.launch_application(bundle_id, kill_existing=False)

    async def apps(self) -> list[dict[str, Any]]:
        async with self.lockdown() as client, InstallationProxyService(client) as proxy:
            found = await proxy.get_apps(application_type="Any")
        return sorted(
            ({"name": a.get("CFBundleDisplayName") or a.get("CFBundleName"), "bundle_id": b,
              "type": a.get("ApplicationType")} for b, a in found.items()),
            key=lambda a: str(a["name"]).lower(),
        )

    async def home_layout(self) -> list[Any]:
        async with self.lockdown() as client, SpringBoardServicesService(client) as springboard:
            return await springboard.get_icon_state()


def shrink(png: bytes) -> tuple[bytes, int, int]:
    image = Image.open(io.BytesIO(png)).convert("RGB")
    image.thumbnail((SCREENSHOT_HEIGHT, SCREENSHOT_HEIGHT))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=80)
    return out.getvalue(), image.width, image.height
