import os
import time

import adafruit_ntp
import board
import displayio
import keypad
import rtc
import socketpool
import supervisor
import terminalio
import wifi
from adafruit_datetime import datetime
from adafruit_dateutil import tz
from adafruit_display_text import label


SYNC_INTERVAL = 60 * 60
RETRY_INTERVAL = 60
TICKS_PERIOD = 1 << 29

display = board.DISPLAY
group = displayio.Group()

background = displayio.Bitmap(display.width, display.height, 1)
palette = displayio.Palette(1)
palette[0] = 0xFFFFFF
group.append(displayio.TileGrid(background, pixel_shader=palette))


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


center_x = display.width // 2
message = add_label(group, "", 1, center_x, display.height // 2)

begging = displayio.Group()
add_label(begging, "PLEASE", 6, center_x, 40)
add_label(begging, "press left button when you brew", 1, center_x, 87)
group.append(begging)

brewed = displayio.Group()
add_label(brewed, "BREWED AT", 2, center_x, 18)
brew_time = add_label(brewed, "", 7, center_x, 64)
group.append(brewed)

footer = displayio.Group()
# Match the button columns in HARDWARE.md.
add_button_hint(footer, "set", 24)
add_button_hint(footer, "reset", 243)
current_time = add_label(footer, "", 1, center_x, 119)
group.append(footer)

begging.hidden = True
brewed.hidden = True
footer.hidden = True
display.root_group = group


def show_status(text, scale):
    message.scale = scale
    message.text = text
    time.sleep(display.time_to_refresh)
    while display.busy:
        time.sleep(0.1)
    display.refresh()


def format_time(timestamp, zone, offset_seconds):
    if zone is not None:
        utc = datetime.fromtimestamp(timestamp).replace(tzinfo=tz.UTC)
        local = tz.convert(utc, zone)
        return f"{local.hour:02d}:{local.minute:02d}"
    local = time.localtime(timestamp + offset_seconds)
    return f"{local.tm_hour:02d}:{local.tm_min:02d}"


def sync_clock(ssid, password):
    try:
        if not wifi.radio.connected:
            wifi.radio.connect(ssid, password, timeout=10)
        ntp = adafruit_ntp.NTP(socketpool.SocketPool(wifi.radio))
        rtc.RTC().datetime = ntp.datetime
    except (OSError, ArithmeticError) as error:
        print("Time sync failed:", error)
        return False
    print("Time synchronized via NTP")
    return True


def run():
    ssid = os.getenv("CIRCUITPY_WIFI_SSID")
    password = os.getenv("CIRCUITPY_WIFI_PASSWORD") or ""
    if not ssid:
        print("Set CIRCUITPY_WIFI_SSID and CIRCUITPY_WIFI_PASSWORD in settings.toml.")
        show_status("Set Wi-Fi in settings.toml", 1)
        return
    zone_name = os.getenv("TZ")
    zone = tz.gettz(zone_name) if zone_name else None
    if zone_name and zone is None:
        print("Unknown time zone in settings.toml:", zone_name)
        show_status("Check TZ in settings.toml", 1)
        return
    if zone is not None:
        print("Time zone:", zone_name)
    offset_seconds = 0 if zone is not None else int(os.getenv("UTC_OFFSET_MINUTES", "0")) * 60

    if not sync_clock(ssid, password):
        show_status("Waiting for network time", 2)
        while True:
            time.sleep(RETRY_INTERVAL)
            if sync_clock(ssid, password):
                break

    buttons = keypad.Keys((board.BUTTON_A, board.BUTTON_D), value_when_pressed=False)
    event = keypad.Event()
    brewed_at = None
    last_frame = None
    next_sync = time.monotonic() + SYNC_INTERVAL
    while True:
        while buttons.events.get_into(event):
            if not event.pressed:
                continue
            if event.key_number == 0:
                # Preserve the press time if a Wi-Fi sync delayed reading the queue.
                elapsed_ms = (supervisor.ticks_ms() - event.timestamp) % TICKS_PERIOD
                brewed_at = time.time() - elapsed_ms // 1000
            else:
                brewed_at = None

        now = time.time()
        frame = (brewed_at, now // 60)
        if frame != last_frame and not display.busy and display.time_to_refresh <= 0:
            message.hidden = True
            begging.hidden = brewed_at is not None
            brewed.hidden = brewed_at is None
            footer.hidden = False
            if brewed_at is not None:
                brew_time.text = format_time(brewed_at, zone, offset_seconds)
            current_time.text = "now: " + format_time(now, zone, offset_seconds)
            display.refresh()
            last_frame = frame

        if time.monotonic() >= next_sync:
            synced = sync_clock(ssid, password)
            next_sync = time.monotonic() + (SYNC_INTERVAL if synced else RETRY_INTERVAL)
        time.sleep(0.05)


run()
