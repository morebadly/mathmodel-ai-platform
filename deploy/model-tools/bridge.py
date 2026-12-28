"""A private, offline client for two third-party MCP stdio servers."""
import asyncio
from contextlib import AsyncExitStack
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters, stdio_client
from model_tools import MAX_FRAME, SERVERS, TOOLS, numeric_result, validate

SOCKET = "/run/mm-tools/model.sock"


async def connect(stack):
    clients = {}
    for server, module in SERVERS.items():
        params = StdioServerParameters(command=sys.executable, args=["-I", "-m", module])
        null = stack.enter_context(open(os.devnull, "w"))
        streams = await stack.enter_async_context(stdio_client(params, errlog=null))
        session = await stack.enter_async_context(ClientSession(*streams))
        await session.initialize()
        names = {tool.name for tool in (await session.list_tools()).tools}
        if not all(name in names for name, spec in TOOLS.items() if spec[0] == server):
            raise RuntimeError("Pinned MCP server lacks a required tool")
        clients[server] = session
    return clients


async def call(clients, name, arguments):
    validate(name, arguments)
    session = clients[TOOLS[name][0]]
    reply = await session.call_tool(name, arguments, read_timeout_seconds=4)
    if reply.is_error:
        raise ValueError("tool rejected its input")
    data = reply.structured_content
    if data is None:
        data = json.loads(reply.content[0].text)
    return numeric_result(name, data)


async def main():
    os.umask(0o077)
    async with AsyncExitStack() as stack:
        clients = await connect(stack)
        slots = asyncio.Semaphore(3)

        async def handle(reader, writer):
            response = {"error": "unavailable"}
            try:
                async with asyncio.timeout(5), slots:
                    request = json.loads(await reader.readline())
                    if request == {"ping": True}:
                        for client in clients.values():
                            await client.send_ping()
                        response = {"ready": True}
                    else:
                        result = await call(clients, request["name"], request["arguments"])
                        response = {"data": result}
            except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
                response = {"error": "invalid"}
            except Exception:
                # No input, output, credentials or provider errors in logs.
                print("MCP request unavailable", file=sys.stderr, flush=True)
            try:
                writer.write(json.dumps(response, allow_nan=False).encode() + b"\n")
                await writer.drain()
            except OSError:
                pass
            finally:
                writer.close()

        async with await asyncio.start_unix_server(handle, SOCKET, limit=MAX_FRAME, backlog=8) as server:
            await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
