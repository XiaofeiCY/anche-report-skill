"""Native window, accessibility, input, and clipboard adapters for WeCom."""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wecom_assistant import (
    ASSISTANT_LABELS, AssistantError, Control, Window, inside, label, same_window,
    unique,
)


def text_values(*values: Any) -> tuple[str, ...]:
    return tuple(dict.fromkeys(v.strip() for v in values if isinstance(v, str) and v.strip()))


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


def mac_screen_box(rect: Any, primary_top: float) -> tuple[int, int, int, int]:
    """Convert AppKit's bottom-left screen coordinates to AX's top-left coordinates."""
    x, y = rect.origin.x, rect.origin.y
    width, height = rect.size.width, rect.size.height
    return round(x), round(primary_top - y - height), round(x + width), round(primary_top - y)


def overlap_area(first: tuple[int, int, int, int], second: tuple[int, int, int, int]) -> int:
    left, top, right, bottom = first
    other_left, other_top, other_right, other_bottom = second
    return max(0, min(right, other_right) - max(left, other_left)) * max(
        0, min(bottom, other_bottom) - max(top, other_top)
    )


def mac_send_icon_matches(image: Any) -> bool:
    """Recognize the blue, upward-arrow control within its current AX bounds."""
    pixels = image.convert("RGB").resize((30, 30))

    def blue(x: int, y: int) -> bool:
        red, green, blue_channel = pixels.getpixel((x, y))
        return blue_channel - red >= 75 and blue_channel - green >= 35

    def pale(left: int, top: int, right: int, bottom: int) -> bool:
        return any(pixels.getpixel((x, y))[0] >= 145 for x in range(left, right) for y in range(top, bottom))

    return (
        all(blue(x, y) for x, y in ((5, 15), (24, 15), (15, 7), (15, 23)))
        and pale(13, 8, 17, 12) and pale(12, 17, 18, 21)
        and pale(9, 12, 13, 16) and pale(17, 12, 21, 16)
    )


@dataclass(frozen=True, eq=False)
class MacWindowKey:
    pid: int
    native: Any
    equal: Any

    def __eq__(self, other: object) -> bool:
        return isinstance(other, MacWindowKey) and self.pid == other.pid and self.equal(self.native, other.native)


class Desktop:
    def __init__(self) -> None:
        self.ocr = None

    def require_foreground(self, expected: Window) -> None:
        current = self.foreground()
        if current is None or not same_window(expected, current) or expected.box != current.box:
            raise AssistantError("企微目标窗口失去前台或位置发生变化")

    def settled_window(self, original: Window) -> Window:
        previous = original.box
        stable_since = time.monotonic()
        deadline = stable_since + 1.6
        while time.monotonic() < deadline:
            current = self.foreground()
            if current is None or not same_window(original, current):
                raise AssistantError("放大窗口期间企微目标窗失去前台")
            now = time.monotonic()
            if current.box != previous:
                previous = current.box
                stable_since = now
            elif current.box != original.box and now - stable_since >= 0.25:
                return current
            time.sleep(0.1)
        current = self.foreground()
        if current is None or not same_window(original, current) or current.box != previous:
            raise AssistantError("窗口放大后未稳定在已验证的位置")
        if current.box != original.box and time.monotonic() - stable_since < 0.25:
            raise AssistantError("窗口放大后仍在改变尺寸")
        return current

    def main_window(self, windows: list[Window]) -> Window | None:
        candidates = [
            w for w in windows if any(
                c.role == "button" and c.named({"消息", "聊天"})
                and inside(c.box, w.box) and c.box[0] < w.box[0] + 100
                for c in self.controls(w)
            ) or label(w.title) in {"企业微信", "wecom"}
        ]
        if len(candidates) > 1:
            raise AssistantError("发现多个企微主窗口，无法确定操作对象")
        if candidates:
            return candidates[0]
        return None

    def visual_entry(self, window: Window) -> Control | None:
        """Fallback for an inaccessible sidebar control. Scan only its visible crop."""
        self.require_foreground(window)
        try:
            from PIL import ImageGrab
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            return None

        self.prepare_screen_capture()
        left, top, right, bottom = window.box
        width = min(110, (right - left) // 8)
        height = bottom - top
        if width < 20 or height < 50:
            return None
        image = ImageGrab.grab(bbox=(left, top, left + width, bottom))
        scale_x = width / (image.width * 3)
        scale_y = height / (image.height * 3)
        if self.ocr is None:
            self.ocr = RapidOCR()
        import numpy

        self.require_foreground(window)
        enlarged = image.convert("RGB").resize((image.width * 3, image.height * 3))
        rows, _ = self.ocr(numpy.asarray(enlarged))
        self.require_foreground(window)
        candidates = {}
        for points, text, confidence in rows or ():
            if (label(text) not in ASSISTANT_LABELS or confidence < 0.75
                    or label(text) == "大圆"):
                continue
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            box = (
                left + round(min(xs) * scale_x), top + round(min(ys) * scale_y),
                left + round(max(xs) * scale_x), top + round(max(ys) * scale_y),
            )
            if inside(box, (left, top, left + width, top + height)):
                candidates[box] = Control((), "button", (label(text),), "", box, None)
        return unique(list(candidates.values()), "侧栏助理文字")


class MacDesktop(Desktop):
    bundle_id = "com.tencent.WeWorkMac"

    def __init__(self, shortcut: str | None):
        super().__init__()
        try:
            import AppKit
            import ApplicationServices
            import CoreFoundation
            import Quartz
            import objc
        except ImportError as exc:
            raise AssistantError("缺少 macOS 桌面依赖，请安装 requirements-wecom.txt") from exc
        self.appkit = AppKit
        self.ax = ApplicationServices
        self.q = Quartz
        self.cf = CoreFoundation
        self.objc = objc
        hiservices = ctypes.CDLL(
            "/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework/HIServices"
        )
        self.ax_value_get = hiservices.AXValueGetValue
        self.ax_value_get.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p)
        self.ax_value_get.restype = ctypes.c_bool
        self.ax_value_create = hiservices.AXValueCreate
        self.ax_value_create.argtypes = (ctypes.c_uint32, ctypes.c_void_p)
        self.ax_value_create.restype = ctypes.c_void_p
        self.ax_set_value = hiservices.AXUIElementSetAttributeValue
        self.ax_set_value.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        self.ax_set_value.restype = ctypes.c_int32
        cf_library = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        self.cf_create_string = cf_library.CFStringCreateWithCString
        self.cf_create_string.argtypes = (ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32)
        self.cf_create_string.restype = ctypes.c_void_p
        self.cf_release = cf_library.CFRelease
        self.cf_release.argtypes = (ctypes.c_void_p,)
        self.cf_release.restype = None
        self.shortcut_name = shortcut or "double-option"
        if self.shortcut_name not in {"double-option", "off"}:
            raise AssistantError("macOS 的助理快捷键支持 double-option 或 off")
        if not self.ax.AXIsProcessTrusted():
            raise AssistantError("当前运行进程缺少 macOS 辅助功能权限")
        self.workspace = AppKit.NSWorkspace.sharedWorkspace()
        registered = self.workspace.URLForApplicationWithBundleIdentifier_(self.bundle_id)
        if registered is None:
            raise AssistantError("找不到 macOS 已注册的企业微信客户端")
        self.bundle_path = Path(registered.path()).resolve()
        self.roots: dict[int, Any] = {}
        if not self.applications():
            raise AssistantError("请先打开已登录的企业微信 macOS 客户端")
        self.board = AppKit.NSPasteboard.generalPasteboard()

    def owns(self, app: Any) -> bool:
        if app is None or app.isTerminated() or app.bundleIdentifier() != self.bundle_id:
            return False
        url = app.bundleURL()
        return url is not None and Path(url.path()).resolve() == self.bundle_path

    def applications(self) -> list:
        apps = self.appkit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(self.bundle_id)
        return [app for app in apps if self.owns(app)]

    def root(self, pid: int) -> Any:
        if pid not in self.roots:
            root = self.ax.AXUIElementCreateApplication(pid)
            self.ax.AXUIElementSetMessagingTimeout(root, 0.7)
            self.roots[pid] = root
        return self.roots[pid]

    def attr(self, el: Any, name: str) -> Any:
        status, value = self.ax.AXUIElementCopyAttributeValue(el, name, None)
        return value if status == 0 else None

    def box(self, el: Any) -> tuple[int, int, int, int]:
        p = self.attr(el, "AXPosition")
        s = self.attr(el, "AXSize")
        if p is None or s is None:
            return (0, 0, 0, 0)
        point, size = CGPoint(), CGSize()
        if not self.ax_value_get(self.objc.pyobjc_id(p), 1, ctypes.byref(point)):
            return (0, 0, 0, 0)
        if not self.ax_value_get(self.objc.pyobjc_id(s), 2, ctypes.byref(size)):
            return (0, 0, 0, 0)
        return (round(point.x), round(point.y), round(point.x + size.width), round(point.y + size.height))

    def wrap(self, native: Any, pid: int) -> Window | None:
        if native is None or self.attr(native, "AXMinimized"):
            return None
        title = self.attr(native, "AXTitle") or ""
        rect = self.box(native)
        if rect[2] <= rect[0] or rect[3] <= rect[1]:
            return None
        return Window(MacWindowKey(pid, native, self.cf.CFEqual), title, rect, native)

    def windows(self) -> list[Window]:
        windows = []
        for app in self.applications():
            pid = app.processIdentifier()
            for native in self.attr(self.root(pid), "AXWindows") or ():
                window = self.wrap(native, pid)
                if window is not None:
                    windows.append(window)
        return windows

    def foreground(self) -> Window | None:
        front = self.workspace.frontmostApplication()
        if not self.owns(front):
            return None
        pid = front.processIdentifier()
        return self.wrap(self.attr(self.root(pid), "AXFocusedWindow"), pid)

    def activate(self, window: Window) -> Window:
        front = self.foreground()
        if front is not None and same_window(window, front):
            return front
        app = self.appkit.NSRunningApplication.runningApplicationWithProcessIdentifier_(window.key.pid)
        if not self.owns(app):
            raise AssistantError("企微窗口原进程已退出或归属发生变化")
        app.activateWithOptions_(self.appkit.NSApplicationActivateIgnoringOtherApps)
        self.ax.AXUIElementPerformAction(window.native, "AXRaise")
        for _ in range(10):
            front = self.foreground()
            if front is not None and same_window(window, front):
                return front
            time.sleep(0.1)
        raise AssistantError("无法将指定的企微窗口置前")

    def set_geometry(self, window: Window, attribute: str, kind: int, value: Any) -> bool:
        pointer = self.ax_value_create(kind, ctypes.byref(value))
        if not pointer:
            return False
        try:
            name = self.cf_create_string(None, attribute.encode("utf-8"), self.cf.kCFStringEncodingUTF8)
            if not name:
                return False
            try:
                return self.ax_set_value(self.objc.pyobjc_id(window.native), name, pointer) == 0
            finally:
                self.cf_release(name)
        finally:
            self.cf_release(pointer)

    def enlarge(self, window: Window) -> Window:
        self.require_foreground(window)
        screens = list(self.appkit.NSScreen.screens())
        if not screens:
            return window
        primary = screens[0].frame()
        primary_top = primary.origin.y + primary.size.height
        screen = max(screens, key=lambda item: overlap_area(window.box, mac_screen_box(item.frame(), primary_top)))
        if overlap_area(window.box, mac_screen_box(screen.frame(), primary_top)) == 0:
            return window
        desired = mac_screen_box(screen.visibleFrame(), primary_top)
        left, top, right, bottom = desired
        before = window.box
        if (desired == before or right - left < before[2] - before[0]
                or bottom - top < before[3] - before[1]):
            return window
        for attribute in ("AXSize", "AXPosition"):
            error, writable = self.ax.AXUIElementIsAttributeSettable(window.native, attribute, None)
            if error != 0 or not writable:
                return window
        self.require_foreground(window)
        if not self.set_geometry(window, "AXSize", 2, CGSize(right - left, bottom - top)):
            return self.settled_window(window)
        current = self.foreground()
        if current is None or not same_window(current, window):
            raise AssistantError("调整尺寸后企微目标窗失去前台")
        self.set_geometry(current, "AXPosition", 1, CGPoint(left, top))
        return self.settled_window(window)

    def controls(self, window: Window) -> list[Control]:
        controls = []
        stack = [((), window.native, False)]
        visited = 0
        deadline = time.monotonic() + 4
        while stack and visited < 400 and time.monotonic() < deadline:
            path, el, in_message_row = stack.pop()
            visited += 1
            kind = self.attr(el, "AXRole")
            if kind in {
                "AXButton", "AXMenuButton", "AXRadioButton", "AXPopUpButton",
                "AXTextField", "AXTextArea", "AXStaticText", "AXHeading", "AXWebArea",
                "AXGroup", "AXLink",
            }:
                names = text_values(*(self.attr(el, prop) for prop in (
                    "AXTitle", "AXDescription", "AXHelp", "AXPlaceholderValue", "AXIdentifier",
                )))
                value = self.attr(el, "AXValue")
                status, actions = self.ax.AXUIElementCopyActionNames(el, None)
                clickable = status == 0 and "AXPress" in (actions or ())
                if kind in {"AXTextField", "AXTextArea"}:
                    if in_message_row:
                        role = "text"
                    elif any("搜索" in n for n in names) or self.attr(el, "AXSubrole") == "AXSearchField":
                        role = "search"
                    else:
                        role = "editor"
                elif kind in {"AXButton", "AXMenuButton", "AXRadioButton", "AXPopUpButton"} or clickable:
                    role = "button"
                else:
                    role = {"AXHeading": "heading", "AXWebArea": "document"}.get(kind, "text")
                if names or isinstance(value, str) or role == "editor" or (role == "button" and clickable):
                    bounds = self.box(el)
                    # Editors and action controls must have their own on-screen bounds.
                    if role not in {"editor", "button"} or inside(bounds, window.box):
                        enabled = self.attr(el, "AXEnabled")
                        controls.append(Control(
                            path, role, names, value if isinstance(value, str) else "", bounds, el,
                            enabled is None or bool(enabled),
                        ))
            if len(path) < 18:
                children = self.attr(el, "AXChildren") or ()
                child_in_row = in_message_row or kind == "AXRow"
                stack.extend((path + (i,), c, child_in_row) for i, c in reversed(list(enumerate(children))))
        return controls

    def prepare_screen_capture(self) -> None:
        if not self.q.CGPreflightScreenCaptureAccess():
            raise AssistantError("界面截图识别需要 macOS 屏幕录制权限")

    def anonymous_send(self, window: Window, editor: Control, controls: list[Control]) -> Control | None:
        from PIL import ImageGrab

        self.require_editor_focus(window, editor)
        _, _, edge, baseline = editor.box
        candidates = []
        for control in controls:
            x1, y1, x2, y2 = control.box
            width, height = x2 - x1, y2 - y1
            if (control.role == "button" and control.enabled and not control.names and control.native is not None
                    and control.path[:-1] == editor.path[:-2] and control.path != editor.path
                    and 0 < width <= height * 1.5 and 0 < height <= width * 1.5
                    and 0 <= edge - x2 <= width and 0 <= y1 - baseline <= height
                    and inside(control.box, window.box)):
                candidates.append(control)
        target = unique(candidates, "输入区右下角未命名按钮")
        if target is None:
            return None
        self.prepare_screen_capture()
        if not mac_send_icon_matches(ImageGrab.grab(bbox=target.box)):
            return None
        self.require_editor_focus(window, editor)
        return target

    def scroll_answer(self, window: Window, anchor: Control) -> bool:
        self.require_foreground(window)
        element = anchor.native
        for _ in range(min(len(anchor.path), 8)):
            element = self.attr(element, "AXParent")
            if element is None or self.attr(element, "AXRole") == "AXWindow":
                return False
            if self.attr(element, "AXRole") == "AXScrollArea":
                self.require_foreground(window)
                bar = self.attr(element, "AXVerticalScrollBar")
                if bar is not None:
                    position = self.attr(bar, "AXValue")
                    status, writable = self.ax.AXUIElementIsAttributeSettable(bar, "AXValue", None)
                    if status == 0 and writable and isinstance(position, (float, int)) and 0 <= position <= 1:
                        if position == 1:
                            return False
                        self.require_foreground(window)
                        if self.ax.AXUIElementSetAttributeValue(bar, "AXValue", 1.0) == 0:
                            return True
                        self.require_foreground(window)
                return self.ax.AXUIElementPerformAction(element, "AXScrollDownByPage") == 0
        return False

    def key(self, window: Window, code: int, flags: int = 0, modifier: bool = False) -> None:
        self.require_foreground(window)
        for down in (True, False):
            event = self.q.CGEventCreateKeyboardEvent(None, code, down)
            if event is None:
                raise AssistantError("无法创建 macOS 键盘事件")
            if modifier:
                self.q.CGEventSetType(event, self.q.kCGEventFlagsChanged)
            self.q.CGEventSetFlags(event, flags if down or not modifier else 0)
            self.q.CGEventPost(self.q.kCGHIDEventTap, event)

    def shortcut(self, window: Window) -> bool:
        if self.shortcut_name == "off":
            return False
        for _ in range(2):
            self.key(window, 58, self.q.kCGEventFlagMaskAlternate, modifier=True)
            time.sleep(0.075)
        return True

    def click(self, window: Window, control: Control) -> None:
        self.require_foreground(window)
        if control.native is not None:
            if self.ax.AXUIElementPerformAction(control.native, "AXPress") == 0:
                return
        left, top, right, bottom = control.box
        x, y = ((left + right) / 2, (top + bottom) / 2)
        layers = self.q.CGWindowListCopyWindowInfo(self.q.kCGWindowListOptionOnScreenOnly, 0)
        for layer in layers or ():
            bounds = layer.get("kCGWindowBounds", {})
            lx, ly = bounds.get("X", 0), bounds.get("Y", 0)
            if (layer.get("kCGWindowLayer") == 0
                    and lx <= x < lx + bounds.get("Width", 0)
                    and ly <= y < ly + bounds.get("Height", 0)):
                layer_box = (round(lx), round(ly), round(lx + bounds["Width"]), round(ly + bounds["Height"]))
                if layer.get("kCGWindowOwnerPID") == window.key.pid and layer_box == window.box:
                    break
                raise AssistantError("目标坐标处显示的是其他窗口")
        else:
            raise AssistantError("无法确认目标坐标处的窗口归属")
        self.require_foreground(window)
        for kind in (self.q.kCGEventLeftMouseDown, self.q.kCGEventLeftMouseUp):
            event = self.q.CGEventCreateMouseEvent(None, kind, (x, y), self.q.kCGMouseButtonLeft)
            if event is None:
                raise AssistantError("无法创建 macOS 鼠标事件")
            self.q.CGEventPost(self.q.kCGHIDEventTap, event)

    def focus(self, window: Window, editor: Control) -> None:
        self.require_foreground(window)
        if self.ax.AXUIElementSetAttributeValue(editor.native, "AXFocused", True) != 0:
            self.click(window, editor)

    def require_editor_focus(self, window: Window, editor: Control) -> None:
        self.require_foreground(window)
        focused = self.attr(self.root(window.key.pid), "AXFocusedUIElement")
        if focused is None or self.box(focused) != editor.box:
            raise AssistantError("焦点未落在已验证的助理输入区")

    def paste(self, window: Window, editor: Control, value: str) -> None:
        self.require_editor_focus(window, editor)
        previous = []
        for item in self.board.pasteboardItems() or ():
            representations = [(kind, item.dataForType_(kind)) for kind in item.types()]
            if any(data is None for _, data in representations):
                raise AssistantError("剪贴板含无法保留的数据，已停止粘贴")
            previous.append(representations)
        self.require_editor_focus(window, editor)
        self.board.clearContents()
        stamp = self.clipboard_stamp()
        try:
            if not self.board.setString_forType_(value, self.appkit.NSPasteboardTypeString):
                raise AssistantError("写入企微提示词到系统剪贴板失败")
            stamp = self.clipboard_stamp()
            self.require_editor_focus(window, editor)
            self.key(window, 9, self.q.kCGEventFlagMaskCommand)
            time.sleep(0.35)
        finally:
            if self.clipboard_stamp() == stamp:
                items = []
                for representations in previous:
                    item = self.appkit.NSPasteboardItem.alloc().init()
                    for kind, data in representations:
                        item.setData_forType_(data, kind)
                    items.append(item)
                self.board.clearContents()
                if items:
                    self.board.writeObjects_(items)

    def submit_focused(self, window: Window, editor: Control) -> None:
        self.require_editor_focus(window, editor)
        self.key(window, 36)

    def clipboard_stamp(self) -> int:
        return self.board.changeCount()

    def clipboard_text(self) -> str:
        return self.board.stringForType_(self.appkit.NSPasteboardTypeString) or ""


class WindowsDesktop(Desktop):
    def __init__(self, shortcut: str | None):
        super().__init__()
        try:
            import interception
            import pyperclip
            import uiautomation as auto
        except ImportError as exc:
            raise AssistantError("缺少 Windows 桌面依赖或 Interception 驱动模块") from exc
        self.shortcut_name = shortcut or "off"
        if self.shortcut_name not in {"off", "double-ctrl", "shift-alt-d"}:
            raise AssistantError("Windows 的助理快捷键支持 off、double-ctrl 或 shift-alt-d")
        self.auto = auto
        if hasattr(auto, "SetGlobalSearchTimeout"):
            auto.SetGlobalSearchTimeout(0.8)
        self.input = interception
        self.clip = pyperclip
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.kernel.QueryFullProcessImageNameW.argtypes = (
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
        )
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
        self.user.GetAncestor.restype = wintypes.HWND
        self.user.WindowFromPoint.argtypes = (wintypes.POINT,)
        self.user.WindowFromPoint.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        self.user.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        self.user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        for name in ("SetForegroundWindow", "IsWindowVisible", "IsZoomed", "IsIconic"):
            getattr(self.user, name).argtypes = (wintypes.HWND,)
        self.user.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        self.user.OpenClipboard.argtypes = (wintypes.HWND,)
        self.user.EnumClipboardFormats.argtypes = (wintypes.UINT,)
        self.user.EnumClipboardFormats.restype = wintypes.UINT
        set_dpi = getattr(self.user, "SetThreadDpiAwarenessContext", None)
        if set_dpi is not None:
            set_dpi.argtypes = (ctypes.c_void_p,)
            set_dpi.restype = ctypes.c_void_p
            set_dpi(ctypes.c_void_p(-4))
        self.input.auto_capture_devices()

    def owned_pid(self, hwnd: int) -> int | None:
        pid = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return None
        handle = self.kernel.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return None
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(buf))
            if (self.kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
                    and Path(buf.value).name.casefold() in {"wxwork.exe", "wecom.exe"}):
                return pid.value
        finally:
            self.kernel.CloseHandle(handle)
        return None

    def window(self, hwnd: int) -> Window | None:
        if not hwnd or not self.user.IsWindowVisible(hwnd):
            return None
        pid = self.owned_pid(hwnd)
        if pid is None:
            return None
        rect = wintypes.RECT()
        if not self.user.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        title = ctypes.create_unicode_buffer(256)
        self.user.GetWindowTextW(hwnd, title, len(title))
        return Window((hwnd, pid), title.value, (rect.left, rect.top, rect.right, rect.bottom), hwnd)

    def windows(self) -> list[Window]:
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd: int, _: int) -> bool:
            window = self.window(hwnd)
            if window:
                found.append(window)
            return True

        self.user.EnumWindows(visit, 0)
        return found

    def foreground(self) -> Window | None:
        return self.window(self.user.GetForegroundWindow())

    def activate(self, window: Window) -> Window:
        current = self.foreground()
        if current is not None and same_window(window, current):
            return current
        hwnd = window.native
        if self.user.IsIconic(hwnd):
            self.user.ShowWindow(hwnd, 9)  # SW_RESTORE
        self.user.SetForegroundWindow(hwnd)
        for _ in range(10):
            current = self.foreground()
            if current is not None and same_window(window, current):
                return current
            time.sleep(0.1)
        raise AssistantError("无法将指定的企微窗口置前")

    def enlarge(self, window: Window) -> Window:
        self.require_foreground(window)
        if self.user.IsZoomed(window.native):
            return window
        self.user.ShowWindow(window.native, 3)  # SW_MAXIMIZE
        return self.settled_window(window)

    @staticmethod
    def box(el: Any) -> tuple[int, int, int, int]:
        rect = el.BoundingRectangle
        return (rect.left, rect.top, rect.right, rect.bottom)

    def controls(self, window: Window) -> list[Control]:
        root = self.auto.ControlFromHandle(window.native)
        if root is None:
            return []
        controls = []
        stack = [((), root)]
        deadline = time.monotonic() + 4
        visited = 0
        while stack and visited < 400 and time.monotonic() < deadline:
            path, el = stack.pop()
            visited += 1
            try:
                if not el.IsOffscreen:
                    kind = el.ControlTypeName
                    names = text_values(el.Name, el.HelpText, el.AutomationId)
                    if kind == "EditControl":
                        role = "search" if any("搜索" in n for n in names) else "editor"
                    elif kind in {"ButtonControl", "MenuItemControl", "TabItemControl", "ListItemControl", "HyperlinkControl", "ComboBoxControl"}:
                        role = "button"
                    else:
                        role = {"DocumentControl": "document", "TitleBarControl": "heading"}.get(kind, "text")
                    value = ""
                    if role == "editor":
                        pattern = el.GetValuePattern()
                        if pattern is None or pattern.IsReadOnly:
                            role = "text"
                        else:
                            value = pattern.Value or ""
                    if names or value or role == "editor":
                        bounds = self.box(el)
                        if role not in {"editor", "button"} or inside(bounds, window.box):
                            controls.append(Control(path, role, names, value, bounds, el, bool(el.IsEnabled)))
                if len(path) < 18:
                    stack.extend((path + (i,), c) for i, c in reversed(list(enumerate(el.GetChildren()))))
            except Exception:
                # A destroyed UIA node is no longer a usable target.
                continue
        return controls

    def prepare_screen_capture(self) -> None:
        pass

    def scroll_answer(self, window: Window, anchor: Control) -> bool:
        self.require_foreground(window)
        element = anchor.native
        for _ in range(min(len(anchor.path), 8)):
            element = element.GetParentControl()
            if element is None or element.NativeWindowHandle == window.native:
                return False
            pattern = element.GetScrollPattern()
            if pattern is not None and pattern.VerticallyScrollable:
                if not 0 <= pattern.VerticalScrollPercent < 100:
                    return False
                self.require_foreground(window)
                scroll_to = getattr(pattern, "SetScrollPercent", None)
                if scroll_to is not None:
                    scroll_to(-1.0, 100.0)  # UIA_ScrollPatternNoScroll horizontally.
                else:
                    pattern.Scroll(2, 4)  # NoAmount horizontally, SmallIncrement vertically.
                return True
        return False

    def shortcut(self, window: Window) -> bool:
        self.require_foreground(window)
        if self.shortcut_name == "off":
            return False
        if self.shortcut_name == "double-ctrl":
            self.input.press("ctrl")
            time.sleep(0.075)
            self.require_foreground(window)
            self.input.press("ctrl")
        else:
            with self.input.hold_key("shift"), self.input.hold_key("alt"):
                self.require_foreground(window)
                self.input.press("d")
        return True

    def click(self, window: Window, control: Control) -> None:
        self.require_foreground(window)
        left, top, right, bottom = control.box
        x, y = (left + right) // 2, (top + bottom) // 2
        hit = self.user.WindowFromPoint(wintypes.POINT(x, y))
        if self.user.GetAncestor(hit, 2) != window.native:
            raise AssistantError("目标坐标处显示的是其他窗口")
        self.input.move_to(x, y)
        self.require_foreground(window)
        if self.user.GetAncestor(self.user.WindowFromPoint(wintypes.POINT(x, y)), 2) != window.native:
            raise AssistantError("点击前目标坐标被其他窗口遮挡")
        self.input.click(button="left")

    def focus(self, window: Window, editor: Control) -> None:
        self.click(window, editor)

    def require_editor_focus(self, window: Window, editor: Control) -> None:
        self.require_foreground(window)
        focused = self.auto.GetFocusedControl()
        if focused is None or self.box(focused) != editor.box:
            raise AssistantError("焦点未落在已验证的助理输入区")

    def clipboard_has_only_plain_text(self) -> bool:
        if not self.user.OpenClipboard(None):
            raise AssistantError("剪贴板暂不可读")
        try:
            fmt = self.user.EnumClipboardFormats(0)
            while fmt:
                if fmt not in {1, 7, 13, 16}:  # ANSI, OEM, Unicode, locale
                    return False
                fmt = self.user.EnumClipboardFormats(fmt)
            return True
        finally:
            self.user.CloseClipboard()

    def paste(self, window: Window, editor: Control, value: str) -> None:
        self.require_editor_focus(window, editor)
        # Write directly where the application exposes a writable standard control.
        try:
            editor.native.GetValuePattern().SetValue(value)
        except Exception:
            # The legacy client may expose the input but require normal paste.
            self.require_editor_focus(window, editor)
            stamp_before = self.clipboard_stamp()
            if not self.clipboard_has_only_plain_text():
                raise AssistantError("剪贴板含无法保留的非纯文本格式，已停止粘贴")
            previous = self.clipboard_text()
            if self.clipboard_stamp() != stamp_before:
                raise AssistantError("准备粘贴时剪贴板已被其他应用修改")
            self.clip.copy(value)
            stamp = self.clipboard_stamp()
            try:
                self.require_editor_focus(window, editor)
                with self.input.hold_key("ctrl"):
                    self.input.press("v")
                time.sleep(0.35)
            finally:
                if self.clipboard_stamp() == stamp:
                    self.clip.copy(previous)

    def submit_focused(self, window: Window, editor: Control) -> None:
        self.require_editor_focus(window, editor)
        self.input.press("enter")

    def clipboard_stamp(self) -> int:
        return self.user.GetClipboardSequenceNumber()

    def clipboard_text(self) -> str:
        return self.clip.paste()
