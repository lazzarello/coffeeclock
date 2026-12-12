# Coffeeclock Project Preferences

## Hardware & Runtime
- Target board: Adafruit MagTag 2025 Edition (ESP32-S2 + SSD1680 2.9" 296×128 e-paper) running CircuitPython 10+.
- Keep the on-device app self-contained in `device/code.py` so `deploy.py` continues to deploy a single file plus `adafruit_ntp`.

## Clarified Product & UX Decisions
- **No live footer clock:** Remove `now: HH:MM` from the footer so the display never refreshes while idle on the prompt screen.
- **Silent infrequent Wi-Fi / NTP sync:** Use ESP32-S2 deep sleep (`alarm.exit_and_deep_sleep_until_alarms`) between events and sync NTP silently in the background every 12 hours by default (`SYNC_INTERVAL_HOURS`), with zero display refresh on background syncs. Lazy-import `wifi`, `socketpool`, and `adafruit_ntp` inside `sync_clock()` so button and freshness-stage wakes never initialize the Wi-Fi radio (importing `wifi` at module scope on CircuitPython 11 enables the radio and tearing it down stalls ~21s).
- **Prevent CircuitPython boot Wi-Fi auto-connect:** Prefer `WIFI_SSID` / `WIFI_PASSWORD` in `settings.toml` (not `CIRCUITPY_WIFI_SSID`, which causes CircuitPython 10 to auto-connect on every deep-sleep wake), while keeping a backwards-compatible fallback with a warning.
- **Freshness stages & auto-reset:** After pressing **set**, wake silently (no Wi-Fi) at stage milestones to show playful coffee-snob freshness commentary beneath `BREWED AT HH:MM`, then auto-reset back to the idle prompt (default: 20-minute stages at `0` / `20` / `40` / `60` min, 80-minute auto-reset).
- **All messages & timings configurable in `settings.toml`:** Use flat CircuitPython-native keys (`SYNC_INTERVAL_HOURS`, `BREW_STEP_MINUTES`, `BREW_RESET_MINUTES`, `BREW_STAGE_<N>_MINUTES`, `BREW_STAGE_<N>_TEXT`, `IDLE_TITLE`, `IDLE_SUBTITLE`, `BREWED_TITLE`, `DISPLAY_REFRESH_MODE`).
- **Low-flash SSD1680 refreshes:** Use `board.DISPLAY.update_refresh_mode()` directly (never `displayio.release_displays()`, since CircuitPython 11's MagTag `board.DISPLAY` auto-detects `colstart=0` vs `8` and retains the inline SPI bus). Default `DISPLAY_REFRESH_MODE = "fast"` uses SSD1680 factory OTP fast monochrome (`0x1A = 0x64`, `0x22 = 0xD7`) with automatic full monochrome clean refresh (`0x22 = 0xF7`) every 10 updates; also supports `"mono"` and `"standard"`.
- **Optional IANA time zone (`TZ`):** Support `TZ` in `settings.toml` via `adafruit_datetime` / `adafruit_dateutil.tz` when installed on the board, falling back to `UTC_OFFSET_MINUTES`.
- **Non-blocking USB serial logging:** Guard `print()` with `supervisor.runtime.serial_connected` so wakes never stall on a full USB CDC buffer when plugged into USB without an open serial terminal.

## Code Style
- Concise, idiomatic CircuitPython matching existing `device/code.py` and `deploy.py` style (4-space indentation, double quotes, short focused helpers, no external display libraries beyond built-ins and `adafruit_display_text` / `adafruit_ntp`).
