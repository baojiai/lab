"""Local HTTP entry point for the Windows portable distribution."""

import os

import msvcrt

from contextlib import ExitStack

from ipaddress import IPv4Address, IPv4Network

from pathlib import Path

import socket

import subprocess

import sys

import webbrowser



import uvicorn





def lan_address():

    # A VPN/TUN adapter (for example Clash's "Meta Tunnel") can own the default

    # route with a fake-IP such as 198.18.0.1; a phone cannot reach that address.

    # Prefer a real Wi-Fi/Ethernet adapter, then fall back to the route address.

    try:

        script = (

            "Get-NetAdapter | Where-Object { $_.Status -eq 'Up' -and $_.InterfaceDescription -notmatch "

            "'VMware|Virtual|Tunnel|Loopback|Bluetooth|WAN Miniport|TAP|Meta' } | "

            "Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | "

            "Where-Object { $_.IPAddress -notmatch '^(127\\.|169\\.254\\.|198\\.18\\.)' } | "

            "Select-Object -First 1 -ExpandProperty IPAddress"

        )

        completed = subprocess.run(

            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],

            capture_output=True, text=True, timeout=10,

            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        for line in completed.stdout.splitlines():

            try:

                address = IPv4Address(line.strip())

            except ValueError:

                continue

            if not (address.is_loopback or address.is_link_local or address.is_unspecified):

                return str(address)

    except (OSError, subprocess.SubprocessError):

        pass

    try:

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:

            route.connect(("192.0.2.1", 9))

            address = IPv4Address(route.getsockname()[0])

            if address in IPv4Network("198.18.0.0/15"):

                return None

            if not (address.is_loopback or address.is_link_local or address.is_unspecified):

                return str(address)

    except OSError:

        pass

    return None





class PortableServer(uvicorn.Server):

    def __init__(self, config, mobile_address):

        super().__init__(config)

        self.mobile_address = mobile_address



    async def startup(self, sockets=None):

        await super().startup(sockets=sockets)

        if self.started:

            root = Path(__file__).resolve().parent

            credential = root.parent / '首次登录.txt'

            legacy_credential = root / 'data' / credential.name

            if legacy_credential.is_file() and not credential.exists():

                legacy_credential.rename(credential)

            port = sockets[0].getsockname()[1]

            url = f"http://127.0.0.1:{port}/"

            mobile_url = f"http://{self.mobile_address}:{port}/" if self.mobile_address else None

            print(f"电脑访问  {url}", flush=True)

            if mobile_url:

                print(f"手机访问  {mobile_url}\n"

                      "手机和电脑连接同一个可互通的 Wi-Fi。", flush=True)

            print("首次登录请查看与「天平校验系统.exe」同目录的「首次登录.txt」。", flush=True)

            print("按 Ctrl+C 停止服务。", flush=True)

            if "--no-browser" not in sys.argv and os.getenv("BALANCE_PORTABLE_NO_BROWSER") != "1":

                try:

                    webbrowser.open(url)

                except OSError:

                    pass





def main():

    root = Path(__file__).resolve().parent

    os.environ["BALANCE_CREDENTIAL_FILE"] = str(root.parent / "首次登录.txt")
    data = root / "data"

    data.mkdir(exist_ok=True)

    os.environ["BALANCE_DATA"] = str(data)

    os.environ["BALANCE_FRONTEND"] = str(root / "frontend" / "dist")

    os.environ["YOLO_ONNX_PATH"] = str(root / "models" / "balance_display.onnx")

    os.environ["ASR_MODEL_PATH"] = str(root / "models" / "faster-whisper-small")

    with (data / "portable.lock").open("a+b") as lock:

        lock.seek(0)

        try:

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)

        except OSError:

            print("此文件夹中的天平校验服务已打开。", flush=True)

            return 1

        address = None if "--local" in sys.argv else lan_address()

        if "--local" not in sys.argv and address is None:

            print("未找到可用的局域网地址。电脑端将照常打开。", flush=True)

        return serve(address)





def serve(address):

    # Keep both listeners on the same port. The local listener is always available.

    for requested_port in (8765, 0):

        try:

            with ExitStack() as stack:

                listeners = []

                port = requested_port

                for host in ("127.0.0.1", address) if address else ("127.0.0.1",):

                    listener = stack.enter_context(socket.socket())

                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)

                    listener.bind((host, port))

                    port = listener.getsockname()[1]

                    listeners.append(listener)

                os.environ['BALANCE_ACCESS_URL'] = f'http://127.0.0.1:{port}/'
                os.environ['BALANCE_MOBILE_URL'] = f'http://{address}:{port}/' if address else ''
                server = PortableServer(uvicorn.Config("backend.main:app", lifespan="on"), address)

                server.run(sockets=listeners)

                return 0 if server.started else 1

        except OSError as error:

            if address and (error.winerror == 10049 or (requested_port == 0 and error.winerror in (10013, 10048))):

                print("手机访问地址暂不可用。电脑端将照常打开。", flush=True)

                return serve(None)

            if requested_port == 0 or error.winerror not in (10013, 10048):

                raise





if __name__ == "__main__":

    sys.exit(main())
