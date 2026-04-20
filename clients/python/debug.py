"""
Debug-Skript: Prüft Vision-Empfang und zeigt Ball/Roboter-Positionen.
Starte dieses Skript während grSim läuft.

    python clients/python/debug.py
"""

import socket
import struct
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

import ssl_vision_wrapper_pb2

VISION_IP   = "224.5.23.2"
VISION_PORT = 10020

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
sock.bind(("", VISION_PORT))
mreq = struct.pack("4sl", socket.inet_aton(VISION_IP), socket.INADDR_ANY)
sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
sock.settimeout(3.0)

print(f"Warte auf Vision-Pakete von {VISION_IP}:{VISION_PORT} ...")
print("(grSim muss laufen)\n")

try:
    for i in range(10):
        try:
            data, addr = sock.recvfrom(65536)
        except socket.timeout:
            print("TIMEOUT – kein Paket empfangen. Läuft grSim?")
            sys.exit(1)

        wrapper = ssl_vision_wrapper_pb2.SSL_WrapperPacket()
        wrapper.ParseFromString(data)

        if not wrapper.HasField("detection"):
            print(f"Paket {i+1}: nur Geometrie, kein Detection-Frame")
            continue

        frame = wrapper.detection
        print(f"Paket {i+1} | Frame #{frame.frame_number}")

        if frame.balls:
            b = frame.balls[0]
            print(f"  Ball:       x={b.x:.1f}  y={b.y:.1f}")
        else:
            print("  Ball:       nicht sichtbar")

        for r in frame.robots_blue:
            print(f"  Blau  #{r.robot_id}: x={r.x:.1f}  y={r.y:.1f}  orientation={getattr(r, 'orientation', '?')}")
        for r in frame.robots_yellow:
            print(f"  Gelb  #{r.robot_id}: x={r.x:.1f}  y={r.y:.1f}  orientation={getattr(r, 'orientation', '?')}")

        if not frame.robots_blue and not frame.robots_yellow:
            print("  Roboter:    keine sichtbar")

        print()

except KeyboardInterrupt:
    pass
finally:
    sock.close()
    print("Fertig.")
