"""最小 AstrBot 测试桩：用于在脱离完整 AstrBot 进程时加载真实插件运行单元测试。"""

from __future__ import annotations

import importlib
import logging
import sys
import types
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


class FakeAt:
    def __init__(self, qq: str):
        self.qq = str(qq)


class FakePlain:
    def __init__(self, text: str):
        self.text = str(text)

    def __str__(self) -> str:
        return self.text


class FakeNode:
    def __init__(self, content: List[Any], uin: str = "0", name: str = ""):
        self.content = list(content)
        self.uin = uin
        self.name = name


class FakeNodes:
    def __init__(self, nodes: List[Any]):
        self.nodes = list(nodes)


class FakeImage:
    def __init__(self, data: bytes):
        self.data = data

    @classmethod
    def fromBytes(cls, data: bytes) -> "FakeImage":
        return cls(data)


class FakeEvent:
    def __init__(
        self,
        sender_id: str,
        message_str: str = "",
        sender_name: str = "测试修士",
        group_id: str = "",
        at_ids: Optional[List[str]] = None,
        self_id: str = "999999",
    ):
        self._sender_id = str(sender_id)
        self.message_str = message_str
        self._sender_name = sender_name
        self._group_id = str(group_id)
        self._self_id = str(self_id)
        self._messages = [FakeAt(uid) for uid in (at_ids or [])]

    def get_sender_id(self) -> str:
        return self._sender_id

    def get_sender_name(self) -> str:
        return self._sender_name

    def get_message_str(self) -> str:
        return self.message_str

    def get_group_id(self) -> str:
        return self._group_id

    def get_self_id(self) -> str:
        return self._self_id

    def get_messages(self) -> List[Any]:
        return list(self._messages)

    def plain_result(self, text: str) -> str:
        return text

    def chain_result(self, chain: List[Any]) -> List[Any]:
        return chain


class FakeContext:
    def __init__(self):
        self.registered_web_apis: List[tuple] = []

    def register_web_api(self, route: str, view_handler: Callable, methods: List[str], desc: str = ""):
        self.registered_web_apis.append((route, view_handler, list(methods), desc))


class FakeRequest:
    def __init__(self, query: Optional[Dict[str, Any]] = None, body: Any = None):
        self.query = query or {}
        self._body = {} if body is None else body

    async def json(self, default: Any = None) -> Any:
        return self._body if self._body is not None else default


def install_astrbot_stub(data_root: Path) -> None:
    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    event_mod = types.ModuleType("astrbot.api.event")
    star_mod = types.ModuleType("astrbot.api.star")
    web_mod = types.ModuleType("astrbot.api.web")
    comp_mod = types.ModuleType("astrbot.api.message_components")

    api.logger = logging.getLogger("astrbot_test")
    api.AstrBotConfig = dict

    class _Filter:
        @staticmethod
        def command(name: str, alias: Any = None):
            def decorator(fn):
                fn._cmd_name = name
                fn._cmd_alias = alias
                return fn

            return decorator

    event_mod.AstrMessageEvent = FakeEvent
    event_mod.filter = _Filter

    class _Star:
        def __init__(self, context: Any):
            self.context = context

    class _StarTools:
        @staticmethod
        def get_data_dir(plugin_name: str) -> Path:
            p = Path(data_root) / plugin_name
            p.mkdir(parents=True, exist_ok=True)
            return p

    star_mod.Context = FakeContext
    star_mod.Star = _Star
    star_mod.StarTools = _StarTools

    web_mod.request = FakeRequest()
    web_mod.json_response = lambda data, status_code=200: {"status": status_code, "data": data}
    web_mod.error_response = lambda msg, status_code=400: {"status": status_code, "error": msg}

    comp_mod.At = FakeAt
    comp_mod.Image = FakeImage
    comp_mod.Plain = FakePlain
    comp_mod.Node = FakeNode
    comp_mod.Nodes = FakeNodes

    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api
    sys.modules["astrbot.api.event"] = event_mod
    sys.modules["astrbot.api.star"] = star_mod
    sys.modules["astrbot.api.web"] = web_mod
    sys.modules["astrbot.api.message_components"] = comp_mod


async def load_plugin(tmp_dir: Path, config: Optional[Dict[str, Any]] = None):
    install_astrbot_stub(tmp_dir)
    plugin_root = Path(__file__).resolve().parent.parent
    parent = str(plugin_root.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    pkg_name = plugin_root.name
    main_mod = importlib.import_module(f"{pkg_name}.main")
    ctx = FakeContext()
    plugin = main_mod.CultivationPlugin(ctx, config or {})
    await plugin.initialize()
    return plugin, ctx


async def run_cmd(gen) -> List[str]:
    out: List[str] = []
    async for item in gen:
        out.append(str(item))
    return out
