# -*- coding: utf-8 -*-
"""L1：从运行中的 Weixin.exe 进程内存搜索明文 hex 密钥字面量并校验。

方案（诚实声明，成功率低）：
1. `tasklist` 找到 Weixin.exe 的 PID；
2. `OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION)` 打开进程
   （跨用户通常需要管理员权限，可能失败）；
3. `VirtualQueryEx` 枚举可读的已提交内存区域，`ReadProcessMemory` 逐块读取；
4. 正则匹配明文 hex 字面量 `x'[0-9a-fA-F]{64,192}'`（覆盖 64/96/128 位，
   即 key / salt‖key / key‖salt 等形式）；
5. 对候选 key 用 crypto.verify_key() 对每个库的 page1 做 HMAC 校验，命中即采信，
   再用已知 key 做交叉复用。

任一步失败都返回明确的「未找到密钥」，不虚构成功路径，不实现令牌提权。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from ..crypto import PAGE, verify_key
from ..models import KeyScanResult

# Windows 常量
MEM_COMMIT = 0x1000
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
# 可读内存保护标志位（PAGE_* 的 READONLY/READWRITE/EXECUTE 系列）
READABLE = {0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80}
MAX_REGION = 500 * 1024 * 1024  # 单块区域上限，防畸形值

HEX_RE = re.compile(rb"x'([0-9a-fA-F]{64,192})'")

# 需要过滤的临时 SQLite 文件后缀
_SKIP_SUFFIXES = ("-wal", "-shm", "-journal")


class _MBI(ctypes.Structure):
    """MEMORY_BASIC_INFORMATION（x64 布局）。"""

    _fields_ = [
        ("BaseAddress", ctypes.c_uint64),
        ("AllocationBase", ctypes.c_uint64),
        ("AllocationProtect", wt.DWORD),
        ("_pad1", wt.DWORD),
        ("RegionSize", ctypes.c_uint64),
        ("State", wt.DWORD),
        ("Protect", wt.DWORD),
        ("Type", wt.DWORD),
        ("_pad2", wt.DWORD),
    ]


class WinMemoryReader:
    """Windows 微信进程内存密钥扫描器（仅 Windows 使用）。"""

    @staticmethod
    def is_windows() -> bool:
        """是否运行于 Windows。"""
        return sys.platform == "win32"

    # ------------------------------------------------------------------ 进程
    def find_wechat_pids(self) -> List[Tuple[int, int]]:
        """返回 Weixin.exe 的 (pid, mem_kb) 列表，按内存占用降序。"""
        if not self.is_windows():
            return []
        try:
            proc = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq Weixin.exe", "/FO", "CSV", "/NH"],
                capture_output=True,
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError):  # pragma: no cover
            return []
        # tasklist 在中文系统输出 GBK
        out = proc.stdout.decode("gbk", errors="ignore")
        pids: List[Tuple[int, int]] = []
        for line in out.splitlines():
            parts = line.strip().strip('"').split('","')
            if len(parts) < 5:
                continue
            try:
                pid = int(parts[1])
            except ValueError:
                continue
            mem = 0
            try:
                mem = int(parts[4].replace(",", "").replace(" K", "").strip() or "0")
            except ValueError:
                mem = 0
            pids.append((pid, mem))
        pids.sort(key=lambda x: x[1], reverse=True)
        return pids

    def open_process(self, pid: int) -> int:
        """OpenProcess 返回句柄；失败返回 0。"""
        if not self.is_windows():
            return 0
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        return int(handle or 0)

    # ------------------------------------------------------------------ 内存
    def enum_regions(self, handle: int) -> List[Tuple[int, int]]:
        """枚举可读的已提交内存区域 [(base, size), ...]。"""
        if not self.is_windows() or not handle:
            return []
        kernel32 = ctypes.windll.kernel32
        regions: List[Tuple[int, int]] = []
        addr = 0
        mbi = _MBI()
        while addr < 0x7FFFFFFFFFFF:
            ok = kernel32.VirtualQueryEx(
                handle, ctypes.c_uint64(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)
            )
            if not ok:
                break
            base = int(mbi.BaseAddress or 0)
            size = int(mbi.RegionSize or 0)
            if mbi.State == MEM_COMMIT and mbi.Protect in READABLE and 0 < size < MAX_REGION:
                regions.append((base, size))
            nxt = base + size
            if nxt <= addr:
                break
            addr = nxt
        return regions

    def read_region(self, handle: int, base: int, size: int) -> bytes:
        """读取一段进程内存；失败返回 b''。"""
        if not self.is_windows() or not handle:
            return b""
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(size)
        nread = ctypes.c_size_t(0)
        ok = kernel32.ReadProcessMemory(
            handle, ctypes.c_uint64(base), buf, size, ctypes.byref(nread)
        )
        if ok and nread.value > 0:
            return buf.raw[: nread.value]
        return b""

    # ------------------------------------------------------------------ 扫描
    def scan_keys(self, db_dir: Path) -> KeyScanResult:
        """对 db_dir 下的所有库做内存密钥扫描，返回 KeyScanResult。"""
        details: List[str] = []
        if not self.is_windows():
            return KeyScanResult(details=["仅支持 Windows，跳过 L1 内存抓取"], success=False)

        db_files, salt_to_dbs, salt_to_page1 = self._collect_db_files(db_dir)
        if not db_files:
            return KeyScanResult(details=["db_dir 下未找到 .db 文件"], success=False)

        pids = self.find_wechat_pids()
        if not pids:
            return KeyScanResult(details=["Weixin.exe 未运行"], success=False)

        key_map: Dict[str, str] = {}          # salt_hex -> enc_key_hex
        remaining = set(salt_to_dbs.keys())

        for pid, _mem in pids:
            handle = self.open_process(pid)
            if not handle:
                details.append(f"PID {pid}：OpenProcess 失败（可能无管理员权限）")
                continue
            try:
                regions = self.enum_regions(handle)
                for base, size in regions:
                    data = self.read_region(handle, base, size)
                    if not data:
                        continue
                    self._scan_blob(data, base, salt_to_dbs, salt_to_page1, remaining, key_map)
                    if not remaining:
                        break
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            if not remaining:
                break

        self._cross_verify(salt_to_dbs, salt_to_page1, key_map)

        keys = self._build_entries(db_files, key_map)
        if not keys:
            details.append("未找到密钥（未匹配到明文 hex 字面量 / HMAC 校验不通过）")
            return KeyScanResult(details=details, success=False)
        return KeyScanResult(keys=keys, details=details, success=True)

    # ---------------------------------------------------------------- 内部
    @staticmethod
    def _collect_db_files(db_dir: Path) -> Tuple[List[tuple], Dict[str, List[str]], Dict[str, bytes]]:
        """遍历 db_dir 收集 .db 及其 salt。

        Returns:
            (db_files, salt_to_dbs, salt_to_page1)
            db_files: [(rel, path, size, salt_hex)]
        """
        db_dir = Path(db_dir)
        db_files: List[tuple] = []
        salt_to_dbs: Dict[str, List[str]] = {}
        salt_to_page1: Dict[str, bytes] = {}
        for path in db_dir.rglob("*"):
            if not path.is_file():
                continue
            name = path.name
            if not name.endswith(".db") or name.endswith(_SKIP_SUFFIXES):
                continue
            size = path.stat().st_size
            if size < PAGE:
                continue
            try:
                with open(path, "rb") as f:
                    page1 = f.read(PAGE)
            except OSError:
                continue
            if len(page1) < PAGE:
                continue
            rel = path.relative_to(db_dir).as_posix()
            salt_hex = page1[:16].hex()
            db_files.append((rel, str(path), size, salt_hex))
            salt_to_dbs.setdefault(salt_hex, []).append(rel)
            salt_to_page1.setdefault(salt_hex, page1)
        return db_files, salt_to_dbs, salt_to_page1

    @staticmethod
    def _scan_blob(
        data: bytes,
        base: int,
        salt_to_dbs: Dict[str, List[str]],
        salt_to_page1: Dict[str, bytes],
        remaining: set,
        key_map: Dict[str, str],
    ) -> None:
        """在单块内存中匹配 hex 字面量并校验。"""
        for m in HEX_RE.finditer(data):
            hex_str = m.group(1).decode("ascii")
            hex_len = len(hex_str)

            if hex_len == 96:  # key(64) + salt(32)
                enc_key_hex = hex_str[:64]
                salt_hex = hex_str[64:]
                if salt_hex in remaining:
                    enc_key = bytes.fromhex(enc_key_hex)
                    if verify_key(enc_key, salt_to_page1[salt_hex]):
                        key_map[salt_hex] = enc_key_hex
                        remaining.discard(salt_hex)

            elif hex_len == 64:  # 仅 key
                enc_key = bytes.fromhex(hex_str)
                for salt_hex in list(remaining):
                    if verify_key(enc_key, salt_to_page1[salt_hex]):
                        key_map[salt_hex] = hex_str
                        remaining.discard(salt_hex)

            elif hex_len > 96 and hex_len % 2 == 0:  # 长 hex：key(64) + 末尾 salt(32)
                enc_key_hex = hex_str[:64]
                salt_hex = hex_str[-32:]
                if salt_hex in remaining:
                    enc_key = bytes.fromhex(enc_key_hex)
                    if verify_key(enc_key, salt_to_page1[salt_hex]):
                        key_map[salt_hex] = enc_key_hex
                        remaining.discard(salt_hex)

    @staticmethod
    def _cross_verify(
        salt_to_dbs: Dict[str, List[str]],
        salt_to_page1: Dict[str, bytes],
        key_map: Dict[str, str],
    ) -> None:
        """用已找到的 key 交叉验证尚未匹配的 salt（多库共用同一 key 的场景）。"""
        if not key_map:
            return
        missing = set(salt_to_dbs.keys()) - set(key_map.keys())
        for salt_hex in list(missing):
            page1 = salt_to_page1[salt_hex]
            for known_key_hex in key_map.values():
                if verify_key(bytes.fromhex(known_key_hex), page1):
                    key_map[salt_hex] = known_key_hex
                    break

    @staticmethod
    def _build_entries(db_files: List[tuple], key_map: Dict[str, str]) -> Dict[str, dict]:
        """把 salt->key 映射转成 rel->entry 结构。"""
        entries: Dict[str, dict] = {}
        for rel, _path, size, salt_hex in db_files:
            enc_key = key_map.get(salt_hex)
            if enc_key:
                entries[rel] = {
                    "enc_key": enc_key,
                    "salt": salt_hex,
                    "size_mb": round(size / 1024 / 1024, 1),
                }
        return entries
