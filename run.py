"""Menjalankan Sistem Agenda & Sertifikat dengan server produksi Waitress (Windows/Linux).

    python run.py              → http://0.0.0.0:5000 (bisa diakses dari LAN)
    python run.py --port 8080
"""
import argparse
import socket

from waitress import serve

from sima import create_app

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=5000)
    args = ap.parse_args()

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # tidak mengirim paket; hanya memilih antarmuka
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        ip = "127.0.0.1"

    print(f"\n  Sistem Agenda & Sertifikat berjalan")
    print(f"  Komputer ini : http://localhost:{args.port}")
    print(f"  Jaringan LAN : http://{ip}:{args.port}")
    print("  Tekan Ctrl+C untuk berhenti.\n")
    serve(create_app(), host=args.host, port=args.port, threads=8)
