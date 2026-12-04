# ESP32 bench test — Monday

The laptop runs YOLO and sends UDP alerts. The ESP32 only receives alerts and drives the L298N motors. Keep the buoy out of the water for this first test.

## Before powering motors

1. Check the wiring against `esp32_rescue_buoy.ino`: left EN/IN1/IN2 = GPIO 25/26/27; right EN/IN1/IN2 = GPIO 33/18/19; buzzer = GPIO 23; alert LED = GPIO 2. If GPIO 25/33 drive L298N enable pins, remove the ENA/ENB jumpers.
2. Verify motor polarity and supply wiring. Keep wheels or propellers raised, use a current-limited supply where available, and keep a physical power disconnect within reach. The code has no physical emergency-stop input.
3. Put the Wi-Fi SSID and password into the sketch on the test laptop only; do not commit credentials. Compile with ArduinoJson 7.x and flash the ESP32. This sketch has not yet been compiled or tested on a real board.
4. Open Serial Monitor at 115200 baud. Record the IP printed after Wi-Fi connects. The laptop and ESP32 must be on the same local Wi-Fi network.

## Check the link and motor response

1. Set the ESP32 address on the laptop:

   ```powershell
   $env:AQUAGUARD_ESP32_IP = "192.168.1.50"
   $env:AQUAGUARD_ESP32_PORT = "5005"
   ```

2. With the motors still raised, run the labeled replay. It emits several alerts, so expect the firmware to actuate the motors during this 40-second test:

   ```powershell
   .\.venv\Scripts\python.exe main.py --source samples\labeled_drowning_event.mp4 --no-window --no-save
   ```

3. Confirm Serial Monitor shows `DROWNING` and `SUBMERGED` with normalized coordinates and confidence. The measured event packets had confidence 0.319–0.361; firmware accepts values from 0.30.
4. Check direction on the raised bench: targets left of center should turn left, right of center should turn right, and near-center targets should drive forward. Stop the test and disconnect motor power if a direction is reversed or any output remains on unexpectedly.
5. Stop sending packets and confirm the firmware stops motors and alarms within 2.5 seconds. Also verify it stops when Wi-Fi disconnects.
6. Run the safe sample and confirm it completes without an alert packet:

   ```powershell
   .\.venv\Scripts\python.exe main.py --source samples\pool_demo.mp4 --no-window --no-save
   ```

The local `tools\test_udp_telemetry.py` test verifies the PC JSON sender and listener contract only; it does not send to or validate an ESP32.

## Remaining navigation work

The current sketch steers using `x_norm`; it does not use `y_norm`, estimate buoy position, or know the buoy's heading. This bench test can verify message reception and basic left/right/forward motor response, but it cannot demonstrate autonomous two-dimensional navigation to a person. That needs a buoy-position/heading estimate and a controller that uses both target and buoy positions.
