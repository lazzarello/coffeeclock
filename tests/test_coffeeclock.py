import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
import time as real_time
import types
import unittest
from contextlib import redirect_stdout
from unittest import mock


REPO_ROOT = Path(__file__).resolve().parent.parent
DEVICE_CODE_PATH = REPO_ROOT / "device" / "code.py"
DEPLOY_PATH = REPO_ROOT / "deploy.py"


class _Pin:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return f"Pin({self.name})"


class _DeepSleepTriggered(Exception):
    def __init__(self, alarms):
        super().__init__("deep sleep")
        self.alarms = alarms


class _FakeHarness:
    """In-memory mock of CircuitPython 10/11 MagTag hardware for host unit tests."""

    def __init__(self):
        self.now = 1_700_000_000  # 2023-11-14 22:13:20 UTC
        self.monotonic = 100.0
        self.sleep_memory = bytearray(4096)
        self.wake_alarm = None
        self.ntp_should_fail = False
        self.ntp_time = None
        self.wifi_connects = 0
        self.wifi_enabled = False
        self.wifi_connected = False
        self.battery_volts = 4.2
        self.button_values = {"BUTTON_A": True, "BUTTON_D": True}
        self.queued_events = []
        self.refresh_log = []
        self.last_sleep_alarms = None
        self._modules = self._build_modules()

    def _snapshot_group(self, group):
        visible = []

        def walk(node):
            if getattr(node, "hidden", False):
                return
            if hasattr(node, "text"):
                visible.append(node.text)
            for child in getattr(node, "children", ()):
                walk(child)

        if group is not None:
            walk(group)
        return tuple(visible)

    def _build_modules(self):
        harness = self

        # alarm + submodules
        alarm_mod = types.ModuleType("alarm")
        alarm_pin_mod = types.ModuleType("alarm.pin")
        alarm_time_mod = types.ModuleType("alarm.time")

        class PinAlarm:
            def __init__(self, pin, value=False, pull=False):
                self.pin = pin
                self.value = value
                self.pull = pull

        class TimeAlarm:
            def __init__(self, monotonic_time=None, epoch_time=None):
                self.monotonic_time = monotonic_time
                self.epoch_time = epoch_time

        alarm_pin_mod.PinAlarm = PinAlarm
        alarm_time_mod.TimeAlarm = TimeAlarm
        alarm_mod.pin = alarm_pin_mod
        alarm_mod.time = alarm_time_mod
        alarm_mod.sleep_memory = harness.sleep_memory
        alarm_mod.wake_alarm = None

        def exit_and_deep_sleep_until_alarms(*alarms):
            harness.last_sleep_alarms = alarms
            raise _DeepSleepTriggered(alarms)

        alarm_mod.exit_and_deep_sleep_until_alarms = exit_and_deep_sleep_until_alarms

        # board
        board_mod = types.ModuleType("board")
        board_mod.BUTTON_A = _Pin("BUTTON_A")
        board_mod.BUTTON_D = _Pin("BUTTON_D")
        board_mod.BATTERY = _Pin("BATTERY")

        analogio_mod = types.ModuleType("analogio")

        class AnalogIn:
            def __init__(self, pin):
                assert pin is board_mod.BATTERY

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            @property
            def value(self):
                if harness.battery_volts is None:
                    raise OSError("battery ADC unavailable")
                return round(harness.battery_volts * 65535 / 6.6)

        analogio_mod.AnalogIn = AnalogIn

        class FakeBoardDisplay:
            def __init__(self):
                self.width = 296
                self.height = 128
                self.root_group = None
                self.time_to_refresh = 0.0
                self._busy_polls = 0
                self._current_start_sequence = None

            def update_refresh_mode(self, start_sequence, seconds_per_frame=180):
                self._current_start_sequence = bytes(start_sequence)

            @property
            def busy(self):
                if self._busy_polls > 0:
                    self._busy_polls -= 1
                    return True
                return False

            def refresh(self):
                self._busy_polls = 1
                harness.refresh_log.append(
                    {
                        "start": self._current_start_sequence,
                        "texts": harness._snapshot_group(self.root_group),
                    }
                )

        board_mod.DISPLAY = FakeBoardDisplay()

        # digitalio
        digitalio_mod = types.ModuleType("digitalio")

        class Pull:
            UP = "UP"

        class DigitalInOut:
            def __init__(self, pin):
                self.pin = pin
                self.deinited = False

            def switch_to_input(self, pull=None):
                self.pull = pull

            @property
            def value(self):
                return harness.button_values.get(self.pin.name, True)

            def deinit(self):
                self.deinited = True

        digitalio_mod.Pull = Pull
        digitalio_mod.DigitalInOut = DigitalInOut

        # displayio
        displayio_mod = types.ModuleType("displayio")

        class Group:
            def __init__(self):
                self.children = []
                self.hidden = False

            def append(self, item):
                self.children.append(item)

        class Bitmap:
            def __init__(self, width, height, value_count):
                self.width = width
                self.height = height
                self.data = {}

            def __setitem__(self, key, value):
                self.data[key] = value

        class Palette:
            def __init__(self, count):
                self.colors = [0] * count

            def __setitem__(self, idx, val):
                self.colors[idx] = val

            def make_transparent(self, idx):
                pass

        class TileGrid:
            def __init__(self, bitmap, pixel_shader=None, x=0, y=0):
                self.bitmap = bitmap
                self.pixel_shader = pixel_shader
                self.x = x
                self.y = y

        displayio_mod.Group = Group
        displayio_mod.Bitmap = Bitmap
        displayio_mod.Palette = Palette
        displayio_mod.TileGrid = TileGrid

        # keypad
        keypad_mod = types.ModuleType("keypad")

        class Event:
            def __init__(self, key_number=0, pressed=False):
                self.key_number = key_number
                self.pressed = pressed
                self.released = not pressed

        class EventQueue:
            def get_into(self, target):
                if not harness.queued_events:
                    return False
                key_num, pressed = harness.queued_events.pop(0)
                target.key_number = key_num
                target.pressed = pressed
                target.released = not pressed
                return True

        class Keys:
            def __init__(self, pins, value_when_pressed=False):
                self.pins = pins
                self.events = EventQueue()
                self.deinited = False

            def deinit(self):
                self.deinited = True

        keypad_mod.Event = Event
        keypad_mod.Keys = Keys

        # rtc
        rtc_mod = types.ModuleType("rtc")

        class RTC:
            @property
            def datetime(self):
                return real_time.gmtime(harness.now)

            @datetime.setter
            def datetime(self, value):
                harness.now = int(real_time.mktime(value)) - real_time.timezone

        rtc_mod.RTC = RTC

        # wifi, socketpool, adafruit_ntp
        wifi_mod = types.ModuleType("wifi")

        class Radio:
            @property
            def enabled(self):
                return harness.wifi_enabled

            @enabled.setter
            def enabled(self, val):
                harness.wifi_enabled = bool(val)
                if not val:
                    harness.wifi_connected = False

            @property
            def connected(self):
                return harness.wifi_connected

            def connect(self, ssid, password, timeout=10):
                harness.wifi_connects += 1
                if harness.ntp_should_fail:
                    raise OSError("network unreachable")
                harness.wifi_connected = True

            def stop_station(self):
                harness.wifi_connected = False

        wifi_mod.radio = Radio()

        socketpool_mod = types.ModuleType("socketpool")

        class SocketPool:
            def __init__(self, radio):
                self.radio = radio

        socketpool_mod.SocketPool = SocketPool

        ntp_mod = types.ModuleType("adafruit_ntp")

        class NTP:
            def __init__(self, pool):
                self.pool = pool

            @property
            def datetime(self):
                if harness.ntp_should_fail:
                    raise OSError("NTP timeout")
                ts = harness.ntp_time if harness.ntp_time is not None else harness.now
                return real_time.gmtime(ts)

        ntp_mod.NTP = NTP

        # supervisor
        supervisor_mod = types.ModuleType("supervisor")
        supervisor_mod.runtime = types.SimpleNamespace(serial_connected=True)

        # terminalio & adafruit_display_text.label
        terminalio_mod = types.ModuleType("terminalio")
        terminalio_mod.FONT = object()

        display_text_pkg = types.ModuleType("adafruit_display_text")
        label_mod = types.ModuleType("adafruit_display_text.label")

        class Label:
            def __init__(self, font, text="", scale=1, color=0, anchor_point=(0, 0), anchored_position=(0, 0)):
                self.font = font
                self.text = text
                self.scale = scale
                self.color = color
                self.anchor_point = anchor_point
                self.anchored_position = anchored_position
                self.hidden = False

        label_mod.Label = Label
        display_text_pkg.label = label_mod

        return {
            "alarm": alarm_mod,
            "alarm.pin": alarm_pin_mod,
            "alarm.time": alarm_time_mod,
            "analogio": analogio_mod,
            "board": board_mod,
            "digitalio": digitalio_mod,
            "displayio": displayio_mod,
            "keypad": keypad_mod,
            "rtc": rtc_mod,
            "supervisor": supervisor_mod,
            "wifi": wifi_mod,
            "socketpool": socketpool_mod,
            "adafruit_ntp": ntp_mod,
            "terminalio": terminalio_mod,
            "adafruit_display_text": display_text_pkg,
            "adafruit_display_text.label": label_mod,
        }

    def load_module(self):
        spec = importlib.util.spec_from_file_location("coffeeclock_device", DEVICE_CODE_PATH)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, self._modules):
            spec.loader.exec_module(module)
        return module

    def run_wake(self, module, env, wake_alarm=None):
        self._modules["alarm"].wake_alarm = wake_alarm
        self.last_sleep_alarms = None
        buf = io.StringIO()

        def fake_time():
            return self.now

        def fake_monotonic():
            return self.monotonic

        def fake_sleep(seconds):
            self.monotonic += seconds

        def fake_localtime(ts=None):
            return real_time.gmtime(self.now if ts is None else ts)

        with mock.patch.dict(sys.modules, self._modules), mock.patch.dict(os.environ, env, clear=True), mock.patch.object(
            module.time, "time", side_effect=fake_time
        ), mock.patch.object(module.time, "monotonic", side_effect=fake_monotonic), mock.patch.object(
            module.time, "sleep", side_effect=fake_sleep
        ), mock.patch.object(
            module.time, "localtime", side_effect=fake_localtime
        ), redirect_stdout(
            buf
        ):
            try:
                module.run()
            except _DeepSleepTriggered:
                pass
        return buf.getvalue()

    def sleep_duration(self):
        assert self.last_sleep_alarms is not None
        time_alarms = [a for a in self.last_sleep_alarms if isinstance(a, self._modules["alarm.time"].TimeAlarm)]
        assert len(time_alarms) == 1
        return round(time_alarms[0].monotonic_time - self.monotonic)


class TestCoffeeclockConfigAndState(unittest.TestCase):
    def setUp(self):
        self.h = _FakeHarness()
        self.mod = self.h.load_module()

    def test_defaults_and_wifi_fallback_warning(self):
        buf = io.StringIO()
        with mock.patch.dict(
            os.environ,
            {"CIRCUITPY_WIFI_SSID": "oldnet", "CIRCUITPY_WIFI_PASSWORD": "secret"},
            clear=True,
        ), redirect_stdout(buf):
            cfg = self.mod.load_config()
        self.assertEqual(cfg["ssid"], "oldnet")
        self.assertEqual(cfg["password"], "secret")
        self.assertEqual(cfg["sync_interval"], 12 * 3600)
        self.assertEqual(cfg["brew_step_minutes"], 20)
        self.assertEqual([s[0] for s in cfg["stages"]], [0, 1200, 2400, 3600])
        self.assertEqual(cfg["reset_seconds"], 4800)
        self.assertEqual(cfg["refresh_mode"], "fast")
        self.assertEqual(cfg["battery_display_percent"], 20)
        self.assertEqual(cfg["battery_recharge_percent"], 10)
        self.assertIn("rename CIRCUITPY_WIFI_SSID", buf.getvalue())

    def test_custom_messages_non_uniform_times_and_no_auto_reset(self):
        env = {
            "WIFI_SSID": "coffee",
            "WIFI_PASSWORD": "beans",
            "UTC_OFFSET_MINUTES": "-480",
            "SYNC_INTERVAL_HOURS": "24",
            "BREW_STEP_MINUTES": "20",
            "BREW_RESET_MINUTES": "0",
            "BREW_STAGE_1_MINUTES": "15",
            "BREW_STAGE_1_TEXT": "warm",
            "BREW_STAGE_2_MINUTES": "0",
            "BREW_STAGE_2_TEXT": "piping hot",
            "BREW_STAGE_3_TEXT": "old pot",  # omits _MINUTES -> (3 - 1) * 20 = 40
            "IDLE_TITLE": "BREW",
            "IDLE_SUBTITLE": "tap left",
            "BREWED_TITLE": "MADE AT",
            "DISPLAY_REFRESH_MODE": "mono",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = self.mod.load_config()
        self.assertEqual(cfg["ssid"], "coffee")
        self.assertEqual(cfg["offset_seconds"], -480 * 60)
        self.assertEqual(cfg["sync_interval"], 24 * 3600)
        self.assertIsNone(cfg["reset_seconds"])
        self.assertEqual(cfg["stages"], ((0, "piping hot"), (900, "warm"), (2400, "old pot")))
        self.assertEqual(cfg["idle_title"], "BREW")
        self.assertEqual(cfg["idle_subtitle"], "tap left")
        self.assertEqual(cfg["brewed_title"], "MADE AT")
        self.assertEqual(cfg["refresh_mode"], "mono")

    def test_invalid_config_values_fall_back_safely(self):
        env = {
            "WIFI_SSID": "net",
            "SYNC_INTERVAL_HOURS": "0",
            "BREW_STEP_MINUTES": "not-an-int",
            "DISPLAY_REFRESH_MODE": "turbo",
            "BATTERY_DISPLAY_PERCENT": "101",
            "BATTERY_RECHARGE_PERCENT": "-1",
        }
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(buf):
            cfg = self.mod.load_config()
        self.assertEqual(cfg["sync_interval"], 12 * 3600)
        self.assertEqual(cfg["brew_step_minutes"], 20)
        self.assertEqual(cfg["refresh_mode"], "fast")
        self.assertEqual(cfg["battery_display_percent"], 20)
        self.assertEqual(cfg["battery_recharge_percent"], 10)

    def test_sleep_memory_roundtrip_and_cold_boot_reset(self):
        state = {
            "synced": True,
            "has_brew": True,
            "display_valid": True,
            "rendered_stage": 2,
            "rendered_battery": 20,
            "brewed_at": 1_700_000_123,
            "last_sync_at": 1_700_000_000,
            "next_sync_at": 1_700_043_200,
            "fast_refresh_count": 7,
            "sync_failures": 3,
        }
        self.mod.save_state(state)
        self.assertEqual(self.mod.load_state(object()), state)
        self.assertFalse(self.mod.load_state(None)["synced"])
        self.h.sleep_memory[0] = 0x00
        self.assertFalse(self.mod.load_state(object())["synced"])


class TestCoffeeclockLifecycle(unittest.TestCase):
    def setUp(self):
        self.h = _FakeHarness()
        self.mod = self.h.load_module()
        self.env = {"WIFI_SSID": "home", "WIFI_PASSWORD": "pw", "UTC_OFFSET_MINUTES": "0"}

    def _pin_alarm(self, pin):
        return self.h._modules["alarm.pin"].PinAlarm(pin, value=False, pull=True)

    def _time_alarm(self):
        return self.h._modules["alarm.time"].TimeAlarm(monotonic_time=self.h.monotonic)

    def test_cold_boot_silent_sync_and_full_brew_stage_lifecycle(self):
        # 1. Cold boot -> NTP sync -> full monochrome refresh PLEASE -> sleep 12h
        self.h.run_wake(self.mod, self.env, wake_alarm=None)
        self.assertEqual(self.h.wifi_connects, 1)
        self.assertFalse(self.h.wifi_enabled)
        self.assertEqual(len(self.h.refresh_log), 1)
        self.assertEqual(self.h.refresh_log[0]["start"], self.mod.MONO_FULL_START_SEQUENCE)
        self.assertIn("PLEASE", self.h.refresh_log[0]["texts"])
        self.assertFalse(any(text.startswith("battery <") for text in self.h.refresh_log[0]["texts"]))
        self.assertEqual(self.h.sleep_duration(), 12 * 3600 + 1)

        # 2. 12h silent TimeAlarm wake while idle -> NTP sync, ZERO display refresh
        self.h.now += 12 * 3600 + 1
        self.h.run_wake(self.mod, self.env, wake_alarm=self._time_alarm())
        self.assertEqual(self.h.wifi_connects, 2)
        self.assertFalse(self.h.wifi_enabled)
        self.assertEqual(len(self.h.refresh_log), 1)
        self.assertEqual(self.h.sleep_duration(), 12 * 3600 + 1)

        # 3. Press BUTTON_A -> NO Wi-Fi, fast monochrome refresh BREWED AT stage 0
        self.h.now += 300
        brew_ts = self.h.now
        self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(self.h._modules["board"].BUTTON_A))
        self.assertEqual(self.h.wifi_connects, 2)
        self.assertEqual(len(self.h.refresh_log), 2)
        self.assertEqual(self.h.refresh_log[1]["start"], self.mod.FAST_MONO_START_SEQUENCE)
        self.assertIn("BREWED AT", self.h.refresh_log[1]["texts"])
        self.assertIn("fresh & hot - peak flavor", self.h.refresh_log[1]["texts"])
        self.assertEqual(self.h.sleep_duration(), 1201)

        # 4. Duplicate BUTTON_A in the same minute -> skips display refresh
        self.h.now += 10
        self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(self.h._modules["board"].BUTTON_A))
        self.assertEqual(len(self.h.refresh_log), 2)
        brew_ts = self.h.now

        # 5. Advance through +20m, +40m, +60m stages -> zero Wi-Fi, fast monochrome updates
        expected_texts = [
            "still cozy - tasting notes intact",
            "getting questionable...",
            "bold choice - time for a fresh pot?",
        ]
        for idx, next_text in enumerate(expected_texts, start=1):
            self.h.now = brew_ts + idx * 1200 + 1
            before = len(self.h.refresh_log)
            self.h.run_wake(self.mod, self.env, wake_alarm=self._time_alarm())
            self.assertEqual(self.h.wifi_connects, 2)
            self.assertEqual(len(self.h.refresh_log), before + 1)
            self.assertEqual(self.h.refresh_log[-1]["start"], self.mod.FAST_MONO_START_SEQUENCE)
            self.assertIn(next_text, self.h.refresh_log[-1]["texts"])

        # 6. +80m auto-reset -> transitions back to PLEASE and resumes 12h NTP schedule
        self.h.now = brew_ts + 4 * 1200 + 1
        before = len(self.h.refresh_log)
        self.h.run_wake(self.mod, self.env, wake_alarm=self._time_alarm())
        self.assertEqual(self.h.wifi_connects, 2)
        self.assertEqual(len(self.h.refresh_log), before + 1)
        self.assertIn("PLEASE", self.h.refresh_log[-1]["texts"])
        self.assertGreater(self.h.sleep_duration(), 3600)

        # 7. Pressing BUTTON_D while already on PLEASE -> zero display refresh
        before = len(self.h.refresh_log)
        self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(self.h._modules["board"].BUTTON_D))
        self.assertEqual(len(self.h.refresh_log), before)

    def test_low_battery_on_brew_and_reset_then_recovery_while_idle(self):
        self.h.run_wake(self.mod, self.env)
        board = self.h._modules["board"]
        # Dropping within the hidden range doesn't trigger a redraw.
        before = len(self.h.refresh_log)
        self.h.battery_volts = 3.70
        self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(board.BUTTON_D))
        self.assertEqual(len(self.h.refresh_log), before)

        self.h.battery_volts = 3.60
        self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(board.BUTTON_D))
        texts = self.h.refresh_log[-1]["texts"]
        self.assertIn("PLEASE", texts)
        self.assertIn("battery < 20%", texts)

        self.h.battery_volts = 3.54
        self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(board.BUTTON_A))
        texts = self.h.refresh_log[-1]["texts"]
        self.assertIn("BREWED AT", texts)
        self.assertIn("battery < 10%", texts)
        self.assertNotIn("RECHARGE ME", texts)

        self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(board.BUTTON_D))
        texts = self.h.refresh_log[-1]["texts"]
        self.assertIn("RECHARGE ME", texts)
        self.assertIn("battery < 10%", texts)
        self.assertNotIn("PLEASE", texts)

        before = len(self.h.refresh_log)
        self.h.battery_volts = 4.2
        self.h.now += self.h.sleep_duration()
        self.h.run_wake(self.mod, self.env, wake_alarm=self._time_alarm())
        self.assertEqual(len(self.h.refresh_log), before + 1)
        self.assertIn("PLEASE", self.h.refresh_log[-1]["texts"])
        self.assertFalse(any(text.startswith("battery <") for text in self.h.refresh_log[-1]["texts"]))

    def test_configurable_display_and_recharge_thresholds(self):
        env = dict(self.env, BATTERY_DISPLAY_PERCENT="100", BATTERY_RECHARGE_PERCENT="30")
        self.h.run_wake(self.mod, env)
        texts = self.h.refresh_log[-1]["texts"]
        self.assertIn("battery < 100%", texts)
        self.assertIn("PLEASE", texts)

        self.h.battery_volts = 3.72  # Between 20% and 30%.
        self.h.run_wake(self.mod, env, wake_alarm=self._time_alarm())
        texts = self.h.refresh_log[-1]["texts"]
        self.assertIn("battery < 30%", texts)
        self.assertIn("RECHARGE ME", texts)

        self.h.run_wake(self.mod, dict(env, BATTERY_DISPLAY_PERCENT="0"), wake_alarm=self._time_alarm())
        texts = self.h.refresh_log[-1]["texts"]
        self.assertIn("RECHARGE ME", texts)
        self.assertFalse(any(text.startswith("battery <") for text in texts))

    def test_unavailable_battery_reading_keeps_normal_prompt(self):
        self.h.battery_volts = None
        self.h.run_wake(self.mod, self.env)
        texts = self.h.refresh_log[-1]["texts"]
        self.assertIn("PLEASE", texts)
        self.assertFalse(any(text.startswith("battery <") for text in texts))
        self.assertEqual(self.mod.load_state(object())["rendered_battery"], 0)

    def test_initial_sync_failure_backoff_and_recovery(self):
        self.h.ntp_should_fail = True
        self.h.run_wake(self.mod, self.env, wake_alarm=None)
        self.assertEqual(len(self.h.refresh_log), 1)
        self.assertIn("Waiting for network time", self.h.refresh_log[0]["texts"])
        self.assertEqual(self.h.sleep_duration(), 60)

        # Second failure: no duplicate display refresh, backoff rises to 120s
        self.h.now += 60
        self.h.run_wake(self.mod, self.env, wake_alarm=self._time_alarm())
        self.assertEqual(len(self.h.refresh_log), 1)
        self.assertEqual(self.h.sleep_duration(), 120)

        # Network recovers -> syncs and shows PLEASE
        self.h.ntp_should_fail = False
        self.h.now += 120
        self.h.run_wake(self.mod, self.env, wake_alarm=self._time_alarm())
        self.assertEqual(len(self.h.refresh_log), 2)
        self.assertIn("PLEASE", self.h.refresh_log[1]["texts"])

    def test_periodic_full_refresh_after_ten_fast_updates(self):
        self.h.run_wake(self.mod, self.env, wake_alarm=None)
        for step in range(10):
            self.h.now += 120
            pin = self.h._modules["board"].BUTTON_A if step % 2 == 0 else self.h._modules["board"].BUTTON_D
            self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(pin))
            self.assertEqual(self.h.refresh_log[-1]["start"], self.mod.FAST_MONO_START_SEQUENCE)

        # 11th update hits FULL_REFRESH_EVERY (10) -> full monochrome clean refresh
        self.h.now += 120
        self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(self.h._modules["board"].BUTTON_A))
        self.assertEqual(self.h.refresh_log[-1]["start"], self.mod.MONO_FULL_START_SEQUENCE)
        self.assertEqual(self.mod.load_state(object())["fast_refresh_count"], 0)

    def test_auto_reset_disabled_stops_brew_wakes_on_final_stage(self):
        env = dict(self.env, BREW_RESET_MINUTES="0", BREW_STAGE_1_MINUTES="0", BREW_STAGE_1_TEXT="fresh")
        self.h.run_wake(self.mod, env, wake_alarm=None)
        self.h.now += 60
        self.h.run_wake(self.mod, env, wake_alarm=self._pin_alarm(self.h._modules["board"].BUTTON_A))
        self.assertGreater(self.h.sleep_duration(), 11 * 3600)

    def test_follow_up_reset_during_refresh_is_handled_before_sleep(self):
        self.h.run_wake(self.mod, self.env, wake_alarm=None)
        self.h.queued_events.append((1, True))
        self.h.now += 60
        self.h.run_wake(self.mod, self.env, wake_alarm=self._pin_alarm(self.h._modules["board"].BUTTON_A))
        self.assertFalse(self.mod.load_state(object())["has_brew"])
        self.assertIn("PLEASE", self.h.refresh_log[-1]["texts"])

    def test_mono_and_standard_refresh_modes(self):
        env_mono = dict(self.env, DISPLAY_REFRESH_MODE="mono")
        self.h.run_wake(self.mod, env_mono, wake_alarm=None)
        self.assertEqual(self.h.refresh_log[-1]["start"], self.mod.MONO_FULL_START_SEQUENCE)

        h2 = _FakeHarness()
        mod2 = h2.load_module()
        env_std = dict(self.env, DISPLAY_REFRESH_MODE="standard")
        h2.run_wake(mod2, env_std, wake_alarm=None)
        self.assertIsNone(h2.refresh_log[-1]["start"])


class TestDeployScript(unittest.TestCase):
    def _load_deploy(self):
        spec = importlib.util.spec_from_file_location("coffeeclock_deploy", DEPLOY_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def _make_fake_drive(self, root):
        (root / "boot_out.txt").write_text(
            "Adafruit CircuitPython 11.0.0 on 2026-12-08; Adafruit MagTag with ESP32S2\n"
            "Board ID:adafruit_magtag_2.9_grayscale\n",
            encoding="utf-8",
        )
        (root / "lib").mkdir()
        (root / "lib" / "adafruit_ntp.mpy").write_bytes(b"fake")
        (root / "lib" / "adafruit_datetime.mpy").write_bytes(b"fake")
        (root / "lib" / "adafruit_dateutil").mkdir()
        (root / "lib" / "adafruit_dateutil" / "zones.txt").write_text("Etc/UTC\n", encoding="utf-8")

    def test_deploy_warns_about_legacy_circuitpy_wifi_ssid(self):
        deploy_mod = self._load_deploy()
        with tempfile.TemporaryDirectory() as tmp:
            drive = Path(tmp)
            self._make_fake_drive(drive)
            (drive / "settings.toml").write_text(
                'CIRCUITPY_WIFI_SSID = "x"\nCIRCUITPY_WIFI_PASSWORD = "y"\n', encoding="utf-8"
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                deploy_mod.deploy(drive)
            output = buf.getvalue()
            self.assertIn("Deployed Coffeeclock", output)
            self.assertIn("CIRCUITPY_WIFI_SSID", output)
            self.assertTrue((drive / "code.py").is_file())

    def test_deploy_no_warning_when_wifi_ssid_present(self):
        deploy_mod = self._load_deploy()
        with tempfile.TemporaryDirectory() as tmp:
            drive = Path(tmp)
            self._make_fake_drive(drive)
            (drive / "settings.toml").write_text(
                'WIFI_SSID = "x"\nWIFI_PASSWORD = "y"\n', encoding="utf-8"
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                deploy_mod.deploy(drive)
            self.assertNotIn("CIRCUITPY_WIFI_SSID", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
