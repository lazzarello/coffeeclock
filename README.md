# Coffeeclock

Coffeeclock shows when you brewed your coffee on the Adafruit MagTag 2025 Edition (SSD1680). It starts with a `PLEASE` prompt and sleeps in ESP32-S2 deep sleep between events. Press the leftmost button (**set**) when you brew to record the time and show it under `BREWED AT` along with a freshness comment. While a brew is active, the MagTag wakes silently (without Wi-Fi) at each configured freshness interval to update the comment and automatically returns to the idle prompt once the brew expires. Press the rightmost button (**reset**) at any time to clear the brew time and return to the prompt. The brew time survives deep sleep and is cleared on a full power cycle or hardware reset.

By default, the footer only shows a battery indicator when the estimated charge is below 20%: `battery < 20%`, or `battery < 10%` at the 10% threshold and below. At 10% or below, the idle prompt also changes to `RECHARGE ME`; active brew screens still show the brew time and freshness. Both thresholds are configurable. Battery readings update on existing wakes, so charging does not add extra wakeups or update the display immediately. If a reading is unavailable, the indicator is hidden.

The clock syncs time from NTP over Wi-Fi at startup and then silently in the background every `SYNC_INTERVAL_HOURS` (default `12` hours) with zero display refresh. Wi-Fi is powered down immediately after each sync, and after the first sync the clock keeps working during Wi-Fi outages. Routine screen updates use SSD1680 fast OTP monochrome refreshes (`board.DISPLAY.update_refresh_mode`) with an automatic full clean monochrome refresh every 10 updates.

## Connect and flash CircuitPython

1. Turn on the MagTag and plug it into your computer with a USB-C data cable. If a `CIRCUITPY` drive appears, back up any files you want to keep. If `boot_out.txt` on that drive reports stable CircuitPython 10 or newer for the MagTag, you can skip to **Load Coffeeclock**.
2. Download the stable MagTag `.uf2` from the [CircuitPython MagTag download page](https://circuitpython.org/board/adafruit_magtag_2.9_grayscale/). Use CircuitPython 10 or newer for the SSD1680 panel.
3. Double-tap **RESET** next to the USB-C port to mount `MAGTAGBOOT`. Check `INFO_UF2.TXT` on that drive for TinyUF2 0.33.0 or newer. If the bootloader is older or `MAGTAGBOOT` never appears, back up `CIRCUITPY` if you can, then follow Adafruit's [TinyUF2 update](https://learn.adafruit.com/adafruit-magtag/update-tinyuf2-bootloader-for-circuitpython-10-4mb-boards-only) and [bootloader repair](https://learn.adafruit.com/adafruit-magtag/factory-reset) instructions. Reinstalling the bootloader erases the board's files.
4. Copy the `.uf2` onto `MAGTAGBOOT`. Wait for the board to restart and mount `CIRCUITPY`. If it doesn't restart on its own, press **RESET** once. See Adafruit's [MagTag firmware installation guide](https://learn.adafruit.com/adafruit-magtag/circuitpython).

## Load Coffeeclock

1. Copy [settings.example.toml](settings.example.toml) to the root of `CIRCUITPY` as `settings.toml`. If you already have a `settings.toml` there, rename `CIRCUITPY_WIFI_SSID` / `CIRCUITPY_WIFI_PASSWORD` to `WIFI_SSID` / `WIFI_PASSWORD` so CircuitPython does not auto-connect Wi-Fi on every deep-sleep wake. Enter your 2.4 GHz Wi-Fi network and password. Keep the file containing your credentials out of Git.
2. Adjust any optional settings in `settings.toml` (once the app is installed, you can change settings and reload without redeploying):
   - `TZ`: IANA time zone (e.g. `"America/Los_Angeles"` for Pacific time with automatic daylight saving changes; example uses `"Etc/UTC"`). If `TZ` is omitted, Coffeeclock uses `UTC_OFFSET_MINUTES` or defaults to UTC.
   - `UTC_OFFSET_MINUTES`: Minutes east of UTC when `TZ` is not set (e.g., `-480` for Pacific standard time, `-420` for Pacific daylight time).
   - `SYNC_INTERVAL_HOURS`: Hours between silent background NTP resyncs (default `12`).
   - `BREW_STEP_MINUTES` and `BREW_RESET_MINUTES`: Default minutes between freshness stages (`20`) and minutes until auto-reset (`80`; `0` disables auto-reset).
   - `BREW_STAGE_1_MINUTES` / `BREW_STAGE_1_TEXT` (and `2`, `3`, ...): Custom freshness messages and minute offsets. Omit `_MINUTES` to space stages by `BREW_STEP_MINUTES`.
   - `IDLE_TITLE`, `IDLE_SUBTITLE`, `BREWED_TITLE`: Optional custom prompt/header labels.
   - `BATTERY_DISPLAY_PERCENT`: Show the battery footer below this estimated percentage (default `20`). Use `100` to show the estimate whenever a reading is available, or `0` to hide it.
   - `BATTERY_RECHARGE_PERCENT`: Show `RECHARGE ME` on the idle screen at or below this estimated percentage (default `10`).
   - `DISPLAY_REFRESH_MODE`: `"fast"` (default, fast SSD1680 OTP monochrome with periodic full clears), `"mono"` (standard full monochrome), or `"standard"` (stock `board.DISPLAY`).
3. From the project directory, install Circup on the computer. With Python 3.10 or newer, you can use a virtual environment. [Circup documentation](https://docs.circuitpython.org/projects/circup/en/stable/)

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install circup
   ```

   In Windows PowerShell, use `py -3 -m venv .venv` and `.\.venv\Scripts\Activate.ps1`, then run the same `pip install` command.

4. Run the deploy script with your `CIRCUITPY` mount path. If needed, back up the existing `code.py` first. The script installs any missing time sync and time zone libraries and replaces `code.py`.

   ```sh
   # Linux example
   python deploy.py "/media/$USER/CIRCUITPY"

   # macOS
   python deploy.py /Volumes/CIRCUITPY
   ```

   On Windows, use `python deploy.py E:\` in PowerShell, substituting the actual drive letter. If your mount path differs, pass the path shown by your file manager.

5. CircuitPython normally reloads after the copy. Once `PLEASE` (or `RECHARGE ME` if the battery is low) appears, press **set** (leftmost button) to verify `BREWED AT HH:MM` and the freshness message appear with minimal flash, watch it step through the configured intervals and auto-reset, and test **reset** (rightmost button). If the display stays on the previous app, safely eject `CIRCUITPY` and press **RESET** once.
6. Unplug USB and run on LiPo battery for true ~250 µA hardware deep sleep (while connected to a computer over USB, CircuitPython uses simulated deep sleep so the drive and serial console remain accessible).

## Check the serial console

If the display says `Waiting for network time`, verify the Wi-Fi settings and that the board can reach NTP servers over UDP port 123 (pressing either button triggers an immediate retry). CircuitPython exposes a USB serial console at 115200 baud. On Linux it commonly appears as `/dev/ttyACM0`, on macOS as `/dev/cu.usbmodem*`, and on Windows as a `COM` port. Open that port with a serial terminal to see sync messages, sleep durations, and errors. [Adafruit's serial console guide](https://learn.adafruit.com/adafruit-magtag/connecting-to-the-serial-console)
