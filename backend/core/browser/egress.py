"""Public-only HTTPS CONNECT gateway with DNS pinning and bounded tunnels."""

import asyncio
import contextlib
import ipaddress
import logging
import socket

from backend.core.browser.contracts import public_host

LOGGER = logging.getLogger(__name__)


async def public_addresses(host: str) -> list[str]:
    """Resolve once, reject every nonpublic answer, and return pinned connection addresses."""
    if not public_host(host):
        raise ValueError("Destination is not public.")
    answers = await asyncio.wait_for(
        asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM),
        3,
    )
    addresses = list(dict.fromkeys(str(answer[4][0]) for answer in answers))
    if not addresses or any(not ipaddress.ip_address(value).is_global for value in addresses):
        raise ValueError("Destination resolved to a nonpublic address.")
    return addresses


async def transfer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Relay at most eight MiB in one direction with a bounded idle interval."""
    remaining = 8 * 1024 * 1024
    while remaining > 0:
        chunk = await asyncio.wait_for(reader.read(min(65536, remaining)), 15)
        if not chunk:
            return
        remaining -= len(chunk)
        writer.write(chunk)
        await asyncio.wait_for(writer.drain(), 5)


class PublicProxy:
    """Limit connections and pin every HTTPS tunnel to a validated public IP address."""

    def __init__(self) -> None:
        """Bound total concurrent network tunnels independently of browser fan-out."""
        self.slots = asyncio.Semaphore(64)

    async def connection(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Serve one bounded CONNECT tunnel; never forward plaintext proxy requests."""
        upstream: asyncio.StreamWriter | None = None
        try:
            async with asyncio.timeout(60), self.slots:
                header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
                if len(header) > 16384:
                    raise ValueError("Proxy header is too large.")
                method, destination, version = (
                    header.split(b"\r\n", 1)[0].decode("ascii").split(" ")
                )
                host, port = destination.rsplit(":", 1)
                if method != "CONNECT" or port != "443" or version != "HTTP/1.1":
                    raise ValueError("Only HTTPS CONNECT is supported.")
                addresses = await public_addresses(host.strip("[]"))
                remote, upstream = await asyncio.wait_for(
                    asyncio.open_connection(addresses[0], 443), 5
                )
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
                tasks = [
                    asyncio.create_task(transfer(reader, upstream)),
                    asyncio.create_task(transfer(remote, writer)),
                ]
                try:
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        except (
            ValueError,
            UnicodeError,
            OSError,
            TimeoutError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
        ):
            if upstream is None:
                writer.write(
                    b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
                )
        finally:
            for stream in (upstream, writer):
                if stream is not None:
                    stream.close()
                    with contextlib.suppress(OSError, TimeoutError):
                        await asyncio.wait_for(stream.wait_closed(), 2)


async def main() -> None:
    """Run the private proxy listener; only its container has public egress access."""
    proxy = PublicProxy()
    server = await asyncio.start_server(proxy.connection, "0.0.0.0", 8080, limit=16384)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
