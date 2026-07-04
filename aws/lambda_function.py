import json
import os
import urllib.request
import urllib.error
import ssl
from datetime import datetime, timezone

# URL pública do seu middleware (server.js), normalmente um domínio estático do ngrok.
# Defina a variável de ambiente MIDEA_API_URL na função Lambda, ou troque o padrão abaixo.
NGROK_URL = os.environ.get("MIDEA_API_URL", "https://SEU-DOMINIO.ngrok-free.app")
API_TIMEOUT = 3

SSL_CONTEXT = ssl.create_default_context()

DEFAULT_STATE = {
    "power": "y",
    "mode": "cool",
    "setTemp": 24,
    "factTemp": 25,
    "wind": "auto",
    "swing": "n",
    "lock": ""
}


def iso_utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def log(title, data):
    print(f"\n===== {title} =====")
    try:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    except Exception:
        print(str(data))


def to_celsius(value, scale):
    scale = str(scale or "CELSIUS").upper()
    value = float(value)

    if scale == "FAHRENHEIT":
        return (value - 32.0) * 5.0 / 9.0

    return value


def delta_to_celsius(delta_value, scale):
    scale = str(scale or "CELSIUS").upper()
    delta_value = float(delta_value)

    if scale == "FAHRENHEIT":
        return delta_value * 5.0 / 9.0

    return delta_value


def lambda_handler(event, context):
    log("EVENT", event)

    directive = event.get("directive", {})
    header = directive.get("header", {})
    namespace = header.get("namespace")
    name = header.get("name")

    try:
        if namespace == "Alexa.Discovery" and name == "Discover":
            return handle_discovery(directive)

        if namespace == "Alexa.Authorization" and name == "AcceptGrant":
            return handle_accept_grant(directive)

        if namespace == "Alexa" and name == "ReportState":
            return handle_report_state(directive)

        if namespace == "Alexa.PowerController" and name in ("TurnOn", "TurnOff"):
            return handle_power(directive, turn_on=(name == "TurnOn"))

        if namespace == "Alexa.ThermostatController" and name == "SetTargetTemperature":
            return handle_set_target_temperature(directive)

        if namespace == "Alexa.ThermostatController" and name == "AdjustTargetTemperature":
            return handle_adjust_target_temperature(directive)

        if namespace == "Alexa.ThermostatController" and name == "SetThermostatMode":
            return handle_set_thermostat_mode(directive)

        return error_response(
            directive,
            "INVALID_DIRECTIVE",
            f"Directive not supported: {namespace}/{name}"
        )

    except Exception as e:
        print(f"ERROR: {str(e)}")
        return error_response(
            directive,
            "INTERNAL_ERROR",
            str(e)
        )


def handle_discovery(directive):
    devices = api_get_status()

    endpoints = []
    for dev in devices:
        device_id = f"midea-{str(dev.get('id'))}"
        friendly_name = str(dev.get("name", f"Ar {device_id}")).strip()

        endpoints.append({
            "endpointId": device_id,
            "manufacturerName": "Midea",
            "description": "Midea VRF Air Conditioner",
            "friendlyName": friendly_name,
            "displayCategories": ["THERMOSTAT"],
            "cookie": {},
            "capabilities": [
                {
                    "type": "AlexaInterface",
                    "interface": "Alexa",
                    "version": "3"
                },
                {
                    "type": "AlexaInterface",
                    "interface": "Alexa.PowerController",
                    "version": "3",
                    "properties": {
                        "supported": [{"name": "powerState"}],
                        "retrievable": True,
                        "proactivelyReported": False
                    }
                },
                {
                    "type": "AlexaInterface",
                    "interface": "Alexa.ThermostatController",
                    "version": "3",
                    "properties": {
                        "supported": [
                            {"name": "targetSetpoint"},
                            {"name": "thermostatMode"}
                        ],
                        "retrievable": True,
                        "proactivelyReported": False
                    },
                    "configuration": {
                        "supportedModes": ["OFF", "COOL"]
                    }
                },
                {
                    "type": "AlexaInterface",
                    "interface": "Alexa.TemperatureSensor",
                    "version": "3",
                    "properties": {
                        "supported": [{"name": "temperature"}],
                        "retrievable": True,
                        "proactivelyReported": False
                    }
                }
            ]
        })

    response = {
        "event": {
            "header": {
                "namespace": "Alexa.Discovery",
                "name": "Discover.Response",
                "payloadVersion": "3",
                "messageId": directive["header"]["messageId"] + "-R"
            },
            "payload": {
                "endpoints": endpoints
            }
        }
    }

    log("DISCOVERY_RESPONSE", response)
    return response


def handle_accept_grant(directive):
    response = {
        "event": {
            "header": {
                "namespace": "Alexa.Authorization",
                "name": "AcceptGrant.Response",
                "payloadVersion": "3",
                "messageId": directive["header"]["messageId"] + "-R"
            },
            "payload": {}
        }
    }
    log("ACCEPT_GRANT_RESPONSE", response)
    return response


def handle_report_state(directive):
    endpoint_id_raw = directive["endpoint"]["endpointId"]
    endpoint_id = normalize_endpoint_id(endpoint_id_raw)
    token = get_token(directive)

    devices = api_get_status()
    dev = find_device(devices, endpoint_id)
    if not dev:
        return error_response(directive, "NO_SUCH_ENDPOINT", f"Endpoint {endpoint_id_raw} not found")

    properties = build_properties(dev)

    response = {
        "context": {
            "properties": properties
        },
        "event": {
            "header": {
                "namespace": "Alexa",
                "name": "StateReport",
                "payloadVersion": "3",
                "messageId": directive["header"]["messageId"] + "-R",
                "correlationToken": directive["header"].get("correlationToken")
            },
            "endpoint": {
                "scope": {
                    "type": "BearerToken",
                    "token": token
                },
                "endpointId": str(endpoint_id_raw)
            },
            "payload": {}
        }
    }

    log("STATE_REPORT_RESPONSE", response)
    return response


def handle_power(directive, turn_on):
    endpoint_id_raw = directive["endpoint"]["endpointId"]
    endpoint_id = normalize_endpoint_id(endpoint_id_raw)
    token = get_token(directive)

    body = {
        "power": "y" if turn_on else "n"
    }

    api_post(f"/api/control/{endpoint_id}", body)

    dev = {
        "id": endpoint_id,
        **DEFAULT_STATE,
        "power": "y" if turn_on else "n"
    }

    properties = build_properties(dev)
    return success_response(directive, token, endpoint_id_raw, properties)


def handle_set_target_temperature(directive):
    endpoint_id_raw = directive["endpoint"]["endpointId"]
    endpoint_id = normalize_endpoint_id(endpoint_id_raw)
    token = get_token(directive)

    payload = directive.get("payload", {})
    target = payload.get("targetSetpoint", {})

    incoming_value = target.get("value", 23)
    incoming_scale = target.get("scale", "CELSIUS")

    temp_c = to_celsius(incoming_value, incoming_scale)
    temp_value = clamp(int(round(temp_c)), 16, 30)

    body = {
        "power": "y",
        "mode": "cool",
        "setTemp": temp_value
    }

    api_post(f"/api/control/{endpoint_id}", body)

    dev = {
        "id": endpoint_id,
        **DEFAULT_STATE,
        "power": "y",
        "mode": "cool",
        "setTemp": temp_value
    }

    properties = build_properties(dev)
    return success_response(directive, token, endpoint_id_raw, properties)


def handle_adjust_target_temperature(directive):
    endpoint_id_raw = directive["endpoint"]["endpointId"]
    endpoint_id = normalize_endpoint_id(endpoint_id_raw)
    token = get_token(directive)

    payload = directive.get("payload", {})
    delta = payload.get("targetSetpointDelta", {})

    incoming_delta = delta.get("value", 0)
    incoming_scale = delta.get("scale", "CELSIUS")
    delta_c = delta_to_celsius(incoming_delta, incoming_scale)

    try:
        devices = api_get_status()
        current_dev = find_device(devices, endpoint_id)
        current_setpoint = safe_int(current_dev.get("setTemp"), 23) if current_dev else 23
        fact_temp = safe_float(current_dev.get("factTemp"), 25) if current_dev else 25
    except Exception:
        current_setpoint = 23
        fact_temp = 25

    new_setpoint = clamp(int(round(current_setpoint + delta_c)), 16, 30)

    body = {
        "power": "y",
        "mode": "cool",
        "setTemp": new_setpoint
    }

    api_post(f"/api/control/{endpoint_id}", body)

    dev = {
        "id": endpoint_id,
        **DEFAULT_STATE,
        "power": "y",
        "mode": "cool",
        "setTemp": new_setpoint,
        "factTemp": fact_temp
    }

    properties = build_properties(dev)
    return success_response(directive, token, endpoint_id_raw, properties)


def handle_set_thermostat_mode(directive):
    endpoint_id_raw = directive["endpoint"]["endpointId"]
    endpoint_id = normalize_endpoint_id(endpoint_id_raw)
    token = get_token(directive)

    payload = directive.get("payload", {})
    thermostat_mode = payload.get("thermostatMode", {}).get("value", "COOL").upper()

    if thermostat_mode not in ("OFF", "COOL"):
        return error_response(
            directive,
            "VALUE_OUT_OF_RANGE",
            f"Unsupported thermostat mode: {thermostat_mode}"
        )

    if thermostat_mode == "OFF":
        body = {"power": "n"}
    else:
        body = {
            "power": "y",
            "mode": "cool"
        }

    api_post(f"/api/control/{endpoint_id}", body)

    dev = {
        "id": endpoint_id,
        **DEFAULT_STATE,
        "power": "n" if thermostat_mode == "OFF" else "y",
        "mode": "cool"
    }

    properties = build_properties(dev)
    return success_response(directive, token, endpoint_id_raw, properties)


def success_response(directive, token, endpoint_id, properties):
    response = {
        "context": {
            "properties": properties
        },
        "event": {
            "header": {
                "namespace": "Alexa",
                "name": "Response",
                "payloadVersion": "3",
                "messageId": directive["header"]["messageId"] + "-R",
                "correlationToken": directive["header"].get("correlationToken")
            },
            "endpoint": {
                "scope": {
                    "type": "BearerToken",
                    "token": token
                },
                "endpointId": str(endpoint_id)
            },
            "payload": {}
        }
    }

    log("SUCCESS_RESPONSE", response)
    return response


def error_response(directive, error_type, message):
    header = directive.get("header", {})
    endpoint = directive.get("endpoint")

    event = {
        "header": {
            "namespace": "Alexa",
            "name": "ErrorResponse",
            "payloadVersion": "3",
            "messageId": header.get("messageId", "msg") + "-E"
        },
        "payload": {
            "type": error_type,
            "message": message
        }
    }

    if header.get("correlationToken"):
        event["header"]["correlationToken"] = header["correlationToken"]

    if endpoint and endpoint.get("scope") and endpoint.get("endpointId"):
        event["endpoint"] = {
            "scope": endpoint["scope"],
            "endpointId": endpoint["endpointId"]
        }

    response = {"event": event}
    log("ERROR_RESPONSE", response)
    return response


def build_properties(dev):
    now = iso_utc_now()

    power_raw = dev.get("power", "n")
    if isinstance(power_raw, bool):
        power_on = power_raw
    else:
        power_on = str(power_raw).lower() == "y"

    power_state = "ON" if power_on else "OFF"
    thermostat_mode = "COOL" if power_on else "OFF"

    set_temp = safe_float(dev.get("setTemp"), 24)
    fact_temp = safe_float(dev.get("factTemp"), 25)

    return [
        {
            "namespace": "Alexa.PowerController",
            "name": "powerState",
            "value": power_state,
            "timeOfSample": now,
            "uncertaintyInMilliseconds": 500
        },
        {
            "namespace": "Alexa.ThermostatController",
            "name": "thermostatMode",
            "value": thermostat_mode,
            "timeOfSample": now,
            "uncertaintyInMilliseconds": 500
        },
        {
            "namespace": "Alexa.ThermostatController",
            "name": "targetSetpoint",
            "value": {
                "value": set_temp,
                "scale": "CELSIUS"
            },
            "timeOfSample": now,
            "uncertaintyInMilliseconds": 500
        },
        {
            "namespace": "Alexa.TemperatureSensor",
            "name": "temperature",
            "value": {
                "value": fact_temp,
                "scale": "CELSIUS"
            },
            "timeOfSample": now,
            "uncertaintyInMilliseconds": 500
        }
    ]


def api_get_status():
    url = f"{NGROK_URL}/api/status"
    req = urllib.request.Request(url, method="GET")
    req.add_header("ngrok-skip-browser-warning", "true")
    req.add_header("Accept", "application/json")

    try:
        with urllib.request.urlopen(req, timeout=API_TIMEOUT, context=SSL_CONTEXT) as resp:
            data = resp.read().decode("utf-8")
            parsed = json.loads(data)

            if isinstance(parsed, list):
                return parsed

            if isinstance(parsed, dict):
                if isinstance(parsed.get("devices"), list):
                    return parsed["devices"]

                if isinstance(parsed.get("result"), list):
                    return parsed["result"]

                if isinstance(parsed.get("deviceState"), dict):
                    devices = []
                    for dev_id, state in parsed["deviceState"].items():
                        devices.append({
                            "id": str(dev_id),
                            "name": state.get("name", f"Ar {dev_id}"),
                            "power": "y" if state.get("power") else "n",
                            "mode": state.get("mode", "cool"),
                            "setTemp": state.get("setTemp", 24),
                            "factTemp": state.get("factTemp", 25),
                            "wind": state.get("wind", "auto"),
                            "swing": "y" if state.get("swing") else "n",
                            "lock": state.get("lock", ""),
                            "error": state.get("error", False),
                        })
                    return devices

            raise Exception(f"Unexpected /api/status format: {data[:1000]}")

    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")
        raise Exception(f"GET /api/status HTTP {e.code}: {body[:500]}")
    except Exception as e:
        raise Exception(f"GET /api/status failed: {str(e)}")


def api_post(path, body):
    url = f"{NGROK_URL}{path}"
    payload = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    req.add_header("ngrok-skip-browser-warning", "true")

    try:
        with urllib.request.urlopen(req, timeout=API_TIMEOUT, context=SSL_CONTEXT) as resp:
            data = resp.read().decode("utf-8")
            if not data.strip():
                return {}
            try:
                return json.loads(data)
            except Exception:
                return {"raw": data}
    except urllib.error.HTTPError as e:
        body_text = e.read().decode("utf-8", errors="ignore")
        raise Exception(f"POST {path} HTTP {e.code}: {body_text[:500]}")
    except Exception as e:
        raise Exception(f"POST {path} failed: {str(e)}")


def get_token(directive):
    endpoint = directive.get("endpoint", {})
    scope = endpoint.get("scope", {})
    return scope.get("token", "unknown-token")


def normalize_endpoint_id(endpoint_id):
    endpoint_id = str(endpoint_id)
    if endpoint_id.startswith("midea-"):
        endpoint_id = endpoint_id.replace("midea-", "", 1)
    return endpoint_id


def find_device(devices, endpoint_id):
    endpoint_id = normalize_endpoint_id(endpoint_id)
    for d in devices:
        if str(d.get("id")) == endpoint_id:
            return d
    return None


def clamp(value, min_value, max_value):
    return max(min_value, min(max_value, value))


def safe_int(value, default):
    try:
        return int(round(float(value)))
    except Exception:
        return default


def safe_float(value, default):
    try:
        return float(value)
    except Exception:
        return float(default)