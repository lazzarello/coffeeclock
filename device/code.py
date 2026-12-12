import math
import os
import struct
import time

import alarm
import analogio
import board
import digitalio
import displayio
import keypad
import rtc
import supervisor
import terminalio
from adafruit_display_text import label

try:
    from adafruit_datetime import datetime as _dt
    from adafruit_dateutil import tz as _tz
except ImportError:
    _dt = None
    _tz = None


DISPLAY_WIDTH = 296
DISPLAY_HEIGHT = 128

DEFAULT_SYNC_INTERVAL_HOURS = 12
DEFAULT_BREW_STEP_MINUTES = 20
DEFAULT_BREW_STAGE_TEXTS = (
    "fresh & hot - peak flavor",
    "still cozy - tasting notes intact",
    "getting questionable...",
    "bold choice - time for a fresh pot?",
)
DEFAULT_IDLE_TITLE = "PLEASE"
LOW_BATTERY_TITLE = "RECHARGE ME"
DEFAULT_BATTERY_RECHARGE_PERCENT = 10
DEFAULT_BATTERY_DISPLAY_PERCENT = 20
# Approximate single-cell LiPo voltages at 0%, 10%, ..., 100%.
BATTERY_VOLTAGES = (3.30, 3.55, 3.69, 3.75, 3.79, 3.82, 3.87, 3.95, 4.02, 4.10, 4.17)
BATTERY_RECHARGE_FLAG = 0x80
DEFAULT_IDLE_SUBTITLE = "press left button when you brew"
DEFAULT_BREWED_TITLE = "BREWED AT"
DEFAULT_REFRESH_MODE = "fast"

MAX_BREW_STAGES = 250
FULL_REFRESH_EVERY = 10
INIT_RETRY_BACKOFF = (60, 120, 300, 600, 900)
BG_RETRY_BACKOFF = (900, 1800, 3600, 7200)
BUTTON_RELEASE_TIMEOUT = 5.0

STATE_FORMAT = "<2sBBBIIIBB"
STATE_SIZE = struct.calcsize(STATE_FORMAT)
STATE_MAGIC = b"CC"
STATE_VERSION = 4
FLAG_SYNCED = 1 << 0
FLAG_HAS_BREW = 1 << 1
FLAG_DISPLAY_VALID = 1 << 2
STAGE_BLANK = 254
STAGE_NONE = 255

# SSD1680 command sequences for board.DISPLAY.update_refresh_mode() (two-byte sequence length).
# Kept at module scope so EPaperDisplay retains a live buffer reference.
MONO_FULL_START_SEQUENCE = (
    b"\x12\x80\x00\x14"          # SWRESET + 20ms delay
    b"\x11\x00\x01\x03"          # RAM data entry mode (X inc, Y inc)
    b"\x3c\x00\x01\x05"          # Border waveform (white)
    b"\x18\x00\x01\x80"          # Internal temperature sensor
    b"\x01\x00\x03\x27\x01\x00"  # Driver output control (296 gates)
    b"\x4e\x00\x01\x00"          # RAM X address counter
    b"\x4f\x00\x02\x00\x00"      # RAM Y address counter
    b"\x22\x00\x01\xf7"          # OTP Mode 1 monochrome full refresh
)
FAST_MONO_START_SEQUENCE = (
    b"\x12\x80\x00\x14"          # SWRESET + 20ms delay
    b"\x11\x00\x01\x03"          # RAM data entry mode (X inc, Y inc)
    b"\x3c\x00\x01\x80"          # Border HiZ (minimize border flash)
    b"\x01\x00\x03\x27\x01\x00"  # Driver output control (296 gates)
    b"\x4e\x00\x01\x00"          # RAM X address counter
    b"\x4f\x00\x02\x00\x00"      # RAM Y address counter
    b"\x1a\x00\x01\x64"          # Temperature register -> fast OTP waveform profile
    b"\x22\x00\x01\xd7"          # Load OTP Mode 1 from temp reg & refresh monochrome
)


def log(*args):
    # Never block on USB CDC when no host terminal is reading serial output.
    if getattr(getattr(supervisor, "runtime", None), "serial_connected", True):
        print(*args)


def _getenv_int(key, default, minimum=None, maximum=None):
    raw = os.getenv(key)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        log(f"Invalid integer for {key!r}: {raw!r}; using {default}")
        return default
    if minimum is not None and value < minimum:
        log(f"Value for {key!r} must be >= {minimum}; using {default}")
        return default
    if maximum is not None and value > maximum:
        log(f"Value for {key!r} must be <= {maximum}; using {default}")
        return default
    return value


def _getenv_str(key, default):
    raw = os.getenv(key)
    if raw is None:
        return default
    text = str(raw).strip()
    return text if text else default


def load_config():
    ssid = os.getenv("WIFI_SSID")
    if ssid:
        password = os.getenv("WIFI_PASSWORD") or ""
    else:
        ssid = os.getenv("CIRCUITPY_WIFI_SSID")
        password = os.getenv("CIRCUITPY_WIFI_PASSWORD") or ""
        if ssid:
            log(
                "Warning: rename CIRCUITPY_WIFI_SSID/PASSWORD to WIFI_SSID/PASSWORD "
                "in settings.toml to prevent Wi-Fi auto-connect on deep-sleep wakes."
            )

    zone_name = _getenv_str("TZ", "")
    zone = None
    zone_error = False
    if zone_name:
        if _tz is not None and _dt is not None:
            zone = _tz.gettz(zone_name)
            if zone is None:
                log("Unknown time zone in settings.toml:", zone_name)
                zone_error = True
        else:
            log("TZ set in settings.toml, but adafruit_datetime/adafruit_dateutil is missing.")

    offset_seconds = 0 if zone is not None else _getenv_int("UTC_OFFSET_MINUTES", 0) * 60
    sync_interval = _getenv_int("SYNC_INTERVAL_HOURS", DEFAULT_SYNC_INTERVAL_HOURS, minimum=1) * 3600
    brew_step_minutes = _getenv_int("BREW_STEP_MINUTES", DEFAULT_BREW_STEP_MINUTES, minimum=1)

    custom_stages = []
    for index in range(1, MAX_BREW_STAGES + 1):
        text = os.getenv(f"BREW_STAGE_{index}_TEXT")
        if text is None:
            break
        default_minutes = (index - 1) * brew_step_minutes
        minutes = _getenv_int(f"BREW_STAGE_{index}_MINUTES", default_minutes, minimum=0)
        custom_stages.append((minutes * 60, str(text)))

    if custom_stages:
        custom_stages.sort(key=lambda item: item[0])
        stages = tuple(custom_stages)
    else:
        stages = tuple(
            (i * brew_step_minutes * 60, text)
            for i, text in enumerate(DEFAULT_BREW_STAGE_TEXTS)
        )

    last_stage_minutes = (stages[-1][0] // 60) if stages else 0
    default_reset_minutes = last_stage_minutes + brew_step_minutes
    reset_minutes = _getenv_int("BREW_RESET_MINUTES", default_reset_minutes, minimum=0)
    reset_seconds = None if reset_minutes == 0 else reset_minutes * 60

    refresh_mode = _getenv_str("DISPLAY_REFRESH_MODE", DEFAULT_REFRESH_MODE).lower()
    if refresh_mode not in ("fast", "mono", "standard"):
        log(f"Unknown DISPLAY_REFRESH_MODE {refresh_mode!r}; using {DEFAULT_REFRESH_MODE!r}")
        refresh_mode = DEFAULT_REFRESH_MODE

    return {
        "ssid": str(ssid) if ssid else "",
        "password": str(password),
        "zone": zone,
        "zone_error": zone_error,
        "offset_seconds": offset_seconds,
        "sync_interval": sync_interval,
        "brew_step_minutes": brew_step_minutes,
        "stages": stages,
        "reset_seconds": reset_seconds,
        "idle_title": _getenv_str("IDLE_TITLE", DEFAULT_IDLE_TITLE),
        "idle_subtitle": _getenv_str("IDLE_SUBTITLE", DEFAULT_IDLE_SUBTITLE),
        "brewed_title": _getenv_str("BREWED_TITLE", DEFAULT_BREWED_TITLE),
        "refresh_mode": refresh_mode,
        "battery_display_percent": _getenv_int(
            "BATTERY_DISPLAY_PERCENT", DEFAULT_BATTERY_DISPLAY_PERCENT, minimum=0, maximum=100
        ),
        "battery_recharge_percent": _getenv_int(
            "BATTERY_RECHARGE_PERCENT", DEFAULT_BATTERY_RECHARGE_PERCENT, minimum=0, maximum=100
        ),
    }


def read_battery_percent():
    try:
        with analogio.AnalogIn(board.BATTERY) as battery:
            # The MagTag divides the battery voltage by two before the ADC.
            volts = battery.value * (3.3 * 2 / 65535)
    except (AttributeError, OSError, RuntimeError, ValueError) as error:
        log("Battery reading unavailable:", error)
        return None
    if not 2.5 <= volts <= 4.4:
        return None
    if volts <= BATTERY_VOLTAGES[0]:
        return 0
    for index in range(1, len(BATTERY_VOLTAGES)):
        upper = BATTERY_VOLTAGES[index]
        if volts <= upper:
            lower = BATTERY_VOLTAGES[index - 1]
            return 10 * (index - 1 + (volts - lower) / (upper - lower))
    return 100


def battery_status(config):
    # Store only what affects the screen, so small changes don't force a redraw.
    percent = read_battery_percent()
    if percent is None:
        return 0
    cutoff = config["battery_display_percent"]
    band = 0
    if percent < cutoff or cutoff == 100:
        band = min(cutoff, max(10, math.ceil(percent / 10) * 10))
    recharge = config["battery_recharge_percent"]
    return band | (BATTERY_RECHARGE_FLAG if percent <= recharge else 0)


def default_state():
    return {
        "synced": False,
        "has_brew": False,
        "display_valid": False,
        "rendered_stage": STAGE_NONE,
        "rendered_battery": 0,
        "brewed_at": 0,
        "last_sync_at": 0,
        "next_sync_at": 0,
        "fast_refresh_count": 0,
        "sync_failures": 0,
    }


def load_state(wake_alarm):
    if wake_alarm is None:
        return default_state()
    raw = bytes(alarm.sleep_memory[:STATE_SIZE])
    if len(raw) < STATE_SIZE:
        return default_state()
    (
        magic, version, flags, rendered_stage, brewed_at, last_sync_at, next_sync_at,
        counters, battery,
    ) = struct.unpack(STATE_FORMAT, raw)
    if magic != STATE_MAGIC or version != STATE_VERSION:
        return default_state()
    return {
        "synced": bool(flags & FLAG_SYNCED),
        "has_brew": bool(flags & FLAG_HAS_BREW),
        "display_valid": bool(flags & FLAG_DISPLAY_VALID),
        "rendered_stage": rendered_stage,
        "rendered_battery": battery,
        "brewed_at": brewed_at,
        "last_sync_at": last_sync_at,
        "next_sync_at": next_sync_at,
        "fast_refresh_count": counters & 0x0F,
        "sync_failures": (counters >> 4) & 0x0F,
    }


def save_state(state):
    flags = 0
    if state["synced"]:
        flags |= FLAG_SYNCED
    if state["has_brew"]:
        flags |= FLAG_HAS_BREW
    if state["display_valid"]:
        flags |= FLAG_DISPLAY_VALID
    counters = ((state["sync_failures"] & 0x0F) << 4) | (state["fast_refresh_count"] & 0x0F)
    packed = struct.pack(
        STATE_FORMAT,
        STATE_MAGIC,
        STATE_VERSION,
        flags,
        state["rendered_stage"] & 0xFF,
        max(0, int(state["brewed_at"])) & 0xFFFFFFFF,
        max(0, int(state["last_sync_at"])) & 0xFFFFFFFF,
        max(0, int(state["next_sync_at"])) & 0xFFFFFFFF,
        counters,
        state["rendered_battery"],
    )
    alarm.sleep_memory[:STATE_SIZE] = packed


def format_time(timestamp, offset_seconds, zone=None):
    if zone is not None and _dt is not None and _tz is not None:
        utc = _dt.fromtimestamp(int(timestamp)).replace(tzinfo=_tz.UTC)
        local = _tz.convert(utc, zone)
        return f"{local.hour:02d}:{local.minute:02d}"
    local = time.localtime(int(timestamp) + offset_seconds)
    return f"{local.tm_hour:02d}:{local.tm_min:02d}"


def brew_stage_for(brewed_at, now, stages, reset_seconds):
    elapsed = max(0, int(now) - int(brewed_at))
    if reset_seconds is not None and elapsed >= reset_seconds:
        return None
    active = STAGE_BLANK
    for index, (start_seconds, _text) in enumerate(stages):
        if elapsed >= start_seconds:
            active = index
        else:
            break
    return active


def stage_text_for(stage, stages):
    if stage < len(stages):
        return stages[stage][1]
    return ""


def next_brew_wake_at(brewed_at, now, stages, reset_seconds):
    elapsed = max(0, int(now) - int(brewed_at))
    next_milestone = None
    for start_seconds, _text in stages:
        if start_seconds > elapsed:
            next_milestone = start_seconds
            break
    if reset_seconds is not None and reset_seconds > elapsed:
        if next_milestone is None or reset_seconds < next_milestone:
            next_milestone = reset_seconds
    if next_milestone is None:
        return None
    return int(brewed_at) + next_milestone


def screen_signature(screen, config):
    has_brew, brewed_at, stage = screen
    if not has_brew:
        return (False, "", "")
    return (
        True,
        format_time(brewed_at, config["offset_seconds"], config.get("zone")),
        stage_text_for(stage, config["stages"]),
    )


def add_label(parent, text, scale, x, y, anchor_x=0.5):
    item = label.Label(
        terminalio.FONT,
        text=text,
        scale=scale,
        color=0x000000,
        anchor_point=(anchor_x, 0.5),
        anchored_position=(x, y),
    )
    parent.append(item)
    return item


def add_button_hint(parent, text, x):
    arrow = displayio.Bitmap(9, 11, 2)
    arrow_palette = displayio.Palette(2)
    arrow_palette.make_transparent(0)
    arrow_palette[1] = 0x000000
    for y in range(6):
        arrow[4, y] = 1
    for inset in range(5):
        arrow[inset, 6 + inset] = 1
        arrow[8 - inset, 6 + inset] = 1
    parent.append(displayio.TileGrid(arrow, pixel_shader=arrow_palette, x=x - 4, y=117))
    add_label(parent, text, 1, x + 9, 119, anchor_x=0)


def build_ui(config, battery=0):
    group = displayio.Group()
    background = displayio.Bitmap(DISPLAY_WIDTH, DISPLAY_HEIGHT, 1)
    palette = displayio.Palette(1)
    palette[0] = 0xFFFFFF
    group.append(displayio.TileGrid(background, pixel_shader=palette))

    center_x = DISPLAY_WIDTH // 2
    message = add_label(group, "", 1, center_x, DISPLAY_HEIGHT // 2)

    idle = displayio.Group()
    if battery & BATTERY_RECHARGE_FLAG:
        add_label(idle, LOW_BATTERY_TITLE, 4, center_x, 40)
    else:
        add_label(idle, config["idle_title"], 6, center_x, 40)
    add_label(idle, config["idle_subtitle"], 1, center_x, 87)
    group.append(idle)

    brewed = displayio.Group()
    add_label(brewed, config["brewed_title"], 2, center_x, 13)
    brew_time = add_label(brewed, "", 6, center_x, 54)
    brew_flavor = add_label(brewed, "", 1, center_x, 99)
    group.append(brewed)

    footer = displayio.Group()
    # Match the button columns in HARDWARE.md.
    add_button_hint(footer, "set", 24)
    add_button_hint(footer, "reset", 243)
    battery_band = battery & 0x7F
    if battery_band:
        add_label(footer, f"battery < {battery_band}%", 1, center_x, 119)
    group.append(footer)

    return {
        "group": group,
        "message": message,
        "idle": idle,
        "brewed": brewed,
        "brew_time": brew_time,
        "brew_flavor": brew_flavor,
        "footer": footer,
    }


def apply_status(ui, text, scale):
    ui["message"].scale = scale
    ui["message"].text = text
    ui["message"].hidden = False
    ui["idle"].hidden = True
    ui["brewed"].hidden = True
    ui["footer"].hidden = True


def apply_screen(ui, screen, config):
    has_brew, brewed_at, stage = screen
    ui["message"].hidden = True
    ui["idle"].hidden = has_brew
    ui["brewed"].hidden = not has_brew
    ui["footer"].hidden = False
    if has_brew:
        ui["brew_time"].text = format_time(brewed_at, config["offset_seconds"], config.get("zone"))
        ui["brew_flavor"].text = stage_text_for(stage, config["stages"])


def _wait_for_display(display, ignore_pin=None):
    buttons = keypad.Keys((board.BUTTON_A, board.BUTTON_D), value_when_pressed=False)
    event = keypad.Event()
    next_pin = None
    saw_release = ignore_pin is None
    try:
        while display.busy:
            while buttons.events.get_into(event):
                pin = board.BUTTON_A if event.key_number == 0 else board.BUTTON_D
                if pin == ignore_pin and not saw_release:
                    if event.released:
                        saw_release = True
                    continue
                if event.pressed:
                    next_pin = pin
            time.sleep(0.05)
    finally:
        buttons.deinit()
    return next_pin


def _refresh_display(ui, mode, use_fast, ignore_pin=None):
    display = board.DISPLAY
    if mode == "fast":
        seq = FAST_MONO_START_SEQUENCE if use_fast else MONO_FULL_START_SEQUENCE
        display.update_refresh_mode(seq, seconds_per_frame=1.0)
    elif mode == "mono":
        display.update_refresh_mode(MONO_FULL_START_SEQUENCE, seconds_per_frame=1.0)

    display.root_group = ui["group"]
    if display.time_to_refresh > 0:
        time.sleep(display.time_to_refresh)
    while display.busy:
        time.sleep(0.05)
    display.refresh()
    return _wait_for_display(display, ignore_pin=ignore_pin)


def render_status(text, scale, config):
    ui = build_ui(config)
    apply_status(ui, text, scale)
    _refresh_display(ui, config["refresh_mode"], use_fast=False)


def render_screen(target_screen, config, battery, use_fast, ignore_pin=None):
    ui = build_ui(config, battery)
    apply_screen(ui, target_screen, config)
    return _refresh_display(ui, config["refresh_mode"], use_fast=use_fast, ignore_pin=ignore_pin)


def _disable_wifi(wifi):
    try:
        if wifi.radio.connected:
            wifi.radio.stop_station()
    except Exception:
        pass
    try:
        if wifi.radio.enabled:
            wifi.radio.enabled = False
    except Exception:
        pass


def sync_clock(ssid, password):
    # Lazy-import Wi-Fi modules so button and freshness-stage wakes never initialize the radio.
    import adafruit_ntp
    import socketpool
    import wifi

    try:
        wifi.radio.enabled = True
        if not wifi.radio.connected:
            wifi.radio.connect(ssid, password, timeout=10)
        ntp = adafruit_ntp.NTP(socketpool.SocketPool(wifi.radio))
        rtc.RTC().datetime = ntp.datetime
    except (OSError, ArithmeticError) as error:
        log("Time sync failed:", error)
        return False
    finally:
        _disable_wifi(wifi)
    log("Time synchronized via NTP")
    return True


def wait_for_buttons_released():
    pins = []
    try:
        for pin in (board.BUTTON_A, board.BUTTON_D):
            dio = digitalio.DigitalInOut(pin)
            dio.switch_to_input(pull=digitalio.Pull.UP)
            pins.append(dio)
        deadline = time.monotonic() + BUTTON_RELEASE_TIMEOUT
        while any(not dio.value for dio in pins) and time.monotonic() < deadline:
            time.sleep(0.02)
    finally:
        for dio in pins:
            dio.deinit()


def sleep_until(sleep_seconds, state):
    save_state(state)
    wait_for_buttons_released()
    sleep_seconds = max(1, int(sleep_seconds))
    log(f"Entering deep sleep for {sleep_seconds}s")
    pin_a = alarm.pin.PinAlarm(pin=board.BUTTON_A, value=False, pull=True)
    pin_d = alarm.pin.PinAlarm(pin=board.BUTTON_D, value=False, pull=True)
    time_alarm = alarm.time.TimeAlarm(monotonic_time=time.monotonic() + sleep_seconds)
    alarm.exit_and_deep_sleep_until_alarms(pin_a, pin_d, time_alarm)


def _backoff_seconds(table, failures):
    index = min(failures, len(table) - 1)
    return table[index]


def run():
    config = load_config()
    if not config["ssid"]:
        log("Set WIFI_SSID and WIFI_PASSWORD in settings.toml.")
        render_status("Set Wi-Fi in settings.toml", 1, config)
        return
    if config.get("zone_error"):
        render_status("Check TZ in settings.toml", 1, config)
        return

    wake_alarm = alarm.wake_alarm
    state = load_state(wake_alarm)
    now = int(time.time())
    log("Wake:", wake_alarm, "synced:", state["synced"], "has_brew:", state["has_brew"])
    prev_screen = (state["has_brew"], state["brewed_at"], state["rendered_stage"])

    if not state["synced"]:
        if sync_clock(config["ssid"], config["password"]):
            now = int(time.time())
            state["synced"] = True
            state["last_sync_at"] = now
            state["next_sync_at"] = now + config["sync_interval"]
            state["sync_failures"] = 0
            if isinstance(wake_alarm, alarm.pin.PinAlarm) and wake_alarm.pin == board.BUTTON_A:
                stage = brew_stage_for(now, now, config["stages"], config["reset_seconds"])
                if stage is None:
                    state["has_brew"] = False
                    state["brewed_at"] = 0
                    target = (False, 0, STAGE_NONE)
                else:
                    state["has_brew"] = True
                    state["brewed_at"] = now
                    target = (True, now, stage)
                ignore_pin = board.BUTTON_A
            else:
                state["has_brew"] = False
                state["brewed_at"] = 0
                target = (False, 0, STAGE_NONE)
                ignore_pin = None
            battery = battery_status(config)
            render_screen(target, config, battery, use_fast=False, ignore_pin=ignore_pin)
            state["display_valid"] = True
            state["rendered_stage"] = target[2]
            state["rendered_battery"] = battery
            state["fast_refresh_count"] = 0
            next_wake_at = state["next_sync_at"]
            if state["has_brew"]:
                next_brew = next_brew_wake_at(
                    state["brewed_at"], now, config["stages"], config["reset_seconds"]
                )
                if next_brew is not None and next_brew < next_wake_at:
                    next_wake_at = next_brew
            sleep_until(max(1, next_wake_at - int(time.time()) + 1), state)
            return

        if state["sync_failures"] == 0 and not state["display_valid"]:
            render_status("Waiting for network time", 2, config)
        backoff = _backoff_seconds(INIT_RETRY_BACKOFF, state["sync_failures"])
        state["sync_failures"] = min(15, state["sync_failures"] + 1)
        state["next_sync_at"] = now + backoff
        sleep_until(backoff, state)
        return

    pending_pin = None
    if isinstance(wake_alarm, alarm.pin.PinAlarm):
        pending_pin = wake_alarm.pin
    elif now >= state["next_sync_at"]:
        if sync_clock(config["ssid"], config["password"]):
            now = int(time.time())
            state["last_sync_at"] = now
            state["next_sync_at"] = now + config["sync_interval"]
            state["sync_failures"] = 0
        else:
            backoff = _backoff_seconds(BG_RETRY_BACKOFF, state["sync_failures"])
            state["sync_failures"] = min(15, state["sync_failures"] + 1)
            state["next_sync_at"] = now + backoff

    battery = battery_status(config)
    while True:
        ignore_pin = pending_pin
        if pending_pin == board.BUTTON_A:
            state["has_brew"] = True
            state["brewed_at"] = now
        elif pending_pin == board.BUTTON_D:
            state["has_brew"] = False
            state["brewed_at"] = 0
        pending_pin = None

        if state["has_brew"]:
            stage = brew_stage_for(state["brewed_at"], now, config["stages"], config["reset_seconds"])
            if stage is None:
                state["has_brew"] = False
                state["brewed_at"] = 0
                target_screen = (False, 0, STAGE_NONE)
            else:
                target_screen = (True, state["brewed_at"], stage)
        else:
            target_screen = (False, 0, STAGE_NONE)

        needs_draw = (
            not state["display_valid"]
            or battery != state["rendered_battery"]
            or screen_signature(target_screen, config) != screen_signature(prev_screen, config)
        )
        if needs_draw:
            use_fast = (
                config["refresh_mode"] == "fast"
                and state["display_valid"]
                and state["fast_refresh_count"] < FULL_REFRESH_EVERY
            )
            log("Drawing:", screen_signature(target_screen, config), "fast:", use_fast)
            follow_up_pin = render_screen(
                target_screen, config, battery, use_fast=use_fast, ignore_pin=ignore_pin
            )
            state["display_valid"] = True
            state["rendered_stage"] = target_screen[2]
            state["rendered_battery"] = battery
            if use_fast:
                state["fast_refresh_count"] += 1
            else:
                state["fast_refresh_count"] = 0
            prev_screen = target_screen
            if follow_up_pin is not None:
                pending_pin = follow_up_pin
                now = int(time.time())
                continue
        else:
            state["rendered_stage"] = target_screen[2]
        break

    now = int(time.time())
    next_wake_at = state["next_sync_at"]
    if state["has_brew"]:
        next_brew = next_brew_wake_at(
            state["brewed_at"], now, config["stages"], config["reset_seconds"]
        )
        if next_brew is not None and next_brew < next_wake_at:
            next_wake_at = next_brew
    sleep_seconds = max(1, next_wake_at - now + 1)
    sleep_until(sleep_seconds, state)


if __name__ == "__main__":
    run()
