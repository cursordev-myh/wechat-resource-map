# -*- coding: utf-8 -*-
"""密钥解析与三层降级调度（L1 内存 / L2 配置 / L3 已解密库）。

本模块负责「从哪里拿到密钥」以及「密钥 JSON 的读写」，不做实际解密
（解密在 decrypt.py）。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from .config import Config
from .memory import WinMemoryReader
from .models import EXIT_CONFIG, KeyScanResult, WrmError, write_json


class KeyStore:
    """密钥来源解析与读写。"""

    def resolve_source(self, cfg: Config, cli_key_source: Optional[str]) -> str:
        """返回最终生效的密钥来源：CLI 参数优先，其次 config.key_source。"""
        source = (cli_key_source or cfg.key_source or "config").strip().lower()
        if source not in ("memory", "config", "decrypted"):
            raise WrmError(EXIT_CONFIG, f"非法的 key_source：{source!r}")
        return source

    def load_config_keys(self, cfg: Config) -> Dict[str, Dict[str, Any]]:
        """从 config.keys 读取 L2 密钥。"""
        out: Dict[str, Dict[str, Any]] = {}
        for rel, info in (cfg.keys or {}).items():
            if not isinstance(info, dict) or "enc_key" not in info:
                continue
            out[str(rel)] = {
                "enc_key": str(info["enc_key"]).strip().lower(),
                "salt": str(info.get("salt", "") or "").strip().lower(),
                "size_mb": float(info.get("size_mb", 0.0) or 0.0),
            }
        return out

    def load_json_keys(self, path: Path) -> Dict[str, Dict[str, Any]]:
        """从 keys.json 读取密钥（跳过以 _ 开头的元数据键，如 _db_dir）。"""
        from .models import read_json

        p = Path(path)
        if not p.exists():
            return {}
        data = read_json(p)
        if not isinstance(data, dict):
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        for rel, info in data.items():
            if rel.startswith("_"):
                continue
            if isinstance(info, dict) and "enc_key" in info:
                out[rel] = {
                    "enc_key": str(info["enc_key"]).strip().lower(),
                    "salt": str(info.get("salt", "") or "").strip().lower(),
                    "size_mb": float(info.get("size_mb", 0.0) or 0.0),
                }
        return out

    def save_json(self, entries: Dict[str, Any], path: Path) -> None:
        """保存密钥 JSON（含 _db_dir 元数据可选，由调用方传入）。"""
        write_json(Path(path), entries, indent=2)

    def scan_memory(self, db_dir: Path) -> KeyScanResult:
        """L1：委托 WinMemoryReader 抓取内存密钥。"""
        return WinMemoryReader().scan_keys(Path(db_dir))
