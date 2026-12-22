# agent/mcp_tools.py
"""
Bridge between the synchronous agent orchestrator and the (asynchronous) MCP server.

The orchestrator is ordinary blocking code, but the MCP client library is async.
This class runs the MCP connection on its own background thread and exposes plain
blocking methods, so the orchestrator can call MCP tools like any other function.
"""

import asyncio
import json
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class MCPToolBridge:
    """Starts mcp_server.py, keeps a session open, and lets sync code call its tools."""

    def __init__(self, server_script: Optional[str] = None,
                 startup_timeout: float = 60, call_timeout: float = 90):
        self.server_script = str(server_script or PROJECT_ROOT / "mcp_server.py")
        self.startup_timeout = startup_timeout
        self.call_timeout = call_timeout

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._main_future = None
        self._stop: Optional[asyncio.Event] = None
        self._ready = threading.Event()
        self._error: Optional[BaseException] = None
        self._session: Optional[ClientSession] = None
        self._tools: List[Any] = []

    # ---- lifecycle -------------------------------------------------------

    def start(self) -> None:
        """Launch the server and connect. Raises RuntimeError if that fails."""
        # Streamlit's web server may switch Windows to the selector event loop,
        # which cannot launch subprocesses. Ask for the proactor loop explicitly.
        self._loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="mcp-bridge", daemon=True)
        self._thread.start()
        self._main_future = asyncio.run_coroutine_threadsafe(self._main(), self._loop)

        if not self._ready.wait(self.startup_timeout) or self._error or self._session is None:
            reason = self._error or "timed out waiting for the MCP server to start"
            self.close()
            raise RuntimeError(f"Could not start MCP server: {reason}")

    async def _main(self) -> None:
        # The connection must be opened and closed inside this ONE task, which is why
        # it waits here for a stop signal instead of closing from another task.
        try:
            params = StdioServerParameters(
                command=sys.executable,
                args=[self.server_script],
                cwd=str(PROJECT_ROOT),
            )
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    self._tools = (await session.list_tools()).tools
                    self._session = session
                    self._stop = asyncio.Event()
                    self._ready.set()
                    await self._stop.wait()
        except BaseException as e:  # noqa: BLE001 - reported to start()
            self._error = e
        finally:
            self._session = None
            self._ready.set()

    def close(self) -> None:
        """Shut down the server and the background thread. Safe to call twice."""
        if self._loop is None:
            return
        if self._stop is not None:
            self._loop.call_soon_threadsafe(self._stop.set)
        if self._main_future is not None:
            try:
                self._main_future.result(timeout=15)
            except Exception:
                pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._loop = None
        self._thread = None
        self._main_future = None

    # ---- tools -----------------------------------------------------------

    @property
    def tool_names(self) -> List[str]:
        return [t.name for t in self._tools]

    def tool_definitions(self) -> List[Dict]:
        """The server's tools in the format the Anthropic API expects."""
        return [
            {"name": t.name, "description": t.description or "", "input_schema": t.inputSchema}
            for t in self._tools
        ]

    def call_tool(self, name: str, arguments: Dict) -> Dict:
        """Call a server tool and return its result as a dict."""
        if self._session is None or self._loop is None:
            return {"error": "MCP server is not connected"}
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._session.call_tool(name, arguments=arguments), self._loop
            )
            result = future.result(timeout=self.call_timeout)
        except Exception as e:
            return {"error": f"MCP tool call failed: {e}"}

        text = "".join(c.text for c in result.content if getattr(c, "type", "") == "text")
        if result.isError:
            return {"error": text or "MCP tool reported an error"}
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        except json.JSONDecodeError:
            return {"result": text}
