# Coffeeclock

Coffeeclock runs on the Adafruit MagTag 2025 Edition with the SSD1680 e-paper display and CircuitPython 10 or newer. The app in `device/code.py` syncs the clock over Wi-Fi using NTP and displays the time in 24-hour format, refreshing at each minute change.

Use the [front-panel map](HARDWARE.md) to interpret light and button positions, IDs, and their aligned display columns.

## Guide a user through an app update

1. Have the user turn on the MagTag and connect it with a USB-C data cable. Find the mounted `CIRCUITPY` drive and check `boot_out.txt` to confirm it belongs to the MagTag. If only `MAGTAGBOOT` appears or CircuitPython needs installing, follow the firmware setup in [README.md](README.md). Routine app updates use `CIRCUITPY`.
2. From the project root, run `python deploy.py <CIRCUITPY-mount-path>`. Quote paths with spaces. The script replaces `code.py` on the board and uses Circup to install `adafruit_ntp` if missing. See the README for installing Circup and finding the mount path on each OS.
3. Keep the board's existing `settings.toml` during updates. For first-time setup, use `settings.example.toml` and enter the 2.4 GHz Wi-Fi settings on the device. Keep real credentials out of Git.
4. Wait for CircuitPython to auto-reload. If the old app remains on the display, safely eject the drive to flush pending writes and press **RESET** once. Verify that the clock shows the expected time and changes at the next minute. For startup issues, check the USB serial console at 115200 baud for `Time synchronized via NTP` or an error.
