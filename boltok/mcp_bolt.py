"""Általános MCP-alapú bolt (pl. Kifli). Minden hívás külön MCP-munkamenetet nyit."""
import asyncio
import json
from contextlib import asynccontextmanager

from mcp import ClientSession

from .alap import Bolt, tiltott
from .oauth import OAuthKezelo


class NincsBejelentkezve(Exception):
    pass


class McpBolt(Bolt):
    def __init__(self, kod: str, nev: str, url: str, fejlecek: dict[str, str] | None = None,
                 oauth: bool = False, leiras: str = "", engedelyezett: set[str] | None = None):
        """Hitelesítés: oauth=True (böngészős bejelentkezés), vagy
        fejlecek: HTTP-fejléc neve -> a Secrets-szekció kulcsa (régi, statikus mód)."""
        self.kod, self.nev, self.url, self.leiras = kod, nev, url, leiras
        self._fejlecek = fejlecek or {}
        self.oauth = OAuthKezelo(kod, url) if oauth else None
        # Ha meg van adva, Rendi CSAK ezeket az eszközöket kapja meg és hívhatja (engedélylista).
        self.engedelyezett = engedelyezett

    def mira_hivhatja(self, nev: str) -> bool:
        if tiltott(nev):
            return False
        return self.engedelyezett is None or nev in self.engedelyezett

    @property
    def aktiv(self) -> bool:
        if self.oauth:  # OAuth-os boltnál nem kell Secrets; [boltok.<kod>] kikapcsolva = true letiltja
            return not self.beallitas.get("kikapcsolva", False)
        return super().aktiv

    def _headers(self) -> dict:
        if self.oauth:
            token = self.oauth.token()
            if not token:
                raise NincsBejelentkezve(f"{self.nev}: nincs bejelentkezve – jelentkezz be az oldalsávon.")
            return {"Authorization": f"Bearer {token}"}
        b = self.beallitas
        return {fejlec: b[kulcs] for fejlec, kulcs in self._fejlecek.items()}

    @asynccontextmanager
    async def _session(self):
        """MCP-munkamenet – az mcp csomag 1.x és 2.x változatával is működik."""
        import mcp.client.streamable_http as sh

        headers = self._headers()
        if hasattr(sh, "streamablehttp_client"):  # mcp 1.x
            async with sh.streamablehttp_client(self.url, headers=headers) as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    await session.initialize()
                    yield session
        else:  # mcp 2.x
            async with sh.create_mcp_http_client(headers=headers) as http_client:
                async with sh.streamable_http_client(self.url, http_client=http_client) as streams:
                    async with ClientSession(streams[0], streams[1]) as session:
                        await session.initialize()
                        yield session

    async def _eszkozok(self):
        async with self._session() as s:
            res = await s.list_tools()
            out = []
            for t in res.tools:
                schema = getattr(t, "inputSchema", None) or getattr(t, "input_schema", None) or {"type": "object"}
                out.append({"name": t.name, "description": t.description or "", "input_schema": schema})
            return out

    async def _hiv(self, nev: str, args: dict):
        async with self._session() as s:
            res = await s.call_tool(nev, args)
            hiba = bool(getattr(res, "isError", False) or getattr(res, "is_error", False))
            parts = []
            for c in res.content or []:
                if getattr(c, "type", "") == "text":
                    parts.append(c.text)
                else:
                    parts.append(json.dumps(c.model_dump(), ensure_ascii=False, default=str))
            structured = getattr(res, "structuredContent", None) or getattr(res, "structured_content", None)
            if not parts and structured:
                parts.append(json.dumps(structured, ensure_ascii=False, default=str))
            return hiba, "\n".join(parts)

    def nyers_teszt(self) -> str:
        """Diagnosztika: egyetlen MCP 'initialize' kérés sima HTTP-vel, a szerver válaszával együtt."""
        try:
            import httpx
        except ImportError:
            import httpx2 as httpx
        payload = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "mira", "version": "0.1"}}}
        try:
            auth = self._headers()
        except NincsBejelentkezve as e:
            auth = {}
            sorok_elo = [f"(Bejelentkezés nélkül teszt: {e})"]
        else:
            sorok_elo = []
        headers = {**auth, "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        sorok = list(sorok_elo)
        for url in (self.url, self.url.rstrip("/")):
            try:
                r = httpx.post(url, json=payload, headers=headers, timeout=30, follow_redirects=False)
                fontos = {k: v for k, v in r.headers.items()
                          if k.lower() in ("content-type", "location", "www-authenticate", "mcp-session-id")}
                sorok.append(f"POST {url}\n→ HTTP {r.status_code} {fontos}\n{r.text[:1500]}")
            except Exception as e:
                sorok.append(f"POST {url}\n→ {type(e).__name__}: {e}")
        return "\n\n".join(sorok)

    def eszkozok(self) -> list[dict]:
        return asyncio.run(self._eszkozok())

    def hiv(self, nev: str, args: dict) -> tuple[bool, str]:
        if not self.mira_hivhatja(nev):
            return True, f"A(z) '{nev}' eszközt Rendi nem használhatja."
        return asyncio.run(self._hiv(nev, args or {}))
