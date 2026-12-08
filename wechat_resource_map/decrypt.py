# -*- coding: utf-8 -*-
"""多数据库批量解密：验钥 → 解密 → 落盘。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List

from . import crypto
from .models import DecryptResult


class Decryptor:
    """批量解密器。"""

    def find_db_files(self, db_dir: Path) -> List[Path]:
        """递归收集 db_dir 下的 .db 文件（排除 -wal/-shm/-journal）。"""
        db_dir = Path(db_dir)
        out: List[Path] = []
        for path in db_dir.rglob("*"):
            if not path.is_file():
                continue
            if path.name.endswith((".db-wal", ".db-shm", ".db-journal")):
                continue
            if path.name.endswith(".db"):
                out.append(path)
        return out

    def decrypt_all(
        self,
        db_dir: Path,
        out_dir: Path,
        keys: Dict[str, Dict[str, Any]],
    ) -> DecryptResult:
        """按 keys 逐库解密到 out_dir。

        Args:
            db_dir: 加密库目录。
            out_dir: 解密输出目录（保持相对路径结构）。
            keys: {rel: {enc_key, salt?, size_mb?}}。
        """
        result = DecryptResult()
        for rel, info in keys.items():
            if rel.startswith("_"):
                continue
            if not isinstance(info, dict) or "enc_key" not in info:
                continue
            enc_key_hex = str(info["enc_key"]).strip().lower()
            try:
                enc_key = bytes.fromhex(enc_key_hex)
            except ValueError:
                result.failed.append((rel, f"enc_key 不是合法 hex：{enc_key_hex[:8]}…"))
                continue
            if len(enc_key) != 32:
                result.failed.append((rel, f"enc_key 长度错误（应为 64 位 hex / 32 字节，实际 {len(enc_key)} 字节）"))
                continue

            src = Path(db_dir) / Path(rel.replace("/", os.sep))
            if not src.exists():
                result.failed.append((rel, "源文件不存在"))
                continue

            dst = Path(out_dir) / Path(rel.replace("/", os.sep))
            dst.parent.mkdir(parents=True, exist_ok=True)

            try:
                with open(src, "rb") as f:
                    page1 = f.read(crypto.PAGE)
            except OSError as exc:
                result.failed.append((rel, f"读取失败：{exc}"))
                continue

            if not crypto.verify_key(enc_key, page1):
                result.failed.append((rel, "HMAC 校验失败（key 可能已变更）"))
                continue

            pages = crypto.decrypt_db(src, dst, enc_key)
            result.ok.append((rel, pages))
        return result
