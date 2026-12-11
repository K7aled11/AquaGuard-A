# AquaGuard ESP32 pump controller

## Network

1. Open the sketch folder `firmware/esp32_rescue_buoy` in Arduino IDE. Copy its `secrets.h.example` to `secrets.h` in that same folder and set the event hotspot SSID/password. `secrets.h` is Git-ignored.
2. Put the laptop and ESP32-CAM on the same 2.4 GHz Wi-Fi/hotspot. The firmware prints the ESP32 IP, subnet mask, gateway, and UDP port 5005 to Serial Monitor at 115200 baud.
3. The laptop sends to `255.255.255.255:5005` by default and waits asynchronously for an ACK. No ESP32 IP needs to be entered when changing hotspots. Windows Firewall must allow the Python app's private-network UDP traffic. If that hotspot filters broadcast, set `AQUAGUARD_ESP32_IP` to the hotspot's directed broadcast address for that session.
4. The video overlay reports UDP ready, waiting for ACK, acknowledged device IP, or send/receive error. A UDP `sendto()` alone is not proof of delivery; an `ACK` is sent by the ESP32 after parsing and applying a command.

## L298N and pump outputs

The code supports two unidirectional pumps. Remove the L298N ENA/ENB jumpers; wire ENA to GPIO13 and ENB to GPIO14. Fix IN1 and IN3 to 3.3 V and IN2 and IN4 to GND, so both channels can only energize forward. GPIO13/14 are microSD signals, so do not use the SD slot. They are not the AI Thinker camera signals or boot-strapping pins. GPIO4 is reserved for the board flash LED. GPIO16 is left alone because the module uses it for PSRAM. The camera sensor is not initialized by this firmware.

Use the L298N motor supply input for the separate 12 V pump supply and join the supply/driver/ESP32 grounds. Never power pumps from ESP32 GPIO. Check the module and pump current/voltage before connection; do not leave the ENA/ENB jumpers installed when controlled from GPIO. The firmware has no reverse routine, stops both enables on Wi-Fi loss/packet timeout, and limits `TEST` commands to 0.9 seconds.

Differential mapping: forward = both pumps; left turn = right pump only; right turn = left pump only; stop = both off. The flash LED blinks only while confirmed drowning packets are being received. The test commands actuate the pumps briefly, so secure the buoy and keep the pumps clear of people before using `--activate`.

## Test

Close `main.py` before the pump test so model alerts do not arrive at the same time. Preview without actuation:

```powershell
python test_esp32_udp.py
```

Run the acknowledged short pump check:

```powershell
python test_esp32_udp.py --activate
```

Type `RUN` when prompted. For the laptop app, start `main.py` normally; broadcast is the default, while `AQUAGUARD_ESP32_IP` remains available as a per-session unicast override.

Board pin references: [AI Thinker ESP32-CAM schematic](https://docs.ai-thinker.com/_media/esp32/docs/esp32_cam_sch.pdf), [Espressif AI-Thinker camera pin map](https://github.com/espressif/arduino-esp32/blob/master/libraries/ESP32/examples/Camera/CameraWebServer/camera_pins.h).
