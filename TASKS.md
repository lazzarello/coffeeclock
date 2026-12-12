# Coffeeclock Tasks

## Low-Power & Low-Flash Redesign

- [x] Capture clarified design preferences in `GEMINI.md`
- [x] Redesign `device/code.py` for ESP32-S2 deep sleep (`alarm.exit_and_deep_sleep_until_alarms`), `alarm.sleep_memory` state persistence, lazy Wi-Fi imports, and non-blocking USB serial logging
- [x] Remove live `now: HH:MM` footer clock and add configurable freshness stages + auto-reset (default: 20-minute stages, 80-minute auto-reset)
- [x] Implement SSD1680 fast OTP monochrome refresh via `board.DISPLAY.update_refresh_mode()` (`0x1A = 0x64`, `0x22 = 0xD7`), periodic full clean every 10 updates (`0x22 = 0xF7`), and `DISPLAY_REFRESH_MODE` (`fast` / `mono` / `standard`)
- [x] Preserve optional IANA `TZ` support via `adafruit_datetime` / `adafruit_dateutil.tz`
- [x] Update `settings.example.toml` (`WIFI_SSID` / `WIFI_PASSWORD`, configurable messages & intervals) and `deploy.py` (`CIRCUITPY_WIFI_SSID` migration tip)
- [x] Update `README.md` and `AGENTS.md` to document new behavior and settings
- [x] Add host-side unit tests in `tests/test_coffeeclock.py` and verify all checks pass
- [x] Verify on MagTag 2025 Edition hardware and set final 20-minute / `fast` defaults
