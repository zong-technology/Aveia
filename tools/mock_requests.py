"""Loopback HTTP contract model only. No Swift, TLS, external service or secrets."""
import asyncio
import json


async def exchange(case):
    received = asyncio.Event()
    observed = asyncio.get_running_loop().create_future()
    history = [dict(role="user", content=str(i)) for i in range(12)]
    expected = dict(model="mock", messages=history[1:])

    async def serve(reader, writer):
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode().strip().split("\r\n")
            headers = dict(line.split(": ", 1) for line in head[1:])
            body = await reader.readexactly(int(headers["Content-Length"]))
            if (head[0] != "POST /chat HTTP/1.1" or
                    headers.get("Authorization") != "Bearer dummy" or
                    headers.get("Content-Type") != "application/json" or
                    json.loads(body) != expected):
                raise ValueError("request mismatch")
            received.set()
            if case in ("timeout", "cancel"):
                if await reader.read(1) != b"":
                    raise ValueError("expected disconnect")
                observed.set_result("client EOF")
            else:
                status = "503 Unavailable" if case == "error" else "200 OK"
                data = json.dumps({"choices": [{"message": {
                    "role": "assistant", "content": "ok"}}]}).encode()
                writer.write(f"HTTP/1.1 {status}\r\nContent-Length: {len(data)}\r\n\r\n".encode() + data)
                await writer.drain()
                observed.set_result(status)
        except Exception as exc:
            observed.set_exception(exc)
        finally:
            writer.close()

    async def post(port):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            body = json.dumps(dict(model="mock", messages=history[-11:])).encode()
            writer.write((f"POST /chat HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                          "Authorization: Bearer dummy\r\nContent-Type: application/json\r\n"
                          f"Content-Length: {len(body)}\r\n\r\n").encode() + body)
            await writer.drain()
            head = await reader.readuntil(b"\r\n\r\n")
            if not 200 <= int(head.split()[1]) < 300:
                return "error"
            msg = json.loads(await reader.read())["choices"][0]["message"]
            return "success" if msg == dict(role="assistant", content="ok") else "invalid"
        finally:
            writer.close()
            await writer.wait_closed()

    async with await asyncio.start_server(serve, "127.0.0.1", 0) as server:
        task = asyncio.create_task(post(server.sockets[0].getsockname()[1]))
        await received.wait()
        if case == "cancel":
            task.cancel()
        try:
            result = await asyncio.wait_for(task, .15 if case == "timeout" else 2)
        except asyncio.TimeoutError:
            result = "timeout"
        except asyncio.CancelledError:
            if not task.cancelled():
                raise
            result = "cancel"
        observation = await observed
        if result != case:
            raise RuntimeError((case, result))
        print("PASS MOCK", case, "POST /chat JSON dummy auth last 11 verified |", observation)


async def main():
    for case in ("success", "error", "timeout", "cancel"):
        await asyncio.wait_for(exchange(case), 5)


if __name__ == "__main__":
    asyncio.run(main())
