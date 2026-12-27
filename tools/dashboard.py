"""Drive the car from a web page, on this computer or on a phone.

    python -m tools.dashboard              the page works only on this computer
    python -m tools.dashboard --phone      also from a phone on the same Wi-Fi
    python -m tools.dashboard --fake       simulated car only, to practice

The page opens by itself in the browser. Ctrl+C here stops the car and ends the program.
"""
from __future__ import annotations

import argparse
import secrets
import signal
import threading
import webbrowser

from src.car.link import load_link_config
from src.web.server import DashboardServer, lan_addresses
from src.web.session import CarSession
from tools.car import LINK_CONFIG


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--phone", action="store_true", help="allow a phone on the same Wi-Fi")
    parser.add_argument("--fake", action="store_true", help="never connect to the real car")
    args = parser.parse_args()
    for name in ("SIGTERM", "SIGBREAK"):  # end like Ctrl+C, so the car is stopped first
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.default_int_handler)

    token = secrets.token_urlsafe(9)
    session = CarSession(only_sim=args.fake)
    try:
        try:
            server = DashboardServer(session, "0.0.0.0" if args.phone else "127.0.0.1",
                                     args.port, token)
        except OSError as problem:
            raise SystemExit(f"Cannot use port {args.port} ({problem}). Is another dashboard "
                             "open? Close it, or add --port 8001.") from None
        with server:
            print_addresses(server.server_port, token, args.phone, args.fake)
            page = own_address(server.server_port, token)
            threading.Thread(target=webbrowser.open, args=(page,), daemon=True).start()
            server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping the car...")
    finally:
        session.close()


def own_address(port: int, token: str) -> str:
    return f"http://127.0.0.1:{port}/?token={token}"


def print_addresses(port: int, token: str, phone: bool, fake: bool) -> None:
    print(f"This computer:  {own_address(port, token)}", flush=True)
    print("The page opens by itself in the browser. Leave this window open: closing it, or Ctrl+C "
          "here, stops the car and closes the site.", flush=True)
    if not phone:
        return
    car_ip = load_link_config(LINK_CONFIG).ip
    car_network = car_ip.rsplit(".", 1)[0] + "."
    addresses = lan_addresses(car_ip)
    for address in addresses:
        network = "phone on the car's Wi-Fi" if address.startswith(car_network) else "phone"
        print(f"{network}:  http://{address}:{port}/?token={token}", flush=True)
    if not fake and not any(a.startswith(car_network) for a in addresses):
        print("This computer is not on the car's Wi-Fi yet. After you join it, there is a new "
              "address for a phone there.", flush=True)
    print("Easier: a button at the top of the page shows a code that the phone can scan.",
          flush=True)
    print("Anyone with this address can drive the car.", flush=True)


if __name__ == "__main__":
    main()
