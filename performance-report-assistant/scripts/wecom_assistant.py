"""Verified navigation and collection from WeCom's desktop assistant."""
from __future__ import annotations

import argparse
import re
import sys
import time
from dataclasses import dataclass
from typing import Any


class AssistantError(RuntimeError):
    """The current desktop state does not support a verified next action."""


class AssistantPending(AssistantError):
    """The request was submitted, but the collector has no verified result yet."""


def label(text: str) -> str:
    return re.sub(r"[\s·・]", "", text).casefold()


ASSISTANT_LABELS = {"助理", "智能助理", "智能助理大圆", "大圆"}
NEW_CHAT = {"新建会话", "新对话", "新建对话"}
SEND = {"发送", "发送消息", "提交", "发送(enter)", "发送（enter）"}
COPY = {"复制", "复制回答", "复制全文", "复制内容"}
BUSY = {"停止", "停止生成", "停止回答", "正在生成", "思考中", "停止回复", "正在执行", "正在检索", "正在搜索"}
PROMPT_MARKER = "请在总结结果第一行原样保留采集标识："


@dataclass(frozen=True)
class Control:
    path: tuple[int, ...]
    role: str
    names: tuple[str, ...]
    value: str
    box: tuple[int, int, int, int]
    native: Any
    enabled: bool = True

    def named(self, choices: set[str]) -> bool:
        values = (*self.names, self.value) if self.role in {"text", "heading", "status"} else self.names
        return any(label(name) in choices for name in values)


@dataclass(frozen=True)
class Window:
    key: Any
    title: str
    box: tuple[int, int, int, int]
    native: Any = None


def same_window(first: Window, second: Window) -> bool:
    return first.key == second.key


def unique(controls: list[Control], description: str) -> Control | None:
    if len(controls) > 1:
        raise AssistantError(f"{description}存在多个候选，无法确认唯一目标")
    return controls[0] if controls else None


def required(controls: list[Control], description: str) -> Control:
    target = unique(controls, description)
    if target is None:
        raise AssistantError(f"找不到可验证的{description}")
    return target


def inside(inner: tuple[int, int, int, int], outer: tuple[int, int, int, int]) -> bool:
    x1, y1, x2, y2 = inner
    a, b, c, d = outer
    return a <= x1 < x2 <= c and b <= y1 < y2 <= d


def in_left_navigation(box: tuple[int, int, int, int], window: Window) -> bool:
    left, top, right, bottom = window.box
    return inside(box, (left, top, left + (right - left) // 5, bottom))


def new_chat_controls(window: Window, controls: list[Control]) -> list[Control]:
    visible = [
        c for c in controls if c.enabled and c.named(NEW_CHAT)
        and in_left_navigation(c.box, window)
    ]
    buttons = [c for c in visible if c.role == "button"]
    return buttons or [c for c in visible if c.role == "text"]


def composer_controls(window: Window, controls: list[Control]) -> list[Control]:
    left, top, right, bottom = window.box
    return [
        c for c in controls if c.enabled and c.role == "editor" and inside(c.box, window.box)
        and c.box[1] >= top + (bottom - top) // 2
        and c.box[2] - c.box[0] >= max(120, (right - left) // 3)
    ]


def marked_result(text: str, fingerprint: str) -> bool:
    lines = text.strip().splitlines()
    return (
        len(lines) > 1
        and marker_first(lines[0], fingerprint)
        and any(line.strip() for line in lines[1:])
    )


def composer_empty(control: Control) -> bool:
    value = control.value.strip()
    return not value or (
        value in control.names and value.startswith(("问问大圆", "输入你想总结"))
    )


def marker_first(text: str, fingerprint: str) -> bool:
    lines = text.strip().splitlines()
    return bool(lines) and lines[0].strip() in {
        fingerprint, f"采集标识：{fingerprint}", f"采集标识: {fingerprint}",
    }


def common_depth(first: tuple[int, ...], second: tuple[int, ...]) -> int:
    depth = 0
    for a, b in zip(first, second):
        if a != b:
            break
        depth += 1
    return depth


def associated_copy(controls: list[Control], response: Control) -> Control | None:
    copies = [c for c in controls if c.enabled and c.role == "button" and c.named(COPY)]
    if not copies:
        return None
    depths = []
    for control in copies:
        depth = common_depth(control.path, response.path)
        if depth >= max(1, min(len(control.path), len(response.path)) - 2):
            depths.append((depth, control))
    if not depths:
        return None
    best = max(depth for depth, _ in depths)
    return unique([c for depth, c in depths if depth == best], "本次回答的复制按钮")


class AssistantRun:
    def __init__(self, desktop: Any, trace: Any, args: argparse.Namespace):
        self.desktop = desktop
        self.trace = trace
        self.args = args
        self.deadline = time.monotonic() + args.global_budget_seconds
        self.stage = "preflight"

    def step(self, stage: str) -> None:
        self.stage = stage
        self.trace.log(stage=stage)
        print(f"企微：{stage}", flush=True)

    def check_budget(self) -> None:
        if time.monotonic() >= self.deadline:
            raise AssistantError("到达全局运行时间上限")

    def fresh(self, window: Window) -> list[Control]:
        self.check_budget()
        current = self.desktop.foreground()
        if current is None or not same_window(window, current) or window.box != current.box:
            raise AssistantError("目标窗口失去前台或位置发生变化")
        return self.desktop.controls(current)

    def wait(self, seconds: float, probe: Any, *, interval: float = 0.2) -> Any:
        deadline = min(self.deadline, time.monotonic() + seconds)
        while time.monotonic() < deadline:
            value = probe()
            if value is not None:
                return value
            time.sleep(min(interval, max(0, deadline - time.monotonic())))
        self.check_budget()
        return None

    def click(self, window: Window, candidate: Control, find: Any) -> None:
        current = find(self.fresh(window))
        if current is None or (
            current.path, current.box, current.names, current.role
        ) != (candidate.path, candidate.box, candidate.names, candidate.role):
            raise AssistantError("点击前目标发生变化")
        if not inside(current.box, window.box):
            raise AssistantError("控件位置超出目标窗口")
        self.desktop.click(window, current)

    @staticmethod
    def assistant_identity(window: Window, controls: list[Control]) -> bool:
        left, top, right, bottom = window.box
        names = {"智能助理", "智能助理大圆"}
        title = label(window.title)
        if title in {"企业微信", "wecom"}:
            return False
        return title in names | {"大圆"} or any(
            c.role in {"heading", "text"} and c.named(names) and inside(c.box, window.box)
            and c.box[0] < left + (right - left) // 4 and c.box[1] < top + (bottom - top) // 5
            for c in controls
        )

    @classmethod
    def assistant_page(cls, window: Window, controls: list[Control]) -> bool:
        return (
            cls.assistant_identity(window, controls)
            and len(new_chat_controls(window, controls)) == 1
            and len(composer_controls(window, controls)) == 1
        )

    def enlarge(self, window: Window, purpose: str) -> Window:
        self.check_budget()
        result = self.desktop.enlarge(window)
        if not same_window(window, result):
            raise AssistantError("放大后窗口归属发生变化")
        self.trace.log(stage=self.stage, event="window_enlarge", purpose=purpose,
                       previous_bounds=window.box, current_bounds=result.box, changed=result.box != window.box)
        return result

    def confirm_assistant(self, window: Window) -> Window:
        controls = self.fresh(window)
        if self.assistant_page(window, controls):
            return window
        if not self.assistant_identity(window, controls):
            raise AssistantError("当前窗口未通过大圆身份复核")
        target = self.enlarge(window, "assistant")

        def verified() -> Window | None:
            return target if self.assistant_page(target, self.fresh(target)) else None

        verified_target = self.wait(4, verified)
        if verified_target is None:
            raise AssistantError("放大后仍无法确认大圆的会话入口和输入区")
        return verified_target

    def open(self) -> Window:
        self.step("定位企微助理窗口")
        windows = self.desktop.windows()
        assistants = [w for w in windows if self.assistant_identity(w, self.desktop.controls(w))]
        if len(assistants) > 1:
            raise AssistantError("找到多个企微助理窗口")
        if assistants:
            return self.confirm_assistant(self.desktop.activate(assistants[0]))

        def entry(window: Window, controls: list[Control]) -> Control | None:
            return unique([
                c for c in controls if c.enabled and c.role == "button"
                and c.named(ASSISTANT_LABELS) and in_left_navigation(c.box, window)
            ], "侧栏助理入口")

        main = self.desktop.main_window(windows)
        if main is None:
            raise AssistantError("找不到唯一的企业微信主窗口")
        main = self.desktop.activate(main)

        def opened() -> Window | None:
            current = self.desktop.foreground()
            if current is None:
                raise AssistantError("企微授权窗口失去前台")
            controls = self.desktop.controls(current)
            if self.assistant_page(current, controls):
                return current
            # Some versions focus the new window before its controls are rendered.
            return None

        def focused_assistant() -> Window | None:
            current = self.desktop.foreground()
            if current is not None and not same_window(current, main):
                if self.assistant_identity(current, self.fresh(current)):
                    return self.confirm_assistant(current)
            return None

        self.fresh(main)
        if self.desktop.shortcut(main):
            self.trace.log(stage=self.stage, method="shortcut")
            target = self.wait(4, opened)
            if target is not None:
                return target
            target = focused_assistant()
            if target is not None:
                return target

        find_entry = lambda controls: entry(main, controls)
        candidate = find_entry(self.fresh(main))
        if candidate is None:
            main = self.enlarge(main, "sidebar")
            candidate = find_entry(self.fresh(main))
            if candidate is None:
                find_entry = lambda _: self.desktop.visual_entry(main)
                candidate = find_entry([])
        if candidate is None:
            raise AssistantError("快捷键未打开助理，侧栏也没有唯一可验证的入口")
        self.trace.log(stage=self.stage, method="sidebar")
        self.click(main, candidate, find_entry)
        target = self.wait(6, opened)
        if target is None:
            target = focused_assistant()
        if target is None:
            raise AssistantError("点击侧栏后未确认助理页面")
        return target

    @staticmethod
    def editor(controls: list[Control], window: Window) -> Control:
        return required(composer_controls(window, controls), "助理输入区")

    def verify_context(self, controls: list[Control], window: Window) -> None:
        expected = self.args.assistant_context
        if not expected:
            return
        composer = self.editor(controls, window)
        for name in expected:
            if not any(
                c.named({label(name)}) and c.role in {"button", "text"}
                and inside(c.box, window.box)
                and c.box[0] >= composer.box[0] - 20
                and 0 <= composer.box[1] - c.box[3] <= 120
                for c in controls
            ):
                raise AssistantError(f"输入区上方未显示所要求的来源标签：{name}")

    def collect(self, window: Window, prompt: str, fingerprint: str) -> str:
        self.step("新建本次助理会话")
        find_new = lambda controls: unique(new_chat_controls(window, controls), "新建会话")
        target = find_new(self.fresh(window))
        if target is None:
            raise AssistantError("找不到新建会话按钮")
        self.click(window, target, find_new)

        def empty_editor() -> Control | None:
            controls = self.fresh(window)
            if not self.assistant_page(window, controls):
                return None
            editor = self.editor(controls, window)
            if not composer_empty(editor) or any(c.role == "button" and c.named(COPY | BUSY) for c in controls):
                return None
            return editor

        editor = self.wait(8, empty_editor)
        if editor is None:
            raise AssistantError("未看到无历史回答且输入为空的新会话")
        self.verify_context(self.fresh(window), window)
        self.step("输入提示词并验证")
        self.desktop.focus(window, editor)
        self.fresh(window)
        self.desktop.paste(window, editor, prompt)

        def verified_input() -> Control | None:
            control = self.editor(self.fresh(window), window)
            return control if fingerprint in control.value else None

        if self.wait(5, verified_input) is None:
            raise AssistantError("助理输入区未读到本次采集标识")
        return self.submit_and_receive(window, prompt, fingerprint)

    def submit_and_receive(self, window: Window, prompt: str, fingerprint: str) -> str:
        self.step("提交总结请求")

        def send_button(controls: list[Control]) -> Control | None:
            composer = self.editor(controls, window)
            left, top, right, bottom = composer.box
            return unique([
                c for c in controls if c.enabled and c.role == "button" and c.named(SEND)
                and c.box[0] >= left - 20 and c.box[2] <= right + 160
                and c.box[1] >= top - 30 and c.box[3] <= bottom + 125
            ], "助理输入区发送按钮")

        controls = self.fresh(window)
        self.verify_context(controls, window)
        composer = self.editor(controls, window)
        if composer.value.strip() != prompt.strip() or fingerprint not in composer.value:
            raise AssistantError("提交前的输入框内容与已验证提示词不同")
        find_send = send_button
        target = find_send(controls)
        if target is None and hasattr(self.desktop, "anonymous_send"):
            find_send = lambda current: self.desktop.anonymous_send(window, self.editor(current, window), current)
            target = find_send(controls)
            if target is not None:
                self.trace.log(stage=self.stage, method="verified_unlabeled_send")
        if target is not None:
            def confirmed_send(current: list[Control]) -> Control | None:
                self.verify_context(current, window)
                return find_send(current) if self.editor(current, window).value.strip() == prompt.strip() else None

            self.click(window, target, confirmed_send)
        elif self.args.assistant_enter_sends:
            if self.editor(self.fresh(window), window).value != self.editor(controls, window).value:
                raise AssistantError("提交前输入内容发生变化")
            self.desktop.submit_focused(window, self.editor(controls, window))
        else:
            raise AssistantError("未识别到发送按钮；仅在本机验证回车发送后可启用键盘提交")
        self.trace.log(stage=self.stage, event="prompt_submitted", fingerprint=fingerprint)
        return self.receive(window, prompt, fingerprint)

    @staticmethod
    def submitted_prompt(controls: list[Control], fingerprint: str) -> str | None:
        header = PROMPT_MARKER + fingerprint
        candidates = {
            text.strip() for c in controls if c.role in {"text", "document"}
            for text in (c.value, *c.names)
            if text.strip().startswith(header + "\n")
        }
        if len(candidates) > 1:
            raise AssistantError("找到多条具有相同标识的请求正文")
        return next(iter(candidates), None)

    def resume(self, fingerprint: str) -> str:
        self.step("接续当前大圆会话")
        matches = []
        for window in self.desktop.windows():
            controls = self.desktop.controls(window)
            if self.assistant_page(window, controls) and self.submitted_prompt(controls, fingerprint):
                matches.append(window)
        if len(matches) != 1:
            raise AssistantError("已打开的大圆窗口中未找到唯一的原请求，未提交新请求")
        target = self.desktop.activate(matches[0])
        prompt = self.submitted_prompt(self.fresh(target), fingerprint)
        if prompt is None:
            raise AssistantError("置前后无法复核原请求标识")
        self.trace.log(stage=self.stage, event="resumed_request", fingerprint=fingerprint)
        return self.receive(target, prompt, fingerprint)

    def receive(self, window: Window, prompt: str, fingerprint: str) -> str:
        self.step("等待本次总结并复制")
        started_at = time.monotonic()
        # Reserve the final clipboard check inside the total authorized runtime.
        waiting_until = min(self.deadline - 5, started_at + self.args.max_wait_seconds)
        last_state = None
        stable_at = started_at
        last_reported = None
        slow_logged = False
        scroll_attempts = 0
        last_scroll_at = started_at

        def current_answer(controls: list[Control]) -> tuple[str, Control, Control | None] | None:
            results = [
                (value, c)
                for c in controls if c.role in {"text", "document"}
                for value in dict.fromkeys((c.value, *c.names))
                if marker_first(value, fingerprint) and value.strip() != prompt.strip()
            ]
            if not results:
                return None
            # AX providers may expose the same answer at parent and descendant levels.
            result_texts = {text for text, _ in results}
            if len(result_texts) > 1:
                # A collapsed ancestor can expose a prefix while a descendant holds the full answer.
                complete = [text for text in result_texts if all(text.startswith(other) for other in result_texts)]
                if len(complete) != 1:
                    raise AssistantError("找到多个不一致的本次回答")
                result_text = complete[0]
            else:
                result_text = next(iter(result_texts))

            anchors = [c for text, c in results if text == result_text]
            candidates = [associated_copy(controls, c) for c in anchors]
            copies = {candidate.path: candidate for candidate in candidates if candidate is not None}
            copy = unique(list(copies.values()), "本次回答的复制按钮")
            anchor = max(anchors, key=lambda item: common_depth(item.path, copy.path) if copy else len(item.path))
            if copy is not None and not marked_result(result_text, fingerprint):
                # Some accessibility trees expose each paragraph as a separate control.
                group = anchor.path[:common_depth(anchor.path, copy.path)]
                sibling_text = [
                    c.value or next(iter(c.names), "") for c in controls
                    if anchor.path < c.path and c.path[:len(group)] == group
                    and c.role == "text" and c.path < copy.path
                ]
                if any(text.strip() for text in sibling_text):
                    result_text = "\n".join((result_text, *sibling_text))
            return result_text, anchor, copy

        def busy(controls: list[Control], anchor: Control | None) -> bool:
            request = next((c for c in controls if c.role in {"text", "document"} and any(
                text.strip().startswith(PROMPT_MARKER + fingerprint + "\n") for text in (c.value, *c.names)
            )), None)
            reference = anchor or request
            return any(c.enabled and c.named(BUSY) and (
                c.role in {"button", "status"} or (
                    c.role == "text" and reference is not None and common_depth(c.path, reference.path) >= 2
                )
            ) for c in controls)

        def ready() -> tuple[str, Control] | None:
            nonlocal last_state, stable_at, scroll_attempts, last_scroll_at, last_reported, slow_logged
            controls = self.fresh(window)
            answer = current_answer(controls)
            answer_text, anchor, copy = answer if answer is not None else ("", None, None)
            running = busy(controls, anchor)
            now = time.monotonic()
            state = running, answer_text
            if state != last_state:
                last_state = state
                stable_at = now
                scroll_attempts = 0
            reported = running, bool(answer_text), copy is not None
            if reported != last_reported:
                self.trace.log(stage=self.stage, executing=running, marked_answer=bool(answer_text),
                               copy_visible=copy is not None, characters=len(answer_text))
                last_reported = reported
            if not slow_logged and now - started_at >= 180:
                self.trace.log(stage=self.stage, event="still_waiting", elapsed_seconds=round(now - started_at))
                slow_logged = True
            if running or anchor is None or now - stable_at < self.args.stable_seconds:
                return None
            if copy is None and scroll_attempts < 3 and now - last_scroll_at >= 2:
                scroll_attempts += 1
                last_scroll_at = now
                if self.desktop.scroll_answer(window, anchor):
                    self.trace.log(stage=self.stage, result_scroll=scroll_attempts)
            if copy is not None and marked_result(answer_text, fingerprint):
                return answer_text, copy
            return None

        response = self.wait(max(0, waiting_until - time.monotonic()), ready, interval=self.args.poll_interval)
        if response is None:
            status = "大圆上次仍显示执行中" if last_state and last_state[0] else "尚未确认完整回答和复制按钮"
            raise AssistantPending(f"本轮等待已达上限，{status}。本次标识 {fingerprint}")
        result_text, copy = response
        previous_clipboard = self.desktop.clipboard_stamp()

        def same_response(controls: list[Control]) -> Control | None:
            match = current_answer(controls)
            return match[2] if match and match[0] == result_text and not busy(controls, match[1]) else None

        self.click(window, copy, same_response)

        def verified_clipboard() -> str | None:
            self.fresh(window)
            if self.desktop.clipboard_stamp() == previous_clipboard:
                return None
            result = self.desktop.clipboard_text()
            return result if marked_result(result, fingerprint) and result.strip() != prompt.strip() else None

        result = self.wait(4, verified_clipboard)
        if result is None:
            raise AssistantError("剪贴板未更新为含本次精确采集标识的总结")
        self.trace.log(stage=self.stage, fingerprint_match=True, characters=len(result))
        return result


def make_desktop(args: argparse.Namespace) -> Any:
    if sys.platform == "darwin":
        from wecom_assistant_desktop import MacDesktop

        return MacDesktop(args.assistant_hotkey)
    if sys.platform == "win32":
        from wecom_assistant_desktop import WindowsDesktop

        return WindowsDesktop(args.assistant_hotkey)
    raise AssistantError("企微大圆桌面采集需要 macOS 或 Windows")
