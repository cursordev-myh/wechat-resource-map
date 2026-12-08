# -*- coding: utf-8 -*-
"""契约层：数据类、各阶段 JSON schema 常量、共享错误与工具函数。

本模块是流水线各阶段之间的 I/O 契约（contract），不依赖任何第三方库。
所有阶段写入/读取的中间 JSON 都遵循这里的 schema 常量所描述的结构。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# 退出码（共享约定）
# ---------------------------------------------------------------------------
EXIT_OK = 0       # 成功
EXIT_CONFIG = 2   # 用户配置错误
EXIT_KEY = 3      # 密钥不可用
EXIT_STAGE = 4    # 阶段执行失败


class WrmError(Exception):
    """wechat-resource-map 的统一业务异常。

    Args:
        exit_code: 进程退出码（EXIT_CONFIG / EXIT_KEY / EXIT_STAGE）。
        message: 面向用户的错误说明。
        guidance: 可选的「下一步指引」，用于替代裸 traceback 给出可操作建议。
    """

    def __init__(self, exit_code: int, message: str, guidance: Optional[str] = None) -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.message = message
        self.guidance = guidance

    def __str__(self) -> str:
        return self.message


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------
@dataclass
class KeyEntry:
    """单个数据库的解密密钥条目（与 keys.json 单条记录对应）。"""

    rel: str                      # 相对 db_dir 的路径，统一用正斜杠 '/'
    enc_key: str                  # 64 位 hex 小写字符串
    salt: str = ""                # 32 位 hex 小写字符串（可选，仅记录/校验）
    size_mb: float = 0.0          # 源库大小（MB，可选）


@dataclass
class KeyScanResult:
    """L1 内存抓取的结果。

    Args:
        keys: 命中的密钥映射 {rel: {enc_key, salt, size_mb}}。
        details: 诊断信息列表（如「Weixin.exe 未运行」），用于降级提示。
        success: 是否至少命中了一个密钥。
    """

    keys: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    details: List[str] = field(default_factory=list)
    success: bool = False


@dataclass
class DecryptResult:
    """批量解密的结果。

    Args:
        ok: [(rel, pages)] 解密成功的库。
        failed: [(rel, reason)] 解密失败/跳过的库。
    """

    ok: List[tuple] = field(default_factory=list)
    failed: List[tuple] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return bool(self.ok)


@dataclass
class StageResult:
    """单个流水线阶段的执行结果。"""

    name: str
    ok: bool = True
    message: str = ""
    output: Optional[Path] = None
    skipped: bool = False


# ---------------------------------------------------------------------------
# 各阶段 JSON schema 常量（契约文档化；键值描述结构而非强制校验）
# ---------------------------------------------------------------------------
PROFILE_SCHEMA: Dict[str, Any] = {
    "contacts": "list[dict] —— contact 表原始行（delete_flag=0）",
    "username_to_contact": "dict[str, dict] —— wxid -> {username, remark, nickname, alias, description, local_type}",
    "rooms": "list[dict] —— 群 {username, owner, announcement}",
    "room_members": "dict[str, list[str]] —— 群 username -> [成员 username, ...]",
    "sessions": "list[dict] —— SessionTable 行 + {msg_table, msg_count, recent:[{time,sender_id,type,content,source}]}",
    "stats": "dict —— {n_contacts, n_rooms, n_sessions, n_msg_tables, total_messages}",
}

SESSIONS_SLIM_SCHEMA: Dict[str, Any] = {
    "0": "list[dict] —— 精简会话清单",
    "username": "str",
    "name": "str —— 备注 > 昵称 > username",
    "remark": "str",
    "nickname": "str",
    "is_room": "bool",
    "type": "int",
    "msg_count": "int",
    "last_date": "str —— YYYY-MM-DD",
    "summary": "str",
    "member_count": "int —— 仅群",
    "members": "list[str] —— 仅群，最多 40",
}

MESSAGE_HITS_SCHEMA: Dict[str, Any] = {
    "meta": "dict —— {scanned_at, total_text_messages, hit_messages, attributed_hits, sessions_with_hits, elapsed_sec}",
    "sessions": "dict[str, dict] —— username -> {username, msg_count, hits:[{ts,date,sender_id,sender_user,content,cats}]}",
}

RESOURCE_DATA_SCHEMA: Dict[str, Any] = {
    "meta": "dict —— 统计概览",
    "internal_members": "list[dict] —— 已剥离的内部名单（含 tier/cats/scores/evidence/is_internal）",
    "key_contacts": "list[dict] —— 重点联系人",
    "good_groups": "list[dict] —— 重点群",
    "all_groups": "list[dict] —— 全部群分析结果",
    "all_contacts": "list[dict] —— 全部联系人分析结果",
    "categories": "list[str] —— 品类名",
}

RESOURCE_MAP_SCHEMA: Dict[str, Any] = {
    "meta": "dict —— {generated, n_people, n_groups, n_internal, n_db_records}",
    "categories": "list[str]",
    "roles": "list[str]",
    "people": "list[dict] —— {name,nick,alias,role,cats,company,phone,groups,group_count,last_active,evidence}",
    "groups": "list[dict] —— {name,username,cats,member_count,msg_count,last_date,key_members,summary,evidence}",
    "internal": "list[dict] —— {name,role,note}",
    "events": "list[dict] —— {title,date,goal,entries:[{who,identity,said,status,next}]}",
    "stats": "dict —— {role_count:{}, cat_count:{}}",
}

# 供外部引用的 schema 汇总
SCHEMAS: Dict[str, Dict[str, Any]] = {
    "profile": PROFILE_SCHEMA,
    "sessions_slim": SESSIONS_SLIM_SCHEMA,
    "message_hits": MESSAGE_HITS_SCHEMA,
    "resource_data": RESOURCE_DATA_SCHEMA,
    "resource_map": RESOURCE_MAP_SCHEMA,
}


# ---------------------------------------------------------------------------
# 共享工具函数
# ---------------------------------------------------------------------------
def write_json(path: Path, obj: Any, *, indent: Optional[int] = None) -> None:
    """以 UTF-8、ensure_ascii=False 写出 JSON（自动创建父目录）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, default=str, indent=indent),
        encoding="utf-8",
    )


def read_json(path: Path) -> Any:
    """以 UTF-8 读入 JSON。"""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def ts2date(ts: Any) -> str:
    """把 Unix 时间戳转为 YYYY-MM-DD；失败返回空串。"""
    if ts is None:
        return ""
    try:
        import datetime

        return datetime.datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def now_iso() -> str:
    """当前时间的 ISO 8601（秒级精度）。"""
    import datetime

    return datetime.datetime.now().isoformat(timespec="seconds")
