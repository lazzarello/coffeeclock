# Coffeeclock

Coffeeclock shows when you brewed your coffee on the Adafruit MagTag 2025 Edition (SSD1680). It starts with a `PLEASE` prompt. Press the leftmost button (**set**) when you brew to record the time and show it under `BREWED AT`. Press the rightmost button (**reset**) to clear the brew time and return to the prompt. Both screens show the current time in the footer in 24-hour `HH:MM`. The brew time is cleared when the device restarts.

The clock gets the time from NTP over Wi-Fi at startup and resynchronizes about once an hour. After the first successful sync, it keeps running during Wi-Fi outages. The e-paper display refreshes at minute changes and shows button presses as soon as the panel is ready.

## Connect and flash CircuitPython

1. Turn on the MagTag and plug it into your computer with a USB-C data cable. If a `CIRCUITPY` drive appears, back up any files you want to keep. If `boot_out.txt` on that drive reports stable CircuitPython 10 or newer for the MagTag, you can skip to **Load Coffeeclock**.
2. Download the stable MagTag `.uf2` from the [CircuitPython MagTag download page](https://circuitpython.org/board/adafruit_magtag_2.9_grayscale/). Use CircuitPython 10 or newer for the SSD1680 panel.
3. Double-tap **RESET** next to the USB-C port to mount `MAGTAGBOOT`. Check `INFO_UF2.TXT` on that drive for TinyUF2 0.33.0 or newer. If the bootloader is older or `MAGTAGBOOT` never appears, back up `CIRCUITPY` if you can, then follow Adafruit's [TinyUF2 update](https://learn.adafruit.com/adafruit-magtag/update-tinyuf2-bootloader-for-circuitpython-10-4mb-boards-only) and [bootloader repair](https://learn.adafruit.com/adafruit-magtag/factory-reset) instructions. Reinstalling the bootloader erases the board's files.
4. Copy the `.uf2` onto `MAGTAGBOOT`. Wait for the board to restart and mount `CIRCUITPY`. If it doesn't restart on its own, press **RESET** once. See Adafruit's [MagTag firmware installation guide](https://learn.adafruit.com/adafruit-magtag/circuitpython).

## Load Coffeeclock

1. Copy [settings.example.toml](settings.example.toml) to the root of `CIRCUITPY` as `settings.toml`. If you already have a settings file there, add or edit the relevant keys. Enter your 2.4 GHz Wi-Fi network and password. Keep the file containing your credentials out of Git.
2. Set `TZ` in `settings.toml` to your IANA time zone, for example `TZ = "America/Los_Angeles"` for Pacific time with automatic daylight saving changes. The example file uses `Etc/UTC`. If `TZ` is omitted, Coffeeclock uses the existing `UTC_OFFSET_MINUTES` setting or defaults to UTC. Once the app is installed, you can change `TZ` and reload without redeploying.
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

5. CircuitPython normally reloads after the copy. Once the time appears, watch it roll over at the next minute. If the display stays on the previous app, safely eject `CIRCUITPY` and press **RESET** once. The clock can run from USB power after setup.

## Check the serial console

If the display says `Waiting for network time`, verify the Wi-Fi settings and that the board can reach NTP servers over UDP port 123. CircuitPython exposes a USB serial console at 115200 baud. On Linux it commonly appears as `/dev/ttyACM0`, on macOS as `/dev/cu.usbmodem*`, and on Windows as a `COM` port. Open that port with a serial terminal to see sync messages and errors. [Adafruit's serial console guide](https://learn.adafruit.com/adafruit-magtag/connecting-to-the-serial-console)
