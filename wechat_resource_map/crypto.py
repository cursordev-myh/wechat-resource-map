# -*- coding: utf-8 -*-
"""SQLCipher 微信 4.0 加解密原语。

本模块严格照搬已验证脚本 decrypt_all.py 的算法，不得改动：

- 页大小 PAGE=4096、页尾保留 RESERVE=80 字节、IV 长 16 字节；
- mac_salt = salt XOR 0x3a，PBKDF2-HMAC-SHA512(iter=2, dklen=32) 派生 MAC 密钥；
- HMAC-SHA512 常量时间比对校验密钥；
- AES-256-CBC 解密、**无 padding**、IV 取页尾 reserve 区前 16 字节；
- 第 1 页解密后恢复 `SQLite format 3\\0` 文件头。

cryptography 采用惰性 import，保证非解密路径无需安装该库。
"""
from __future__ import annotations

import hashlib
import hmac
import struct
from pathlib import Path

PAGE = 4096        # SQLite 页大小
RESERVE = 80       # 每页末尾保留字节数（含 IV + HMAC 等）
IV = 16            # AES-CBC IV 长度
SQLITE_HDR = b"SQLite format 3\x00"

_CIPHER_IMPORT_ERROR: Exception | None = None


def _cipher():
    """惰性导入 cryptography 的 AES/CBC 原语，缓存失败原因以便友好报错。"""
    global _CIPHER_IMPORT_ERROR
    if _CIPHER_IMPORT_ERROR is not None:
        raise _CIPHER_IMPORT_ERROR
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError as exc:  # pragma: no cover - 依赖缺失
        _CIPHER_IMPORT_ERROR = exc
        raise ImportError(
            "缺少 cryptography 依赖，请执行：pip install -r requirements.txt"
        ) from exc
    return Cipher, algorithms, modes


def derive_mac_key(enc_key: bytes, salt: bytes) -> bytes:
    """由 enc_key 与 16 字节 salt 派生 HMAC 密钥（mac_salt = salt XOR 0x3a）。"""
    mac_salt = bytes(b ^ 0x3A for b in salt)
    return hashlib.pbkdf2_hmac("sha512", enc_key, mac_salt, 2, 32)


def verify_key(enc_key: bytes, page1: bytes) -> bool:
    """用数据库第 1 页校验 enc_key 是否正确（HMAC-SHA512 常量时间比对）。

    前置校验 len(enc_key) == 32。
    """
    if len(enc_key) != 32:
        return False
    if len(page1) < PAGE:
        return False
    salt = page1[:16]
    mac_key = derive_mac_key(enc_key, salt)
    # hdata = 第 16 字节到「页尾 reserve 起点 + IV」，再追加 4 字节小端页号 1
    hdata = page1[16:PAGE - RESERVE + IV] + struct.pack("<I", 1)
    stored = page1[PAGE - 64:PAGE]
    return hmac.compare_digest(
        hmac.new(mac_key, hdata, hashlib.sha512).digest(), stored
    )


def read_salt(page1: bytes) -> bytes:
    """从第 1 页读 16 字节 salt。"""
    return page1[:16]


def decrypt_page(enc_key: bytes, page: bytes, pgno: int) -> bytes:
    """解密单个 4096 字节页（AES-256-CBC，无 padding）。

    Args:
        enc_key: 32 字节密钥。
        page: 4096 字节密文页。
        pgno: 页号（从 1 开始）。第 1 页解密后恢复 SQLite 文件头。
    """
    Cipher, algorithms, modes = _cipher()
    iv = page[PAGE - RESERVE:PAGE - RESERVE + IV]
    decryptor = Cipher(algorithms.AES(enc_key), modes.CBC(iv)).decryptor()

    result = bytearray(PAGE)
    if pgno == 1:
        result[:16] = SQLITE_HDR
        encrypted = page[16:PAGE - RESERVE]
        dec_data = decryptor.update(encrypted) + decryptor.finalize()
        result[16:16 + len(dec_data)] = dec_data
    else:
        encrypted = page[:PAGE - RESERVE]
        dec_data = decryptor.update(encrypted) + decryptor.finalize()
        result[:len(dec_data)] = dec_data
    return bytes(result)


def decrypt_db(src: Path, dst: Path, enc_key: bytes) -> int:
    """把整个加密库解密为明文库。

    Returns:
        已解密的页数。
    """
    size = Path(src).stat().st_size
    total_pages = size // PAGE
    written = 0
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        for pgno in range(1, total_pages + 1):
            page = fin.read(PAGE)
            if len(page) < PAGE:
                break
            fout.write(decrypt_page(enc_key, page, pgno))
            written += 1
    return written
