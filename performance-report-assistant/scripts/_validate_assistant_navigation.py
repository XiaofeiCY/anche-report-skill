#!/usr/bin/env python
"""Offline contract tests for the shared Mac/Windows Assistant state machine."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import collect_wecom_smart_summary as cli
from wecom_assistant import AssistantError, AssistantPending, AssistantRun, Control, Window, composer_controls
from wecom_assistant_desktop import MacDesktop, WindowsDesktop, mac_send_icon_matches


FINGERPRINT = "PRAS-20261205-111111-1234"
PROMPT = f"请原样保留采集标识：{FINGERPRINT}\n总结指定周期。"
ANSWER = f"{FINGERPRINT}\n完成了一项工作。"
MAIN = Window("main", "企业微信", (0, 0, 1000, 800))
ASSISTANT = Window("assistant", "智能助理·大圆", (0, 0, 900, 700))


def control(path, role, name="", value="", box=(20, 20, 70, 65)):
    return Control(path, role, (name,) if name else (), value, box, None)


ENTRY = control((0,), "button", "助理")
NEW_CHAT = control((0, 0), "button", "新建会话")
COPY = control((1, 1, 3), "button", "复制", box=(200, 400, 230, 430))
MARKER = control((1, 1, 1), "text", value=FINGERPRINT)
PARAGRAPH = control((1, 1, 2), "text", value="完成了一项工作。")
SEND = control((2, 2), "button", "发送", box=(630, 625, 660, 655))


class FakeDesktop:
    def __init__(self, shortcut=False):
        self.active = MAIN
        self.can_shortcut = shortcut
        self.actions = []
        self.draft = ""
        self.answer = []
        self.clipboard = "上一次的内容"
        self.stamp = 11
        self.new_clipboard = ANSWER
        self.cancel_foreground = False
        self.entry = [ENTRY]
        self.entry_after_enlarge = None
        self.enlarged_main = None
        self.enlarge_targets = []
        self.ocr_windows = []
        self.ocr_entry = None
        self.settle_reads = 0

    def windows(self):
        return [self.active]

    def controls(self, window):
        if window.key == MAIN.key:
            if window == self.enlarged_main and self.entry_after_enlarge is not None:
                return self.entry_after_enlarge
            return self.entry
        if self.settle_reads:
            self.settle_reads -= 1
            return []
        editor = control((2, 1), "editor", value=self.draft, box=(200, 550, 650, 640))
        return [NEW_CHAT, editor, *([SEND] if self.draft else []), *self.answer]

    def main_window(self, windows):
        return MAIN if MAIN in windows else None

    def activate(self, window):
        self.active = window
        return window

    def foreground(self):
        return self.active

    def shortcut(self, window):
        if self.can_shortcut:
            self.actions.append("shortcut")
            self.active = ASSISTANT
        return self.can_shortcut

    def visual_entry(self, window):
        self.ocr_windows.append(window)
        return self.ocr_entry

    def enlarge(self, window):
        self.enlarge_targets.append(window)
        if window == MAIN and self.enlarged_main is not None:
            self.active = self.enlarged_main
        return self.active

    def focus(self, window, candidate):
        self.actions.append("focus")

    def paste(self, window, candidate, prompt):
        self.actions.append("paste")
        self.draft = prompt
        if self.cancel_foreground:
            self.active = None

    def click(self, window, candidate):
        self.actions.extend(candidate.names)
        if candidate == ENTRY:
            self.active = ASSISTANT
        elif candidate == NEW_CHAT:
            self.answer = []
            self.draft = ""
        elif candidate == SEND:
            self.draft = ""
            self.answer = [MARKER, PARAGRAPH, COPY]
        elif candidate == COPY and self.new_clipboard is not None:
            self.clipboard = self.new_clipboard
            self.stamp += 1

    def clipboard_stamp(self):
        return self.stamp

    def clipboard_text(self):
        return self.clipboard


class AssistantNavigationTests(unittest.TestCase):
    def runner(self, desktop, **opts):
        args = argparse.Namespace(
            global_budget_seconds=20, max_wait_seconds=1, stable_seconds=0,
            assistant_context=[], assistant_enter_sends=False, poll_interval=3,
        )
        for field, value in opts.items():
            setattr(args, field, value)
        run = AssistantRun(desktop, Mock(), args)
        # A virtual desktop advances deterministically on polling.
        run.wait = lambda seconds, probe, **_: next(
            (value for value in (probe() for _ in range(8)) if value is not None), None,
        )
        return run

    def test_untitled_mac_popup_has_text_entry_and_one_large_composer(self):
        popup = Window("mac-popup", "", (-1491, -40, -531, 680))
        heading = control((0, 1), "text", value="智能助理", box=(-1442, 11, -1380, 35))
        new_chat = control((0, 6), "text", value="新建会话", box=(-1442, 97, -1388, 119))
        badge = control((0, 3), "editor", box=(-1335, 17, -1317, 29))
        composer = control((0, 27, 0), "editor", box=(-1206, 546, -555, 608))
        controls = [heading, new_chat, badge, composer]
        self.assertTrue(AssistantRun.assistant_page(popup, controls))
        self.assertEqual(composer_controls(popup, controls), [composer])
        self.assertFalse(AssistantRun.assistant_page(popup, [heading, new_chat, badge]))

    def test_mac_shortcut_and_rebind_late_rendering_window(self):
        desktop = FakeDesktop(shortcut=True)
        desktop.settle_reads = 2
        result = self.runner(desktop).open()
        self.assertEqual(result, ASSISTANT)
        self.assertEqual(desktop.actions, ["shortcut"])

    def test_windows_side_entry_full_run(self):
        desktop = FakeDesktop()
        shifted_entry = control((0,), "button", "助理", box=(20, 740, 70, 785))
        desktop.entry = [shifted_entry]
        # In production the coordinates are refreshed by the native adapter.
        actual = desktop.click

        def click(window, candidate):
            actual(window, candidate)
            if candidate == shifted_entry:
                desktop.active = ASSISTANT

        desktop.click = click
        run = self.runner(desktop)
        self.assertEqual(run.collect(run.open(), PROMPT, FINGERPRINT), ANSWER)
        self.assertEqual(desktop.actions, ["助理", "新建会话", "focus", "paste", "发送", "复制"])

    def test_already_open(self):
        desktop = FakeDesktop(shortcut=True)
        desktop.active = ASSISTANT
        self.assertEqual(self.runner(desktop).open(), ASSISTANT)
        self.assertEqual(desktop.actions, [])
        self.assertEqual(desktop.enlarge_targets, [])

    def test_shortcut_failure_enlarges_before_rechecking_controls(self):
        desktop = FakeDesktop()
        desktop.shortcut = Mock(return_value=True)
        desktop.entry = []
        desktop.enlarged_main = Window("main", "企业微信", (-40, 10, 1460, 1000))
        moved = control((2,), "button", "助理", box=(-28, 860, 24, 899))
        desktop.entry_after_enlarge = [moved]
        desktop.click = Mock(side_effect=lambda *_: setattr(desktop, "active", ASSISTANT))
        self.assertEqual(self.runner(desktop).open(), ASSISTANT)
        self.assertEqual(desktop.enlarge_targets, [MAIN])
        self.assertEqual(desktop.ocr_windows, [])
        desktop.click.assert_called_once_with(desktop.enlarged_main, moved)

    def test_sidebar_ocr_uses_only_the_enlarged_geometry(self):
        desktop = FakeDesktop()
        desktop.entry = []
        desktop.enlarged_main = Window("main", "企业微信", (-40, 10, 1460, 1000))
        desktop.ocr_entry = control((), "button", "助理", box=(-28, 860, 24, 899))
        desktop.click = Mock(side_effect=lambda *_: setattr(desktop, "active", ASSISTANT))
        self.assertEqual(self.runner(desktop).open(), ASSISTANT)
        self.assertEqual(desktop.enlarge_targets, [MAIN])
        self.assertEqual(desktop.ocr_windows, [desktop.enlarged_main, desktop.enlarged_main])
        desktop.click.assert_called_once_with(desktop.enlarged_main, desktop.ocr_entry)

    def test_small_recognized_popup_can_enlarge_independently(self):
        desktop = FakeDesktop()
        popup = Window("assistant", "智能助理·大圆", (0, 0, 430, 420))
        desktop.active = popup
        native_controls = desktop.controls
        desktop.controls = lambda window: [NEW_CHAT] if window == popup else native_controls(window)
        desktop.enlarge = Mock(side_effect=lambda _: desktop.activate(ASSISTANT))
        self.assertEqual(self.runner(desktop).open(), ASSISTANT)
        desktop.enlarge.assert_called_once_with(popup)

    def test_popup_opened_by_sidebar_can_enlarge_without_changing_main_window(self):
        desktop = FakeDesktop()
        popup = Window("assistant", "智能助理·大圆", (0, 0, 430, 420))
        controls = desktop.controls
        desktop.controls = lambda window: [NEW_CHAT] if window == popup else controls(window)
        desktop.click = Mock(side_effect=lambda *_: desktop.activate(popup))
        desktop.enlarge = Mock(side_effect=lambda _: desktop.activate(ASSISTANT))
        self.assertEqual(self.runner(desktop).open(), ASSISTANT)
        desktop.enlarge.assert_called_once_with(popup)
        desktop.click.assert_called_once_with(MAIN, ENTRY)

    def test_enlarge_rejects_foreground_change_before_click(self):
        desktop = FakeDesktop()
        desktop.entry = []
        desktop.enlarge = Mock(return_value=ASSISTANT)
        with self.assertRaisesRegex(AssistantError, "窗口归属"):
            self.runner(desktop).open()
        self.assertEqual(desktop.actions, [])

    def test_ambiguous_sidebar_never_clicks(self):
        desktop = FakeDesktop()
        desktop.entry += [control((1,), "button", "助理", box=(20, 95, 70, 125))]
        with self.assertRaisesRegex(AssistantError, "多个候选"):
            self.runner(desktop).open()
        self.assertEqual(desktop.actions, [])

    def test_missing_sidebar_never_clicks(self):
        desktop = FakeDesktop()
        desktop.entry = [control((0,), "button", "助理设置")]
        with self.assertRaisesRegex(AssistantError, "没有唯一"):
            self.runner(desktop).open()
        self.assertEqual(desktop.actions, [])

    def test_source_label_is_checked_before_paste(self):
        desktop = FakeDesktop()
        run = self.runner(desktop, assistant_context=["选定项目群"])
        with self.assertRaisesRegex(AssistantError, "来源标签"):
            run.collect(run.open(), PROMPT, FINGERPRINT)
        self.assertNotIn("paste", desktop.actions)

    def test_foreground_loss_after_paste_never_sends(self):
        desktop = FakeDesktop()
        desktop.cancel_foreground = True
        run = self.runner(desktop)
        with self.assertRaisesRegex(AssistantError, "失去前台"):
            run.collect(run.open(), PROMPT, FINGERPRINT)
        self.assertNotIn("发送", desktop.actions)

    def test_reject_unchanged_clipboard_even_if_marked(self):
        desktop = FakeDesktop()
        desktop.clipboard = ANSWER
        desktop.new_clipboard = None
        run = self.runner(desktop)
        with self.assertRaisesRegex(AssistantError, "剪贴板未更新"):
            run.collect(run.open(), PROMPT, FINGERPRINT)

    def test_reject_copied_prompt(self):
        desktop = FakeDesktop()
        desktop.new_clipboard = PROMPT
        run = self.runner(desktop)
        with self.assertRaisesRegex(AssistantError, "剪贴板未更新"):
            run.collect(run.open(), PROMPT, FINGERPRINT)

    def test_reject_copied_previous_result(self):
        desktop = FakeDesktop()
        desktop.new_clipboard = "PRAS-20261204-111111-1234\n上一期事项"
        run = self.runner(desktop)
        with self.assertRaisesRegex(AssistantError, "剪贴板未更新"):
            run.collect(run.open(), PROMPT, FINGERPRINT)


class LongAssistantRunTests(unittest.TestCase):
    def setUp(self):
        self.elapsed = 0.0
        self.desktop = FakeDesktop()
        self.desktop.active = ASSISTANT
        self.trace = Mock()
        self.request = cli.make_fingerprint_instruction(FINGERPRINT) + "\n统计指定周期。"
        self.request_control = control((1, 1, 0, 0), "text", value=self.request)
        self.busy_text = control((1, 1, 1, 0), "text", value="正在执行")
        self.reply = control((1, 1, 1, 1), "text", value=ANSWER)
        self.copy_visible = False
        self.desktop.scroll_answer = Mock(side_effect=self.scroll)
        click = self.desktop.click

        def copy(window, candidate):
            self.assertGreaterEqual(self.elapsed, 785)
            click(window, candidate)

        self.desktop.click = copy

    def scroll(self, window, anchor):
        self.assertEqual((window, anchor), (ASSISTANT, self.reply))
        self.assertGreaterEqual(self.elapsed, 785)
        self.copy_visible = True
        return True

    def sleep(self, seconds):
        self.elapsed += seconds

    def run_with_clock(self, max_wait=1800):
        args = argparse.Namespace(
            global_budget_seconds=1800, max_wait_seconds=max_wait, stable_seconds=5,
            assistant_context=[], assistant_enter_sends=False, poll_interval=5,
        )
        with patch("wecom_assistant.time", NS(monotonic=lambda: self.elapsed, sleep=self.sleep)):
            return AssistantRun(self.desktop, self.trace, args).resume(FINGERPRINT)

    def test_waits_beyond_twelve_minutes_then_scrolls_and_copies_once(self):
        controls = self.desktop.controls

        def snapshot(window):
            response = [self.reply] if self.elapsed >= 745 else []
            running = [self.busy_text] if self.elapsed < 780 else []
            copy = [COPY] if self.copy_visible else []
            return [*controls(window), self.request_control, *response, *running, *copy]

        self.desktop.controls = snapshot
        self.assertEqual(self.run_with_clock(), ANSWER)
        self.assertEqual(self.desktop.actions, ["复制"])
        self.desktop.scroll_answer.assert_called_once_with(ASSISTANT, self.reply)
        slow_events = [kwargs for _, kwargs in self.trace.log.call_args_list if kwargs.get("event") == "still_waiting"]
        self.assertEqual(len(slow_events), 1)

    def test_hard_limit_leaves_request_pending_without_clicking(self):
        self.desktop.answer = [self.request_control, self.busy_text]
        with self.assertRaisesRegex(AssistantPending, "仍显示执行中"):
            self.run_with_clock(max_wait=240)
        self.assertEqual(self.elapsed, 240)
        self.assertEqual(self.desktop.actions, [])

    def test_resume_rejects_a_conversation_with_only_an_answer(self):
        self.desktop.answer = [self.reply, COPY]
        with self.assertRaisesRegex(AssistantError, "未找到唯一的原请求"):
            self.run_with_clock()
        self.assertEqual(self.desktop.actions, [])


def screen_rect(x, y, width, height):
    return NS(origin=NS(x=x, y=y), size=NS(width=width, height=height))


class WindowEnlargementTests(unittest.TestCase):
    def test_mac_uses_the_work_area_of_the_current_display_without_full_screen(self):
        desktop = MacDesktop.__new__(MacDesktop)
        primary = NS(frame=lambda: screen_rect(0, 0, 1440, 900))
        secondary = NS(
            frame=lambda: screen_rect(-1920, 0, 1920, 1080),
            visibleFrame=lambda: screen_rect(-1920, 48, 1920, 1002),
        )
        desktop.appkit = NS(NSScreen=NS(screens=lambda: [primary, secondary]))
        desktop.ax = NS(AXUIElementIsAttributeSettable=Mock(return_value=(0, True)))
        small = Window("mac-window", "企业微信", (-1491, -40, -901, 680))
        enlarged = Window("mac-window", "企业微信", (-1920, -150, 0, 852))
        desktop.foreground = Mock(side_effect=[small, small, enlarged])
        desktop.settled_window = Mock(return_value=enlarged)
        desktop.set_geometry = Mock(return_value=True)
        self.assertEqual(desktop.enlarge(small), enlarged)
        (_, size_attr, size_type, size), _ = desktop.set_geometry.call_args_list[0]
        (_, pos_attr, pos_type, point), _ = desktop.set_geometry.call_args_list[1]
        self.assertEqual((size_attr, size_type, size.width, size.height), ("AXSize", 2, 1920, 1002))
        self.assertEqual((pos_attr, pos_type, point.x, point.y), ("AXPosition", 1, -1920, -150))

    def test_mac_does_not_move_a_non_resizable_window(self):
        desktop = MacDesktop.__new__(MacDesktop)
        screen = NS(frame=lambda: screen_rect(0, 0, 1440, 900), visibleFrame=lambda: screen_rect(0, 50, 1440, 820))
        desktop.appkit = NS(NSScreen=NS(screens=lambda: [screen]))
        desktop.ax = NS(AXUIElementIsAttributeSettable=Mock(return_value=(0, False)))
        small = Window("mac-window", "企业微信", (0, 0, 590, 720))
        desktop.foreground = Mock(return_value=small)
        desktop.set_geometry = Mock()
        self.assertEqual(desktop.enlarge(small), small)
        desktop.set_geometry.assert_not_called()

    def test_windows_uses_native_maximize_and_skips_an_already_maximized_window(self):
        desktop = WindowsDesktop.__new__(WindowsDesktop)
        small = Window("win-window", "企业微信", (0, 0, 590, 720), 25)
        enlarged = Window("win-window", "企业微信", (0, 0, 1920, 1020), 25)
        desktop.foreground = Mock(side_effect=[small, enlarged])
        desktop.user = NS(IsZoomed=Mock(side_effect=[False, True]), ShowWindow=Mock())
        desktop.settled_window = Mock(return_value=enlarged)
        self.assertEqual(desktop.enlarge(small), enlarged)
        self.assertEqual(desktop.enlarge(enlarged), enlarged)
        desktop.user.ShowWindow.assert_called_once_with(25, 3)
        desktop.settled_window.assert_called_once_with(small)


class MacSendIconTests(unittest.TestCase):
    def image(self, glyph):
        return NS(convert=lambda _: NS(resize=lambda _: NS(
            getpixel=lambda point: (235, 240, 252) if point in glyph else (65, 124, 232),
        )))

    def test_blue_upward_arrow_passes(self):
        arrow = {(15, 10), (11, 13), (18, 13), (14, 19)}
        self.assertTrue(mac_send_icon_matches(self.image(arrow)))

    def test_generic_blue_button_and_down_arrow_fail(self):
        self.assertFalse(mac_send_icon_matches(self.image(set())))
        down_arrow = {(15, 19), (11, 16), (18, 16), (14, 10)}
        self.assertFalse(mac_send_icon_matches(self.image(down_arrow)))


class MacAccessibilityTests(unittest.TestCase):
    def test_message_text_area_is_read_as_answer_not_as_composer(self):
        def node(role, box, value=None, children=(), title=None, actions=()):
            return {
                "AXRole": role, "AXValue": value, "AXChildren": children,
                "AXTitle": title, "actions": actions, "box": box,
            }

        reply = node("AXTextArea", (225, 230, 570, 310), value=ANSWER)
        copy = node("AXButton", (225, 315, 255, 345), title="复制", actions=("AXPress",))
        row = node("AXRow", (200, 200, 760, 370), children=(reply, copy))
        composer = node("AXTextArea", (220, 550, 660, 650), value="")
        send = node("AXButton", (625, 651, 655, 681), actions=("AXPress",))
        root = node("AXWindow", (0, 0, 900, 700), children=(row, composer, send))
        desktop = MacDesktop.__new__(MacDesktop)
        desktop.attr = lambda native, key: native.get(key)
        desktop.box = lambda native: native["box"]
        desktop.ax = NS(AXUIElementCopyActionNames=lambda native, _: (0, native["actions"]))
        window = Window("assistant", "智能助理·大圆", root["box"], root)

        controls = desktop.controls(window)
        self.assertEqual([control.native for control in composer_controls(window, controls)], [composer])
        answer = next(control for control in controls if control.native is reply)
        self.assertEqual((answer.role, answer.value), ("text", ANSWER))
        self.assertTrue(any(control.native is send and control.role == "button" for control in controls))

    def test_scrolling_sets_only_the_verified_answer_areas_scrollbar(self):
        desktop = MacDesktop.__new__(MacDesktop)
        desktop.require_foreground = Mock()
        scrollbar = {"AXValue": 0.2}
        area = {"AXRole": "AXScrollArea", "AXVerticalScrollBar": scrollbar}
        marker = {"AXParent": {"AXRole": "AXCell", "AXParent": area}}
        anchor = Control((0, 1, 1, 2), "text", (), ANSWER, (20, 20, 300, 120), marker)
        desktop.attr = lambda native, key: native.get(key)
        desktop.ax = NS(AXUIElementIsAttributeSettable=Mock(return_value=(0, True)),
                        AXUIElementSetAttributeValue=Mock(return_value=0),
                        AXUIElementPerformAction=Mock())
        self.assertTrue(desktop.scroll_answer(ASSISTANT, anchor))
        desktop.ax.AXUIElementSetAttributeValue.assert_called_once_with(scrollbar, "AXValue", 1.0)
        desktop.ax.AXUIElementPerformAction.assert_not_called()


class AssistantCliTests(unittest.TestCase):
    def invoke(self, desktop, *options):
        output = io.StringIO()
        with (
            patch("sys.argv", ["collect_wecom_smart_summary.py", *options]),
            patch("wecom_assistant.make_desktop", return_value=desktop),
            patch.object(cli, "_print_countdown"),
            patch.object(cli, "generate_fingerprint", return_value=FINGERPRINT),
            contextlib.redirect_stdout(output),
        ):
            return cli.main(), output.getvalue()

    def test_entry_only_retains_diagnostics_and_never_opens_a_conversation(self):
        desktop = FakeDesktop(shortcut=True)
        with tempfile.TemporaryDirectory() as path:
            code, output = self.invoke(desktop, "--entry-only", "--screenshot-dir", path)
            self.assertEqual(code, 0)
            self.assertIn("已确认大圆窗口", output)
            self.assertEqual(desktop.actions, ["shortcut"])
            self.assertEqual(len(list(Path(path).glob("*/trace.jsonl"))), 1)

    def test_default_full_mode_outputs_verified_result_and_cleans_own_run(self):
        desktop = FakeDesktop()
        with tempfile.TemporaryDirectory() as path:
            base = Path(path)
            sibling = base / "unrelated.txt"
            sibling.write_text("keep", encoding="utf-8")
            output_json = base / "summary.json"
            code, output = self.invoke(
                desktop, "--period", "2026-11-30..2026-12-04", "--stable-seconds", "0",
                "--screenshot-dir", path, "--output-json", str(output_json),
            )
            self.assertEqual(code, 0, output)
            self.assertIn(ANSWER, output)
            self.assertEqual(json.loads(output_json.read_text())["fingerprint"], FINGERPRINT)
            self.assertEqual(sibling.read_text(encoding="utf-8"), "keep")
            self.assertEqual(list(base.glob("*/trace.jsonl")), [])

    def test_failure_keeps_trace_and_never_writes_result(self):
        desktop = FakeDesktop()
        desktop.entry = []
        with tempfile.TemporaryDirectory() as path:
            result = Path(path) / "summary.json"
            code, output = self.invoke(
                desktop, "--period", "2026-11-30..2026-12-04",
                "--screenshot-dir", path, "--output-json", str(result),
            )
            self.assertEqual(code, 1, output)
            self.assertIn("企微采集停止", output)
            self.assertFalse(result.exists())
            self.assertEqual(len(list(Path(path).glob("*/failure_summary.md"))), 1)

    def test_pending_exit_preserves_fingerprint_and_writes_no_report(self):
        desktop = FakeDesktop(shortcut=True)
        with tempfile.TemporaryDirectory() as path, patch.object(
            AssistantRun, "collect", side_effect=AssistantPending(f"本次标识 {FINGERPRINT}"),
        ):
            result = Path(path) / "summary.json"
            code, output = self.invoke(desktop, "--screenshot-dir", path, "--output-json", str(result))
            self.assertEqual(code, 75)
            self.assertIn("待取回", output)
            self.assertFalse(result.exists())
            trace = next(Path(path).glob("*/trace.jsonl")).read_text(encoding="utf-8")
            self.assertIn(FINGERPRINT, trace)
            self.assertIn('"status": "pending"', trace)


if __name__ == "__main__":
    unittest.main()
