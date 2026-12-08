# -*- coding: utf-8 -*-
"""结构化提取：联系人 / 群 / 群成员 / 会话 → profile.json + sessions_slim.json。

复用了已验证脚本 extract_profile.py 的逻辑，仅把硬编码路径改为参数，
用 pathlib 统一路径处理。
"""
from __future__ import annotations

import hashlib
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .models import EXIT_STAGE, WrmError, ts2date, write_json

# 单聊会话里「微信官方账号/品牌会话」前缀，归因时跳过（不是真实人脉）
_NON_PERSON_PREFIXES = ("gh_", "brandsession")


class Extractor:
    """从解密库提取结构化 profile。"""

    def extract_profile(self, decrypted_dir: Path, out_dir: Path, max_recent: int = 12) -> Dict[str, Any]:
        """从解密目录提取 profile 并写出 profile.json 与 sessions_slim.json。

        Args:
            decrypted_dir: 解密后的数据库目录。
            out_dir: 输出目录（写入 profile.json / sessions_slim.json）。
            max_recent: 每个会话保留的最近消息数。

        Returns:
            完整的 profile 字典。
        """
        decrypted_dir = Path(decrypted_dir)
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        contact_db = decrypted_dir / "contact" / "contact.db"
        if not contact_db.exists():
            raise WrmError(EXIT_STAGE, f"未找到联系人库：{contact_db}")

        con = sqlite3.connect(str(contact_db))
        con.row_factory = sqlite3.Row
        try:
            contacts = self.extract_contacts(con)
            rooms = self.extract_rooms(con)
            room_members = self.extract_room_members(con, contacts)
        finally:
            con.close()

        sessions, slim, stats = self.extract_sessions(
            decrypted_dir / "session" / "session.db",
            decrypted_dir / "message" / "message_0.db",
            contacts,
            room_members,
            max_recent,
        )

        profile: Dict[str, Any] = {
            "contacts": contacts,
            "username_to_contact": self._username_to_contact(contacts),
            "rooms": rooms,
            "room_members": room_members,
            "sessions": sessions,
            "stats": {
                "n_contacts": len(contacts),
                "n_rooms": len(rooms),
                "n_sessions": len(sessions),
                "n_msg_tables": stats.get("n_msg_tables", 0),
                "total_messages": stats.get("total_messages", 0),
            },
        }
        write_json(out_dir / "profile.json", profile)
        write_json(out_dir / "sessions_slim.json", slim)
        return profile

    # ---------------------------------------------------------------- 联系人
    def extract_contacts(self, con: sqlite3.Connection) -> List[Dict[str, Any]]:
        """提取 contact 表（delete_flag=0）原始行。"""
        try:
            rows = con.execute("select * from contact where delete_flag=0").fetchall()
        except sqlite3.Error:
            # 无 delete_flag 字段的变体库：回退为不带条件的全量查询；
            # 库损坏/非 SQLite 时再次失败，返回空列表由上层兜底。
            try:
                rows = con.execute("select * from contact").fetchall()
            except sqlite3.Error:
                return []
        return [dict(r) for r in rows]

    @staticmethod
    def _username_to_contact(contacts: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """构建 username -> 展示信息映射。"""
        out: Dict[str, Dict[str, Any]] = {}
        for c in contacts:
            out[c["username"]] = {
                "username": c["username"],
                "remark": c.get("remark") or "",
                "nickname": c.get("nick_name") or "",
                "alias": c.get("alias") or "",
                "description": c.get("description") or "",
                "local_type": c.get("local_type"),
            }
        return out

    # ---------------------------------------------------------------- 群
    def extract_rooms(self, con: sqlite3.Connection) -> List[Dict[str, Any]]:
        """提取群 chat_room + 公告。"""
        rooms: List[Dict[str, Any]] = []
        try:
            room_rows = con.execute("select * from chat_room").fetchall()
        except sqlite3.Error:
            return rooms
        for r in room_rows:
            u = r["username"]
            announcement = ""
            try:
                info = con.execute(
                    "select announcement_ from chat_room_info_detail where username_=?",
                    (u,),
                ).fetchone()
                if info:
                    announcement = info["announcement_"] or ""
            except sqlite3.Error:
                # 库中无 chat_room_info_detail 表或字段缺失时，公告留空
                announcement = ""
            rooms.append(
                {
                    "username": u,
                    "owner": r["owner"] or "",
                    "announcement": announcement,
                }
            )
        return rooms

    def extract_room_members(
        self, con: sqlite3.Connection, contacts: List[Dict[str, Any]]
    ) -> Dict[str, List[str]]:
        """提取群成员：chatroom_member 的 room_id/member_id 经 contact.id 映射为 username。"""
        id_to_username = {c["id"]: c["username"] for c in contacts if "id" in c}
        room_members: Dict[str, List[str]] = defaultdict(list)
        try:
            rows = con.execute("select room_id, member_id from chatroom_member").fetchall()
        except sqlite3.Error:
            return {}
        for r in rows:
            rid = r["room_id"]
            mid = r["member_id"]
            u = id_to_username.get(rid)
            if u:
                room_members[u].append(id_to_username.get(mid, str(mid)))
        return dict(room_members)

    # ---------------------------------------------------------------- 会话
    def extract_sessions(
        self,
        session_db: Path,
        message_db: Path,
        contacts: List[Dict[str, Any]],
        room_members: Dict[str, List[str]],
        max_recent: int = 12,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, int]]:
        """提取会话并统计消息；返回 (sessions, slim, stats)。"""
        username_to_contact = self._username_to_contact(contacts)

        sessions: List[Dict[str, Any]] = []
        if session_db.exists():
            sc = sqlite3.connect(str(session_db))
            sc.row_factory = sqlite3.Row
            try:
                sessions = [dict(r) for r in sc.execute("select * from SessionTable").fetchall()]
            except sqlite3.Error:
                sessions = []
            finally:
                sc.close()

        msg_tables: List[str] = []
        mc: sqlite3.Connection | None = None
        if message_db.exists():
            mc = sqlite3.connect(str(message_db))
            try:
                msg_tables = [
                    t[0]
                    for t in mc.execute(
                        "select name from sqlite_master where type='table' and name like 'Msg\\_%' escape '\\'"
                    ).fetchall()
                ]
            except sqlite3.Error:
                msg_tables = []
        table_set = set(msg_tables)

        def _msg_count(table: str) -> int:
            if table not in table_set or mc is None:
                return 0
            try:
                return mc.execute(f'select count(*) from "{table}"').fetchone()[0]
            except sqlite3.Error:
                return 0

        def _recent(table: str, n: int) -> List[Dict[str, Any]]:
            if table not in table_set or mc is None:
                return []
            try:
                rows = mc.execute(
                    f'select create_time, real_sender_id, local_type, message_content, source '
                    f'from "{table}" order by create_time desc limit {int(n)}'
                ).fetchall()
            except sqlite3.Error:
                return []
            out: List[Dict[str, Any]] = []
            for ts, sid, ltype, content, source in rows:
                out.append(
                    {
                        "time": ts,
                        "sender_id": sid,
                        "type": ltype,
                        "content": (content or "")[:500],
                        "source": (source or "")[:200],
                    }
                )
            return out

        total_messages = 0
        for s in sessions:
            u = s["username"]
            table = "Msg_" + hashlib.md5(u.encode("utf-8")).hexdigest()
            s["msg_table"] = table
            s["msg_count"] = _msg_count(table)
            s["recent"] = _recent(table, max_recent)
            total_messages += s["msg_count"]
        if mc is not None:
            mc.close()

        # 精简会话清单
        slim: List[Dict[str, Any]] = []
        for s in sorted(sessions, key=lambda x: -(x.get("msg_count") or 0)):
            u = s["username"]
            c = username_to_contact.get(u, {})
            is_room = u.endswith("@chatroom")
            slim.append(
                {
                    "username": u,
                    "name": c.get("remark") or c.get("nickname") or u,
                    "remark": c.get("remark", ""),
                    "nickname": c.get("nickname", ""),
                    "is_room": is_room,
                    "type": s.get("type"),
                    "msg_count": s.get("msg_count", 0),
                    "last_date": ts2date(s.get("sort_timestamp", 0)),
                    "summary": (s.get("summary") or "")[:200],
                    "member_count": len(room_members.get(u, [])) if is_room else 0,
                    "members": room_members.get(u, [])[:40] if is_room else [],
                }
            )

        stats = {
            "n_msg_tables": len(msg_tables),
            "total_messages": total_messages,
        }
        return sessions, slim, stats
