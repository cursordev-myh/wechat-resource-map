# -*- coding: utf-8 -*-
"""配置加载与校验。

- 加载 config.yaml，与内置默认值合并；
- 把相对路径归一化为基于配置文件目录的绝对路径；
- 提供 --init-config 的模板复制能力。

yaml 采用惰性 import，保证 `python main.py --help` 在无任何第三方依赖时也能运行。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .models import EXIT_CONFIG, WrmError

# 内置默认配置（与 config.example.yaml 保持一致）
DEFAULT_CONFIG: Dict[str, Any] = {
    "db_dir": "",
    "key_source": "config",
    "keys": {},
    "self_wxid": "",
    "output_dir": "output",
    "export": {"excel": False},
    "scan": {"max_recent": 12, "max_hits_per_session": 500},
    "internal_members": {},
    "events": [],
    "dictionaries": {},
}

VALID_KEY_SOURCES = ("memory", "config", "decrypted")


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """递归合并两棵配置树；override 中的 dict 会与 base 中同键 dict 合并。"""
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class Config:
    """运行配置对象。

    Attributes:
        path: 配置文件绝对路径。
        raw: 原始 YAML 内容（未合并默认值）。
        db_dir: 微信加密库目录（绝对 Path）。
        key_source: memory / config / decrypted。
        output_dir: 输出目录（绝对 Path）。
        keys: L2 自备密钥 {rel: {enc_key, salt}}。
        self_wxid: 本人 wxid（可选）。
        internal_members: {wxid: 说明}。
        events: 事件档案列表。
        dictionaries: 自定义词典配置。
        export: 导出选项。
        scan: 扫描选项。
    """

    def __init__(self, raw: Dict[str, Any], path: Path) -> None:
        self.path = Path(path).resolve()
        self.raw = raw or {}

        merged = _deep_merge(DEFAULT_CONFIG, self.raw)
        self._cfg = merged

        base_dir = self.path.parent
        self.db_dir = self._resolve_path(merged.get("db_dir") or "", base_dir)
        self.output_dir = self._resolve_path(merged.get("output_dir") or "output", base_dir)

        self.key_source = str(merged.get("key_source") or "config").strip().lower()
        self.keys = merged.get("keys") or {}
        self.self_wxid = str(merged.get("self_wxid") or "").strip()
        self.internal_members = merged.get("internal_members") or {}
        self.events = merged.get("events") or []
        self.dictionaries = merged.get("dictionaries") or {}
        self.export = merged.get("export") or {}
        self.scan = merged.get("scan") or {}

    # ------------------------------------------------------------------ 路径
    @staticmethod
    def _resolve_path(value: str, base_dir: Path) -> Path:
        """相对路径基于配置文件目录解析，绝对路径原样保留。"""
        if not value:
            return Path("")
        p = Path(str(value)).expanduser()
        if not p.is_absolute():
            p = base_dir / p
        return p

    @property
    def decrypted_dir(self) -> Path:
        """解密后的数据库目录。"""
        return self.output_dir / "decrypted"

    @property
    def profile_dir(self) -> Path:
        """提取/分析产物的目录。"""
        return self.output_dir / "profile"

    @property
    def keys_file(self) -> Path:
        """L1 抓取结果 / 密钥缓存的 JSON 路径。"""
        return self.output_dir / "keys.json"

    # ---------------------------------------------------------------- 访问
    def get(self, key: str, default: Any = None) -> Any:
        """读取合并后的配置值。"""
        return self._cfg.get(key, default)

    def validate(self, key_source: str | None = None) -> None:
        """校验关键配置项，非法时抛出 WrmError(EXIT_CONFIG)。

        Args:
            key_source: 可选的密钥来源覆盖（CLI --key-source）；为空则用 config.key_source。
        """
        source = (key_source or self.key_source).strip().lower()
        if source not in VALID_KEY_SOURCES:
            raise WrmError(
                EXIT_CONFIG,
                f"非法的 key_source：{source!r}，可选 {list(VALID_KEY_SOURCES)}",
            )
        if source != "decrypted" and (not self.db_dir or not self.db_dir.is_dir()):
            raise WrmError(
                EXIT_CONFIG,
                f"db_dir 未配置或目录不存在：{self.db_dir or '<空>'}\n"
                "请在 config.yaml 中填写微信本地库目录（db_storage）。",
            )

    # --------------------------------------------------------------- 工厂
    @classmethod
    def load(cls, path: str | Path) -> "Config":
        """从 YAML 文件加载配置。"""
        import yaml

        p = Path(path)
        if not p.exists():
            raise WrmError(
                EXIT_CONFIG,
                f"配置文件不存在：{p}\n请先运行：python main.py --init-config",
            )
        try:
            raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:  # pragma: no cover - 解析错误
            raise WrmError(EXIT_CONFIG, f"配置文件解析失败：{exc}") from exc
        if not isinstance(raw, dict):
            raise WrmError(EXIT_CONFIG, f"配置文件顶层必须是映射（dict），当前为：{type(raw).__name__}")
        return cls(raw, p)

    @classmethod
    def init_config(cls, template: str | Path, dest: str | Path) -> Path:
        """把模板复制为 config.yaml；目标已存在则不覆盖。"""
        tpl = Path(template)
        dst = Path(dest).resolve()
        if not tpl.exists():
            raise WrmError(EXIT_CONFIG, f"配置模板不存在：{tpl}")
        if dst.exists():
            raise WrmError(EXIT_CONFIG, f"目标已存在，不覆盖：{dst}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(tpl.read_text(encoding="utf-8"), encoding="utf-8")
        return dst
