import os
import time

import adafruit_ntp
import board
import displayio
import rtc
import socketpool
import terminalio
import wifi
from adafruit_display_text import label


SYNC_INTERVAL = 60 * 60
RETRY_INTERVAL = 60

display = board.DISPLAY
group = displayio.Group()

background = displayio.Bitmap(display.width, display.height, 1)
palette = displayio.Palette(1)
palette[0] = 0xFFFFFF
group.append(displayio.TileGrid(background, pixel_shader=palette))

message = label.Label(
    terminalio.FONT,
    color=0x000000,
    anchor_point=(0.5, 0.5),
    anchored_position=(display.width // 2, display.height // 2),
)
group.append(message)
display.root_group = group


def show(text, scale):
    message.scale = scale
    message.text = text
    time.sleep(display.time_to_refresh)
    while display.busy:
        time.sleep(0.1)
    display.refresh()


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
        show("Set Wi-Fi in settings.toml", 1)
        return
    offset_seconds = int(os.getenv("UTC_OFFSET_MINUTES", "0")) * 60

    if not sync_clock(ssid, password):
        show("Waiting for network time", 2)
        while True:
            time.sleep(RETRY_INTERVAL)
            if sync_clock(ssid, password):
                break

    next_sync = time.monotonic() + SYNC_INTERVAL
    last_minute = None
    while True:
        now = time.time()
        minute = now // 60
        if minute != last_minute:
            local = time.localtime(now + offset_seconds)
            show(f"{local.tm_hour:02d}:{local.tm_min:02d}", 7)
            last_minute = minute

        if time.monotonic() >= next_sync:
            synced = sync_clock(ssid, password)
            next_sync = time.monotonic() + (SYNC_INTERVAL if synced else RETRY_INTERVAL)
        else:
            time.sleep(max(0, (minute + 1) * 60 - time.time()))


run()
