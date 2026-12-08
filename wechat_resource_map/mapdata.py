# -*- coding: utf-8 -*-
"""生成资源地图数据 → resource_map_data.js（window.RESOURCE_MAP = {...}）。

复用已验证脚本 build_resource_map.py 的组装逻辑：
- 人脉（people）：从 all_contacts 筛选真实人脉、剔除内部名单，补角色/公司/手机/证据；
- 群（groups）：从 good_groups 组装，群名缺失时回退 contact.db 的 @chatroom 昵称；
- 内部团队（internal）与事件档案（events）来自 config，单列展示。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Dict, List

from .dictionaries import Dictionaries
from .models import now_iso


class MapBuilder:
    """资源地图构建器。"""

    def build(
        self,
        resource_data: Dict[str, Any],
        profile: Dict[str, Any],
        decrypted_dir: Path,
        internal_members: Dict[str, str],
        events: List[Dict[str, Any]],
        dicts: Dictionaries,
    ) -> Dict[str, Any]:
        """把 resource_data + profile 组装为资源地图结构（window.RESOURCE_MAP）。"""
        utc = profile.get("username_to_contact", {})
        room_name = self._load_room_names(decrypted_dir)

        internal_usernames = {m.get("username") for m in resource_data.get("internal_members", []) if m.get("username")}
        internal_usernames |= {str(k) for k in (internal_members or {}).keys()}

        people = self._build_people(resource_data, utc, internal_usernames, dicts)
        groups = self._build_groups(resource_data, room_name)

        internal = []
        for m in resource_data.get("internal_members", []):
            internal.append(
                {
                    "name": m.get("name") or m.get("remark") or m.get("nickname") or "",
                    "role": m.get("internal_role") or "",
                    "note": (m.get("description") or "")[:80],
                }
            )

        role_count: Dict[str, int] = {}
        for x in people:
            role_count[x["role"]] = role_count.get(x["role"], 0) + 1
        cat_count: Dict[str, int] = {}
        for x in people:
            for c in x.get("cats", []):
                cat_count[c] = cat_count.get(c, 0) + 1

        roles = [r for r, _ in dicts.role_rules] + ["公司/企业", "个人/其他"]

        return {
            "meta": {
                "generated": now_iso(),
                "n_people": len(people),
                "n_groups": len(groups),
                "n_internal": len(internal),
                "n_db_records": len(resource_data.get("all_contacts", [])),
            },
            "categories": sorted(cat_count.keys()),
            "roles": roles,
            "people": people,
            "groups": groups,
            "internal": internal,
            "events": events or [],
            "stats": {"role_count": role_count, "cat_count": cat_count},
        }

    # ---------------------------------------------------------------- 人脉
    def _build_people(
        self,
        rd: Dict[str, Any],
        utc: Dict[str, Dict[str, Any]],
        internal_usernames: set,
        dicts: Dictionaries,
    ) -> List[Dict[str, Any]]:
        people: List[Dict[str, Any]] = []
        for c in rd.get("all_contacts", []):
            if not c.get("is_valid"):
                continue
            u = c.get("username", "")
            if c.get("is_internal") or u in internal_usernames:
                continue

            cu = utc.get(u, {})
            remark = c.get("remark") or cu.get("remark") or ""
            nick = c.get("nickname") or cu.get("nickname") or ""
            desc = c.get("description") or cu.get("description") or ""
            alias = cu.get("alias") or ""
            name = remark or nick or alias or u

            blob = " ".join([remark, nick, desc, alias])
            company = dicts.pick_company(remark + " " + nick)
            role = dicts.pick_role(blob, company)
            phone = dicts.pick_phone(alias, desc, remark, nick)

            src_groups = [g for g in (c.get("groups") or []) if g and "@chatroom" not in g]
            people.append(
                {
                    "name": name,
                    "nick": nick,
                    "alias": alias,
                    "role": role,
                    "cats": c.get("cats") or [],
                    "company": company,
                    "phone": phone,
                    "groups": src_groups[:6],
                    "group_count": c.get("group_count") or 0,
                    "last_active": c.get("last_active") or "",
                    "evidence": dicts.clean_evidence(c.get("evidence") or []),
                }
            )
        return people

    # ---------------------------------------------------------------- 群
    @staticmethod
    def _build_groups(rd: Dict[str, Any], room_name: Dict[str, str]) -> List[Dict[str, Any]]:
        groups = []
        for g in rd.get("good_groups", []):
            u = g.get("username", "")
            nm = g.get("name") or ""
            if "@chatroom" in nm or not nm:
                nm = room_name.get(u, "")
            groups.append(
                {
                    "name": nm,
                    "username": u,
                    "cats": g.get("cats") or [],
                    "member_count": g.get("member_count") or 0,
                    "msg_count": g.get("msg_count") or 0,
                    "last_date": g.get("last_date") or "",
                    "key_members": g.get("key_members") or [],
                    "summary": (g.get("summary") or "")[:80],
                    "evidence": [t[:120] for t in (g.get("evidence") or [])[:3]],
                }
            )
        return groups

    # ---------------------------------------------------------------- 工具
    @staticmethod
    def _load_room_names(decrypted_dir: Path) -> Dict[str, str]:
        """从 contact.db 读取 @chatroom 的 nick_name 作为群名回退。"""
        room_name: Dict[str, str] = {}
        cdb = Path(decrypted_dir) / "contact" / "contact.db"
        if not cdb.exists():
            return room_name
        try:
            con = sqlite3.connect(str(cdb))
            rows = con.execute(
                "select username, nick_name from contact where username like '%@chatroom'"
            ).fetchall()
            con.close()
        except sqlite3.Error:
            return room_name
        for u, nn in rows:
            if nn:
                room_name[u] = nn
        return room_name
