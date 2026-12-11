"""A small HTTP proxy for the browser that HTML to PDF runs on the server.

Chrome sends every request through it (pages, images, redirects, scripts, https via CONNECT). The proxy
looks up each host itself and refuses any address that isn't on the public internet, so neither an
uploaded page nor a web page (or a redirect, or a DNS trick) can make the server's browser read the
hosting network: 127.0.0.1, 10.x, 192.168.x, cloud metadata at 169.254.169.254 and so on.
The one local address allowed is the uploaded page Chrome is printing (allow_local decides).
"""
import asyncio
import ipaddress
import socket
import threading
from urllib.parse import urlsplit

_HOP_HEADERS = ("proxy-connection:", "proxy-authorization:", "connection:", "keep-alive:")


class EgressProxy:
    def __init__(self, allow_local):
        """allow_local(host, port, path) -> True for the local addresses Chrome may load."""
        self.allow_local = allow_local
        self.port = None
        ready = threading.Event()

        def run():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            server = loop.run_until_complete(asyncio.start_server(self._client, "127.0.0.1", 0))
            self.port = server.sockets[0].getsockname()[1]
            ready.set()
            loop.run_forever()

        threading.Thread(target=run, daemon=True, name="html-egress-proxy").start()
        if not ready.wait(10):
            raise RuntimeError("The HTML to PDF proxy didn't start.")

    @staticmethod
    async def _public_address(host: str, port: int) -> str | None:
        """The address to connect to, or None when any address of the host isn't public."""
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError):
            return None
        addrs = [info[4][0] for info in infos]
        try:
            if not addrs or not all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addrs):
                return None
        except ValueError:
            return None
        return addrs[0]

    @staticmethod
    async def _deny(writer, status: str = "403 Forbidden") -> None:
        try:
            writer.write(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
            await writer.drain()
        except Exception:
            pass
        writer.close()

    @staticmethod
    async def _pipe(r1, w1, r2, w2) -> None:
        async def copy(src, dst):
            try:
                while data := await src.read(65536):
                    dst.write(data)
                    await dst.drain()
            except Exception:
                pass
            finally:
                try:
                    dst.close()
                except Exception:
                    pass

        await asyncio.gather(copy(r1, w2), copy(r2, w1))

    async def _client(self, reader, writer) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 30)
            lines = head.decode("latin-1").split("\r\n")
            method, target, _version = lines[0].split(" ", 2)
        except Exception:
            return await self._deny(writer, "400 Bad Request")
        try:
            if method.upper() == "CONNECT":  # https and websockets: a tunnel to host:port
                host, _, port = target.rpartition(":")
                host, port = host.strip("[]"), int(port or 443)
                addr = await self._public_address(host, port)
                if not addr:
                    return await self._deny(writer)
                r2, w2 = await asyncio.wait_for(asyncio.open_connection(addr, port), 20)
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
                return await self._pipe(reader, writer, r2, w2)

            u = urlsplit(target)
            if u.scheme != "http" or not u.hostname:
                return await self._deny(writer)
            port = u.port or 80
            if self.allow_local(u.hostname, port, u.path):
                addr = u.hostname
            else:
                addr = await self._public_address(u.hostname, port)
                if not addr:
                    return await self._deny(writer)
            r2, w2 = await asyncio.wait_for(asyncio.open_connection(addr, port), 20)
            path = (u.path or "/") + ("?" + u.query if u.query else "")
            headers = [line for line in lines[1:] if line and not line.lower().startswith(_HOP_HEADERS)]
            w2.write((f"{method} {path} HTTP/1.1\r\n" + "".join(h + "\r\n" for h in headers)
                      + "Connection: close\r\n\r\n").encode("latin-1"))
            await w2.drain()
            await self._pipe(reader, writer, r2, w2)
        except Exception:
            await self._deny(writer, "502 Bad Gateway")
