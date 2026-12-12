"""Test environment bootstrap that uses real packages when installed and stubs missing ones."""

import asyncio
import importlib.util
import sys
import types
from unittest.mock import MagicMock


def _has_module(name: str) -> bool:
    if name in sys.modules:
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except (ModuleNotFoundError, ValueError):
        return False


def ensure_test_dependencies() -> None:
    """Stub optional third-party packages if not installed in the active Python env."""
    if not _has_module("dotenv"):
        mod = types.ModuleType("dotenv")
        mod.load_dotenv = lambda *a, **kw: None
        sys.modules["dotenv"] = mod

    if not _has_module("google.generativeai"):
        if "google" not in sys.modules:
            sys.modules["google"] = types.ModuleType("google")
        if "google.generativeai" not in sys.modules:
            genai_mod = types.ModuleType("google.generativeai")
            genai_mod.configure = lambda *a, **kw: None
            genai_mod.GenerativeModel = MagicMock()
            sys.modules["google"].generativeai = genai_mod
            sys.modules["google.generativeai"] = genai_mod

    if not _has_module("httpx"):
        httpx_mod = types.ModuleType("httpx")

        class _Timeout:
            def __init__(self, *a, **kw):
                pass

        httpx_mod.Timeout = _Timeout
        httpx_mod.AsyncClient = MagicMock()
        sys.modules["httpx"] = httpx_mod

    if not _has_module("pandas"):
        pd_mod = types.ModuleType("pandas")
        pd_mod.DataFrame = MagicMock
        pd_mod.isna = lambda x: x is None
        pd_mod.notna = lambda x: x is not None
        pd_mod.to_datetime = lambda x: x
        sys.modules["pandas"] = pd_mod

    if not _has_module("numpy"):
        np_mod = types.ModuleType("numpy")
        np_mod.random = MagicMock()
        np_mod.isnan = lambda x: x is None
        sys.modules["numpy"] = np_mod

    if not _has_module("ta"):
        ta_mod = types.ModuleType("ta")
        ta_mod.momentum = MagicMock()
        ta_mod.trend = MagicMock()
        ta_mod.volatility = MagicMock()
        sys.modules["ta"] = ta_mod

    if not _has_module("fastapi"):
        class HTTPException(Exception):
            def __init__(self, status_code: int, detail: str = ""):
                self.status_code = status_code
                self.detail = detail
                super().__init__(f"{status_code}: {detail}")

        class _FakeRouter:
            def get(self, *a, **kw): return lambda fn: fn
            def post(self, *a, **kw): return lambda fn: fn
            def delete(self, *a, **kw): return lambda fn: fn
            def head(self, *a, **kw): return lambda fn: fn

        class _FakeFastAPI:
            def __init__(self, *a, **kw): pass
            def middleware(self, *a, **kw): return lambda fn: fn
            def add_middleware(self, *a, **kw): pass
            def include_router(self, *a, **kw): pass
            def mount(self, *a, **kw): pass
            def get(self, *a, **kw): return lambda fn: fn
            def post(self, *a, **kw): return lambda fn: fn
            def head(self, *a, **kw): return lambda fn: fn

        for name in (
            "fastapi", "fastapi.responses", "fastapi.staticfiles",
            "fastapi.templating", "fastapi.middleware",
            "fastapi.middleware.cors", "fastapi.security",
        ):
            if name not in sys.modules:
                sys.modules[name] = types.ModuleType(name)

        fa = sys.modules["fastapi"]
        fa.FastAPI = _FakeFastAPI
        fa.APIRouter = _FakeRouter
        fa.Request = MagicMock
        fa.Response = MagicMock
        fa.HTTPException = HTTPException
        fa.Query = lambda default=None, **kw: default
        fa.Body = lambda default=None, **kw: default
        fa.Depends = lambda fn: fn
        fa.Security = lambda *a, **kw: None

        sys.modules["fastapi.responses"].FileResponse = MagicMock
        sys.modules["fastapi.responses"].HTMLResponse = object
        sys.modules["fastapi.staticfiles"].StaticFiles = MagicMock
        tmpl_inst = MagicMock()
        tmpl_inst.env.globals = {}
        sys.modules["fastapi.templating"].Jinja2Templates = MagicMock(return_value=tmpl_inst)
        sys.modules["fastapi.middleware.cors"].CORSMiddleware = MagicMock
        sys.modules["fastapi.security"].HTTPBearer = MagicMock

    if not _has_module("pydantic"):
        pyd_mod = types.ModuleType("pydantic")

        class _BaseModel:
            def __init__(self, **kw):
                for k, v in kw.items():
                    setattr(self, k, v)

        pyd_mod.BaseModel = _BaseModel
        pyd_mod.Field = lambda default=None, **kw: default
        sys.modules["pydantic"] = pyd_mod


def run_coro(coro):
    """Drive coroutines awaiting mocked/immediate futures without requiring OS sockets."""
    try:
        nxt = coro.send(None)
        while True:
            raise AssertionError(f"Unexpected real suspension on {nxt!r}")
    except StopIteration as stop:
        return stop.value
