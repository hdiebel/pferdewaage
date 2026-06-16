import os
import time

import board
import busio
import socketpool
import wifi
import adafruit_pcf8574
import adafruit_ssd1306
import adafruit_tca9548a
from adafruit_httpserver import Request, Response, Server
from cedargrove_nau7802 import NAU7802


MUX_CHANNELS = (0, 1, 2, 3)
DISPLAY_MUX_CHANNEL = 4
PCF8574_MUX_CHANNEL = 5
NAU7802_ADDRESS = 0x2A
DISPLAY_I2C_ADDRESS = int(os.getenv("DISPLAY_I2C_ADDRESS") or "0x3C", 0)
PCF8574_I2C_ADDRESS = int(os.getenv("PCF8574_I2C_ADDRESS") or "0x20", 0)
READ_SAMPLES = 4
READ_TIMEOUT_SECONDS = 0.5
SENSOR_SETTLE_SECONDS = 0.05
WEIGHT_UNIT = os.getenv("WEIGHT_UNIT") or "g"
DISPLAY_REFRESH_SECONDS = 1.0


def require_setting(name):
    value = os.getenv(name)
    if not value or value.startswith("your-"):
        raise RuntimeError(
            "Set {} in settings.toml before starting the web server.".format(name)
        )
    return value


def get_float_setting(name, default_value):
    value = os.getenv(name)
    if not value:
        return default_value
    return float(value)


def calibrate_sensor(sensor, channel_label):
    print("Calibrating sensor {}".format(channel_label))
    sensor.enable(True)
    time.sleep(SENSOR_SETTLE_SECONDS)
    if not sensor.calibrate("INTERNAL"):
        raise RuntimeError("Internal calibration failed for sensor {}".format(channel_label))
    if not sensor.calibrate("OFFSET"):
        raise RuntimeError("Offset calibration failed for sensor {}".format(channel_label))


def read_average_raw(sensor, samples=READ_SAMPLES):
    sample_sum = 0
    sample_count = 0
    started_at = time.monotonic()

    while sample_count < samples:
        if sensor.available():
            sample_sum += sensor.read()
            sample_count += 1
            continue

        if time.monotonic() - started_at > READ_TIMEOUT_SECONDS:
            raise RuntimeError("Timed out waiting for NAU7802 reading")

        time.sleep(0.01)

    return sample_sum / samples


def format_weight(value):
    return "{:.2f} {}".format(value, WEIGHT_UNIT)


def build_html(weights, inputs):
    items = []
    for reading in weights:
        value_text = reading["error"] or format_weight(reading["weight"])
        items.append(
            "<li><strong>Scale {index}</strong>: {value}</li>".format(
                index=reading["index"], value=value_text
            )
        )

    if inputs["error"]:
        input_text = "PCF8574 error: {}".format(inputs["error"])
    else:
        input_text = " ".join(
            [
                "P{}={}".format(state["pin"], 1 if state["value"] else 0)
                for state in inputs["pins"]
            ]
        )

    return "".join(
        [
            "<html><head><title>Pferdewaage</title>",
            '<meta http-equiv="refresh" content="2">',
            "</head><body>",
            "<h1>Pferdewaage</h1>",
            "<p>Measured weights</p>",
            "<ul>",
            "".join(items),
            "</ul>",
            "<p>Inputs: {}</p>".format(input_text),
            '</body></html>',
        ]
    )


def build_display_lines(weights):
    lines = ["Pferdewaage"]
    for reading in weights:
        if reading["error"]:
            line = "S{} ERR".format(reading["index"])
        else:
            line = "S{} {:7.1f}{}".format(
                reading["index"], reading["weight"], WEIGHT_UNIT
            )
        lines.append(line[:21])
    return lines


def update_display(weights):
    if display is None:
        return

    display.fill(0)
    for line_number, line_text in enumerate(build_display_lines(weights)):
        display.text(line_text, 0, line_number * 12, 1)
    display.show()


print("ESP32-DevKitC V4 HTTP server starting")

ssid = require_setting("WIFI_SSID")
password = require_setting("WIFI_PASSWORD")

i2c = busio.I2C(board.IO22, board.IO21)
tca = adafruit_tca9548a.TCA9548A(i2c)
display = None
pcf8574 = None
pcf8574_pins = []

try:
    display = adafruit_ssd1306.SSD1306_I2C(
        128, 64, tca[DISPLAY_MUX_CHANNEL], addr=DISPLAY_I2C_ADDRESS
    )
    display.fill(0)
    display.text("Pferdewaage", 0, 0, 1)
    display.text("Starting...", 0, 16, 1)
    display.show()
    print(
        "Display ready on mux channel {} at address {}".format(
            DISPLAY_MUX_CHANNEL, hex(DISPLAY_I2C_ADDRESS)
        )
    )
except Exception as error:
    print("Display init failed:", error)

try:
    pcf8574 = adafruit_pcf8574.PCF8574(
        tca[PCF8574_MUX_CHANNEL], address=PCF8574_I2C_ADDRESS
    )
    for pin_number in range(8):
        input_pin = pcf8574.get_pin(pin_number)
        input_pin.switch_to_input()
        pcf8574_pins.append(input_pin)
    print(
        "PCF8574 ready on mux channel {} at address {}".format(
            PCF8574_MUX_CHANNEL, hex(PCF8574_I2C_ADDRESS)
        )
    )
except Exception as error:
    print("PCF8574 init failed:", error)

sensors = []

for sensor_index, mux_channel in enumerate(MUX_CHANNELS, start=1):
    sensor = NAU7802(tca[mux_channel], address=NAU7802_ADDRESS, active_channels=1)
    sensor.channel = 1
    calibrate_sensor(sensor, sensor_index)

    zero_offset = get_float_setting("NAU7802_{}_ZERO_OFFSET".format(sensor_index), 0.0)
    if zero_offset == 0.0:
        zero_offset = read_average_raw(sensor)

    scale = get_float_setting("NAU7802_{}_SCALE".format(sensor_index), 1.0)
    sensors.append(
        {
            "index": sensor_index,
            "mux_channel": mux_channel,
            "device": sensor,
            "zero_offset": zero_offset,
            "scale": scale,
        }
    )
    print(
        "Scale {} on mux channel {} ready with zero offset {} and scale {}".format(
            sensor_index, mux_channel, zero_offset, scale
        )
    )


def read_weights():
    readings = []

    for sensor_info in sensors:
        try:
            raw_value = read_average_raw(sensor_info["device"])
            weight = (raw_value - sensor_info["zero_offset"]) / sensor_info["scale"]
            readings.append(
                {
                    "index": sensor_info["index"],
                    "mux_channel": sensor_info["mux_channel"],
                    "raw": raw_value,
                    "weight": weight,
                    "unit": WEIGHT_UNIT,
                    "error": None,
                }
            )
        except Exception as error:
            readings.append(
                {
                    "index": sensor_info["index"],
                    "mux_channel": sensor_info["mux_channel"],
                    "raw": None,
                    "weight": None,
                    "unit": WEIGHT_UNIT,
                    "error": str(error),
                }
            )

    return readings


def read_inputs():
    if pcf8574 is None:
        return {"error": "pcf8574_not_available", "pins": [], "gpio": None}

    try:
        states = []
        for pin_number, input_pin in enumerate(pcf8574_pins):
            states.append({"pin": pin_number, "value": bool(input_pin.value)})
        return {
            "error": None,
            "pins": states,
            "gpio": pcf8574.read_gpio(),
        }
    except Exception as error:
        return {"error": str(error), "pins": [], "gpio": None}


def tare_scales():
    tare_results = []

    for sensor_info in sensors:
        raw_value = read_average_raw(sensor_info["device"])
        sensor_info["zero_offset"] = raw_value
        tare_results.append(
            {
                "index": sensor_info["index"],
                "mux_channel": sensor_info["mux_channel"],
                "zero_offset": raw_value,
            }
        )

    return tare_results

print("Connecting to Wi-Fi: {}".format(ssid))
wifi.radio.connect(ssid, password)

ip_address = str(wifi.radio.ipv4_address)
pool = socketpool.SocketPool(wifi.radio)
server = Server(pool, debug=True)


@server.route("/")
def index(request: Request):
    weights = read_weights()
    update_display(weights)
    return Response(request, build_html(weights, read_inputs()), content_type="text/html")


@server.route("/api/weights")
def weights_api(request: Request):
    weights = read_weights()
    update_display(weights)
    lines = []
    for reading in weights:
        if reading["error"]:
            line = "scale={index},mux_channel={mux_channel},error={error}".format(**reading)
        else:
            line = (
                "scale={index},mux_channel={mux_channel},raw={raw:.2f},weight={weight:.2f},unit={unit}"
            ).format(**reading)
        lines.append(line)
    return Response(request, "\n".join(lines) + "\n", content_type="text/plain")


@server.route("/api/inputs")
def inputs_api(request: Request):
    inputs = read_inputs()
    if inputs["error"]:
        return Response(
            request,
            "pcf8574_error={}\n".format(inputs["error"]),
            content_type="text/plain",
        )

    pin_values = " ".join(
        [
            "p{pin}={value}".format(pin=state["pin"], value=1 if state["value"] else 0)
            for state in inputs["pins"]
        ]
    )
    body = "gpio=0x{:02X}\n{}\n".format(inputs["gpio"], pin_values)
    return Response(request, body, content_type="text/plain")


@server.route("/api/tare")
def tare_api(request: Request):
    try:
        lines = []
        for result in tare_scales():
            lines.append(
                "scale={index},mux_channel={mux_channel},zero_offset={zero_offset:.2f}".format(
                    **result
                )
            )
        update_display(read_weights())
        return Response(request, "\n".join(lines) + "\n", content_type="text/plain")
    except Exception as error:
        return Response(request, "tare_failed={}\n".format(error), content_type="text/plain")


server.start(ip_address)
print("HTTP server is listening on http://{}/".format(ip_address))
last_display_refresh = 0.0

while True:
    try:
        server.poll()
        now = time.monotonic()
        if now - last_display_refresh >= DISPLAY_REFRESH_SECONDS:
            update_display(read_weights())
            last_display_refresh = now
    except Exception as error:
        print("Server error:", error)
        time.sleep(0.5)