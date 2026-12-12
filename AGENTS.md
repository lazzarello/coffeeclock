# Coffeeclock

Coffeeclock runs on the Adafruit MagTag 2025 Edition with the SSD1680 e-paper display and CircuitPython 10 or newer. The app in `device/code.py` deep-sleeps between events, syncs the clock silently over Wi-Fi via NTP on a configurable schedule (default every 12 hours), updates a freshness message on configurable intervals after brewing until auto-reset, and uses low-flash SSD1680 monochrome refreshes with periodic full clears.

Use the [front-panel map](HARDWARE.md) to interpret light and button positions, IDs, and their aligned display columns.

## Guide a user through an app update

1. Have the user turn on the MagTag and connect it with a USB-C data cable. Find the mounted `CIRCUITPY` drive and check `boot_out.txt` to confirm it belongs to the MagTag. If only `MAGTAGBOOT` appears or CircuitPython needs installing, follow the firmware setup in [README.md](README.md). Routine app updates use `CIRCUITPY`.
2. From the project root, run `python deploy.py <CIRCUITPY-mount-path>`. Quote paths with spaces. The script replaces `code.py` on the board and uses Circup to install missing libraries. See the README for installing Circup and finding the mount path on each OS.
3. Keep the board's existing `settings.toml` during updates, and ensure Wi-Fi credentials use `WIFI_SSID` / `WIFI_PASSWORD` (not `CIRCUITPY_WIFI_SSID`, which causes CircuitPython 10+ to auto-connect Wi-Fi on every deep-sleep wake). For first-time setup or customizing `TZ`, freshness messages, intervals, or `DISPLAY_REFRESH_MODE`, see `settings.example.toml`. Keep real credentials out of Git.
4. Wait for CircuitPython to auto-reload. If the old app remains on the display, safely eject the drive to flush pending writes and press **RESET** once. Verify that `PLEASE` appears (or `RECHARGE ME` if the battery is low), press **set** to confirm `BREWED AT HH:MM` and the freshness updates, and press **reset** to clear. Unplug USB to enter true battery deep sleep. For startup issues, check the USB serial console at 115200 baud for `Time synchronized via NTP` or an error.
