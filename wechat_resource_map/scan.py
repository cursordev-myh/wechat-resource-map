# -*- coding: utf-8 -*-
"""聊天全表关键词扫描 + 发送人归因 → message_hits.json。

发送者归因（复用已验证脚本 scan_messages.py 的逻辑）：
群消息正文以 `wxid_xxx:\\n` 前缀嵌入真实发送者；第一遍扫描建立
real_sender_id -> username 映射，第二遍对无前缀消息复用该映射；
单聊消息（非群、非官方账号）在无前缀时近似归因到对方。
"""
from __future__ import annotations

import collections
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import now_iso, ts2date

# 群消息正文里的「发送者前缀」正则：wxid_xxx: / username: 后跟换行
PREFIX_RE = re.compile(r"^([\w@.\-]+):\s*\n")

# 单聊归因时跳过的官方账号前缀
_NON_PERSON_PREFIXES = ("gh_", "brandsession")

# 非法控制字符（用于清洗片段）
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class Scanner:
    """聊天扫描器。"""

    def scan_messages(
        self,
        db_path: Path,
        profile: Dict[str, Any],
        keywords: Dict[str, List[str]],
        max_hits_per_session: int = 500,
    ) -> Dict[str, Any]:
        """扫描 message_0.db 的全部 Msg_* 表，返回 message_hits 结构。

        Args:
            db_path: message_0.db 路径。
            profile: profile.json 内容（含 sessions）。
            keywords: {品类名: [关键词, ...]}。
            max_hits_per_session: 每个会话最多保留的命中消息数。
        """
        t0 = time.time()
        # 会话 username <-> 消息表
        tbl2sess: Dict[str, str] = {}
        sess_by_user: Dict[str, Dict[str, Any]] = {}
        for s in profile.get("sessions", []):
            if s.get("msg_table"):
                tbl2sess[s["msg_table"]] = s.get("username")
            sess_by_user[s["username"]] = s

        # 编译关键词正则（过滤空品类，避免空正则匹配一切）
        cats = {
            c: [w for w in ws if w]
            for c, ws in keywords.items()
        }
        cats = {c: ws for c, ws in cats.items() if ws}
        cat_re = {c: re.compile("|".join(re.escape(w) for w in ws), re.I) for c, ws in cats.items()}
        all_re = re.compile(
            "|".join(re.escape(w) for ws in cats.values() for w in ws), re.I
        ) if cats else None

        try:
            con = sqlite3.connect(str(db_path))
        except sqlite3.Error:
            # db 文件/父目录不可用时，优雅返回空结果而非裸抛
            return self._empty_result(t0)
        try:
            tables = [
                r[0]
                for r in con.execute(
                    "select name from sqlite_master where type='table' and name like 'Msg\\_%' escape '\\'"
                ).fetchall()
            ]
        except sqlite3.Error:
            tables = []
            con.close()
            return self._empty_result(t0)

        hits: Dict[str, List[Dict[str, Any]]] = collections.defaultdict(list)
        total_text = 0
        attributed = 0

        for ti, t in enumerate(tables):
            try:
                rows = list(
                    con.execute(
                        f'select real_sender_id, create_time, message_content from "{t}" '
                        f"where local_type=1 and message_content is not null"
                    ).fetchall()
                )
            except sqlite3.Error:
                continue

            # pass 1：从前缀建立 sid -> username
            sid2user: Dict[str, str] = {}
            for _sid, _ts, content in rows:
                if not isinstance(content, str):
                    continue
                m = PREFIX_RE.match(content)
                if m:
                    sid2user[_sid] = m.group(1)

            sess_u = tbl2sess.get(t)
            is_room = bool(sess_u and sess_u.endswith("@chatroom"))

            # pass 2：关键词命中
            for sid, ts, content in rows:
                if content is None:
                    continue
                if isinstance(content, bytes):
                    content = content.decode("utf-8", errors="ignore")
                if not isinstance(content, str) or not content:
                    continue
                total_text += 1
                if all_re is None or not all_re.search(content):
                    continue

                hit_cats = [c for c, rgx in cat_re.items() if rgx.search(content)]
                pm = PREFIX_RE.match(content)
                sender_user = pm.group(1) if pm else sid2user.get(sid)
                # 单聊：无前缀 → 近似归因到对方
                if not sender_user:
                    sender_user = self.attribute_sender(content, sid, sid2user, sess_u, is_room)
                if sender_user:
                    attributed += 1

                body = content[pm.end():] if pm else content
                m = all_re.search(content)
                a = max(0, (m.start() if m else 0) - 40)
                b = min(len(body), (m.end() if m else 0) + 90)
                snippet = body[a:b].replace("\n", " ").replace("\r", " ")
                snippet = _CTRL_RE.sub("", snippet)

                hits[t].append(
                    {
                        "ts": ts,
                        "date": ts2date(ts),
                        "sender_id": sid,
                        "sender_user": sender_user,
                        "content": snippet,
                        "cats": hit_cats,
                    }
                )
        con.close()

        # 组装按会话聚合的结构
        by_session: Dict[str, Dict[str, Any]] = {}
        for t, rows in hits.items():
            u = tbl2sess.get(t)
            if not u:
                continue
            s = sess_by_user.get(u, {})
            by_session[u] = {
                "username": u,
                "msg_count": s.get("msg_count", 0),
                "hits": rows[:max_hits_per_session],
            }

        return {
            "meta": {
                "scanned_at": now_iso(),
                "total_text_messages": total_text,
                "hit_messages": sum(len(v) for v in hits.values()),
                "attributed_hits": attributed,
                "sessions_with_hits": len(by_session),
                "elapsed_sec": round(time.time() - t0, 1),
            },
            "sessions": by_session,
        }

    def attribute_sender(
        self,
        content: str,
        sid: str,
        sid2user: Dict[str, str],
        sess_u: Optional[str],
        is_room: bool,
    ) -> str:
        """单条消息的发送人归因。

        返回发送者 username；无法归因时返回空串。
        """
        pm = PREFIX_RE.match(content or "")
        if pm:
            return pm.group(1)
        if sid2user.get(sid):
            return sid2user[sid]
        # 单聊：无前缀 → 近似归因到对方（排除官方账号）
        if sess_u and not is_room and not sess_u.startswith(_NON_PERSON_PREFIXES):
            return sess_u
        return ""

    @staticmethod
    def _empty_result(t0: float) -> Dict[str, Any]:
        return {
            "meta": {
                "scanned_at": now_iso(),
                "total_text_messages": 0,
                "hit_messages": 0,
                "attributed_hits": 0,
                "sessions_with_hits": 0,
                "elapsed_sec": round(time.time() - t0, 1),
            },
            "sessions": {},
        }
