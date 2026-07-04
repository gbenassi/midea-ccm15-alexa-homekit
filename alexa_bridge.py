#!/usr/bin/env python3
"""
alexa_bridge.py — Ponte entre Amazon Alexa e a API Midea VRF
Implementa o protocolo Belkin WeMo completo, testado com Echo.

Uso:
    python3 alexa_bridge.py

Requer:
    pip3 install requests

Mantém o server.js rodando (pm2) e só faz a descoberta/controle via Alexa.
"""

import socket
import struct
import threading
import time
import json
import urllib.request
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from email.utils import formatdate

# ─── Configuração ─────────────────────────────────────────────────────────────

def _detect_local_ip():
    """Descobre o IP da LAN desta máquina (pra Alexa achar os dispositivos WeMo).
    Pode ser fixado via variável de ambiente LOCAL_IP."""
    import os
    if os.environ.get("LOCAL_IP"):
        return os.environ["LOCAL_IP"]
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))   # não envia nada; só resolve a interface de saída
        return s.getsockname()[0]
    finally:
        s.close()

LOCAL_IP   = _detect_local_ip()
API_BASE   = "http://localhost:3000/api"
PORT_BASE  = 11901   # portas diferentes do server.js para não conflitar

def _fetch_devices(retries=30, delay=2):
    """Busca as zonas no middleware (server.js -> /api/status) e monta a lista
    WeMo: cada zona vira uma "tomada" que a Alexa liga/desliga. Faz retry porque
    o middleware pode ainda estar subindo (ex.: logo após o boot)."""
    url = f"{API_BASE}/status"
    for _ in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                data = json.loads(r.read())
            state = data.get("deviceState") or {}
            if state:
                devs = []
                for i, (dev_id, s) in enumerate(
                        sorted(state.items(), key=lambda kv: int(kv[0]))):
                    name = (s.get("name") or dev_id).strip()
                    devs.append({"name": name, "id": str(dev_id), "port": PORT_BASE + i})
                return devs
        except Exception as e:
            print(f"[init] middleware ainda não respondeu ({e}); tentando de novo…")
        time.sleep(delay)
    raise SystemExit("[init] middleware (server.js:3000) indisponível — abortando.")

DEVICES = _fetch_devices()

# ─── Controle via API REST ────────────────────────────────────────────────────

def control_device(device_id, power):
    url = f"{API_BASE}/control/{device_id}"
    data = json.dumps({"power": power}).encode()
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            result = json.loads(resp.read())
            return result.get("ok", False)
    except Exception as e:
        print(f"[API] Erro ao controlar {device_id}: {e}")
        return False

# ─── Servidor HTTP por dispositivo (WeMo) ────────────────────────────────────

def setup_xml(device):
    return f"""<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0">
  <specVersion><major>1</major><minor>0</minor></specVersion>
  <URLBase>http://{LOCAL_IP}:{device['port']}</URLBase>
  <device>
    <deviceType>urn:schemas-upnp-org:device:Basic:1</deviceType>
    <friendlyName>{device['name']}</friendlyName>
    <manufacturer>Belkin International Inc.</manufacturer>
    <manufacturerURL>http://www.belkin.com</manufacturerURL>
    <modelDescription>Belkin Plugin Socket 1.0</modelDescription>
    <modelName>Socket</modelName>
    <modelNumber>3.1415</modelNumber>
    <modelURL>http://www.belkin.com/Belkin_setups/belkin_setup.asp</modelURL>
    <serialNumber>221517K0101769</serialNumber>
    <UDN>uuid:Socket-1_0-midea-{device['name'].replace(' ', '-')}</UDN>
    <serviceList>
      <service>
        <serviceType>urn:Belkin:service:basicevent:1</serviceType>
        <serviceId>urn:Belkin:serviceId:basicevent1</serviceId>
        <controlURL>/upnp/control/basicevent1</controlURL>
        <eventSubURL>/upnp/event/basicevent1</eventSubURL>
        <SCPDURL>/eventservice.xml</SCPDURL>
      </service>
    </serviceList>
  </device>
</root>"""

def soap_response(state):
    return f"""<?xml version="1.0" encoding="utf-8"?>
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">
  <s:Body>
    <u:SetBinaryStateResponse xmlns:u="urn:Belkin:service:basicevent:1">
      <BinaryState>{state}</BinaryState>
    </u:SetBinaryStateResponse>
  </s:Body>
</s:Envelope>"""

def get_state_response(state):
    return f"""<?xml version="1.0" encoding="utf-8"?>
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">
  <s:Body>
    <u:GetBinaryStateResponse xmlns:u="urn:Belkin:service:basicevent:1">
      <BinaryState>{state}</BinaryState>
    </u:GetBinaryStateResponse>
  </s:Body>
</s:Envelope>"""

class WeMoHandler(BaseHTTPRequestHandler):
    device = None

    def log_message(self, fmt, *args):
        pass  # silenciar logs HTTP verbosos

    def do_GET(self):
        if self.path == "/setup.xml":
            xml = setup_xml(self.device).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/xml")
            self.send_header("Content-Length", len(xml))
            self.end_headers()
            self.wfile.write(xml)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body   = self.rfile.read(length).decode("utf-8", errors="ignore")

        if "SetBinaryState" in body:
            is_on = "<BinaryState>1</BinaryState>" in body
            power = "y" if is_on else "n"
            state = 1   if is_on else 0

            print(f"[Alexa] {self.device['name']} → {'LIGAR' if is_on else 'DESLIGAR'}")
            control_device(self.device["id"], power)

            resp = soap_response(state).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/xml")
            self.send_header("Content-Length", len(resp))
            self.end_headers()
            self.wfile.write(resp)

        elif "GetBinaryState" in body:
            resp = get_state_response(0).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/xml")
            self.send_header("Content-Length", len(resp))
            self.end_headers()
            self.wfile.write(resp)
        else:
            self.send_response(200)
            self.end_headers()

def start_device_server(device):
    handler = type(
        f"Handler_{device['name']}",
        (WeMoHandler,),
        {"device": device}
    )
    server = HTTPServer(("0.0.0.0", device["port"]), handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    print(f"[WeMo] '{device['name']}' porta {device['port']}")

# ─── SSDP ─────────────────────────────────────────────────────────────────────

SSDP_ADDR = "239.255.255.250"
SSDP_PORT = 1900

def ssdp_response(device):
    uuid = f"uuid:Socket-1_0-midea-{device['name'].replace(' ', '-')}"
    return "\r\n".join([
        "HTTP/1.1 200 OK",
        "CACHE-CONTROL: max-age=86400",
        f"DATE: {formatdate(usegmt=True)}",
        "EXT:",
        f"LOCATION: http://{LOCAL_IP}:{device['port']}/setup.xml",
        'OPT: "http://schemas.upnp.org/upnp/1/0/"; ns=01',
        "ST: urn:Belkin:device:**",
        f"USN: {uuid}::urn:Belkin:device:**",
        "X-User-Agent: redsonic",
        "", ""
    ])

def notify_alive(sock, device):
    uuid = f"uuid:Socket-1_0-midea-{device['name'].replace(' ', '-')}"
    msg = "\r\n".join([
        "NOTIFY * HTTP/1.1",
        f"HOST: {SSDP_ADDR}:{SSDP_PORT}",
        "CACHE-CONTROL: max-age=86400",
        f"LOCATION: http://{LOCAL_IP}:{device['port']}/setup.xml",
        "NT: urn:Belkin:device:**",
        "NTS: ssdp:alive",
        f"USN: {uuid}::urn:Belkin:device:**",
        "X-User-Agent: redsonic",
        "", ""
    ]).encode()
    sock.sendto(msg, (SSDP_ADDR, SSDP_PORT))

def start_ssdp():
    # Socket para receber M-SEARCH
    recv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    recv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        recv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    except AttributeError:
        pass
    recv.bind(("0.0.0.0", SSDP_PORT))

    # Entrar no grupo multicast
    mreq = struct.pack("4s4s",
        socket.inet_aton(SSDP_ADDR),
        socket.inet_aton(LOCAL_IP)
    )
    try:
        recv.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    except Exception as e:
        print(f"[SSDP] Aviso multicast: {e}")

    # Socket para enviar NOTIFY
    send = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    send.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 4)
    send.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
        socket.inet_aton(LOCAL_IP))

    print(f"[SSDP] Ouvindo em {SSDP_ADDR}:{SSDP_PORT}")

    # Thread de NOTIFY periódico
    def notify_loop():
        time.sleep(2)
        while True:
            for dev in DEVICES:
                notify_alive(send, dev)
                time.sleep(0.05)
            print(f"[SSDP] NOTIFY enviado ({len(DEVICES)} dispositivos)")
            time.sleep(30)

    threading.Thread(target=notify_loop, daemon=True).start()

    # Loop principal — responder M-SEARCH
    while True:
        try:
            data, addr = recv.recvfrom(1024)
            msg = data.decode("utf-8", errors="ignore")
            if "M-SEARCH" in msg:
                print(f"[SSDP] M-SEARCH de {addr[0]}:{addr[1]}")
                for i, dev in enumerate(DEVICES):
                    resp = ssdp_response(dev).encode()
                    time.sleep(i * 0.05)
                    recv.sendto(resp, addr)
        except Exception as e:
            print(f"[SSDP] Erro: {e}")

# ─── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 50)
    print(" Midea VRF — Alexa Bridge (Python)")
    print("=" * 50)
    print(f" IP local  : {LOCAL_IP}")
    print(f" API Midea : {API_BASE}")
    print(f" Devices   : {len(DEVICES)}")
    print("=" * 50)

    # Iniciar servidor HTTP para cada dispositivo
    for device in DEVICES:
        start_device_server(device)

    print("\n Diga à Alexa: 'Alexa, discover devices'\n")

    # Iniciar SSDP (bloqueia aqui)
    start_ssdp()
