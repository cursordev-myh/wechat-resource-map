# -*- coding: utf-8 -*-
"""资源分析：联系人/群 分类、评分、分级 → resource_data.json。

复用了已验证脚本 analyze_resources.py 的规则化打分思路：
- 联系人评分 = 资料文本 + 聊天命中品类 + 所在群性质 三路叠加；
- 真实人脉 = 有备注 / 有聊天证据 / 有过单聊；
- 内部名单从外部资源中剥离、单列；
- S/A/B/C 分级与「重点联系人/重点群」筛选。
"""
from __future__ import annotations

import collections
import datetime
import math
from typing import Any, Dict, List

from .dictionaries import Dictionaries

# 单聊里不算「真实人脉」的官方账号前缀
_NON_PERSON_PREFIXES = ("gh_", "brandsession")


class Analyzer:
    """资源分析器。"""

    def analyze(
        self,
        profile: Dict[str, Any],
        slim: List[Dict[str, Any]],
        hits: Dict[str, Any],
        internal_members: Dict[str, str],
        dicts: Dictionaries,
        self_wxid: str = "",
    ) -> Dict[str, Any]:
        """分析 profile + slim + hits，返回 resource_data 结构。"""
        t0 = datetime.datetime.now()

        contacts = profile.get("contacts", [])
        rooms = profile.get("rooms", [])
        room_members = profile.get("room_members", {})
        sess_by_user = {s["username"]: s for s in slim}

        internal_by_user: Dict[str, str] = {str(k): str(v) for k, v in (internal_members or {}).items()}

        # 强信号：与真实账号有过单聊（非官方账号）
        single_set = {
            s["username"]
            for s in slim
            if not s.get("is_room") and not s["username"].startswith(_NON_PERSON_PREFIXES)
        }

        # username -> 所在群 反查索引
        room_of: Dict[str, List[str]] = collections.defaultdict(list)
        for room, members in room_members.items():
            for m in members:
                room_of[m].append(room)

        # 命中按发送者 username 聚合（正确归因）
        hits_by_user: Dict[str, List[Dict[str, Any]]] = collections.defaultdict(list)
        for u, sd in (hits.get("sessions") or {}).items():
            for h in sd.get("hits", []):
                su = h.get("sender_user")
                if not su:
                    continue
                hits_by_user[su].append(
                    dict(h, session=u, session_name=sess_by_user.get(u, {}).get("name", ""))
                )

        supply_cats = set(dicts.supply_categories)
        priority_cats = set(dicts.priority_categories)

        # ------------------------------------------------------------ 群分类
        group_results: List[Dict[str, Any]] = []
        for sd in slim:
            if not sd.get("is_room"):
                continue
            u = sd["username"]
            name = sd.get("name") or sd.get("nickname") or u
            summary = sd.get("summary") or ""
            hitrows = (hits.get("sessions") or {}).get(u, {}).get("hits", [])
            hit_text = " ".join(h["content"] for h in hitrows[:80])
            name_sc = dicts.cat_scores(name + " " + summary, cap=4)
            hit_sc = dicts.cat_scores(hit_text, cap=4)
            sc = {c: name_sc.get(c, 0) * 2 + hit_sc.get(c, 0) for c in dicts.categories}
            tc = dicts.top_cats(sc, 5)
            supply_score = sum(v for c, v in tc if c in supply_cats)

            mc = sd.get("msg_count", 0)
            activity = math.log10(mc + 1)
            last = sd.get("last_date", "")
            recency = self._recency(last, t0)
            value = round(supply_score * 2 + activity * 2 + recency * 2, 1)

            group_results.append(
                {
                    "username": u,
                    "name": name,
                    "member_count": sd.get("member_count", 0),
                    "msg_count": mc,
                    "last_date": last,
                    "summary": self._clean_snippet(summary, 80),
                    "cats": [c for c, _ in tc],
                    "scores": sc,
                    "supply_score": supply_score,
                    "value": value,
                    "evidence": [self._clean_snippet(h["content"], 110) for h in hitrows[:5]],
                    "hit_count": len(hitrows),
                    "members": sd.get("members", []),
                }
            )

        # ------------------------------------------------------------ 联系人分类
        contact_results: List[Dict[str, Any]] = []
        for c in contacts:
            name = self._display_name(c)
            pt = self._text_of(c)
            psc = dicts.cat_scores(pt, cap=3)

            hs = hits_by_user.get(c["username"], [])
            hcatcnt: Dict[str, int] = collections.Counter()
            for h in hs:
                for cat in h.get("cats", []):
                    hcatcnt[cat] += 1
            hsc = {cat: min(7, 0.5 * math.sqrt(n)) for cat, n in hcatcnt.items()}

            # 所在群信号（封顶 2.5）
            gsc: Dict[str, float] = {}
            for room in room_of.get(c["username"], []):
                g = next((x for x in group_results if x["username"] == room), None)
                if not g:
                    continue
                for cat in g["cats"][:2]:
                    gsc[cat] = gsc.get(cat, 0.0) + 0.3
                if supply_cats and any(cat in supply_cats for cat in g["cats"]):
                    first_supply = sorted(supply_cats)[0]
                    gsc[first_supply] = gsc.get(first_supply, 0.0) + 0.15
            gsc = {k: min(2.5, v) for k, v in gsc.items() if k}

            total: Dict[str, float] = collections.Counter()
            for src in (psc, hsc, gsc):
                for k, v in src.items():
                    total[k] += v

            username = c["username"]
            # 本人不入资源清单
            if self_wxid and username == self_wxid:
                total = collections.Counter()

            is_valid = bool(c.get("remark")) or len(hs) > 0 or username in single_set
            if self_wxid and username == self_wxid:
                is_valid = False

            is_internal = username in internal_by_user
            if is_internal:
                total = collections.Counter()  # 内部成员不参与外部资源评分

            tc = dicts.top_cats(total, 5)
            supply_score = sum(v for k, v in tc if k in supply_cats)
            priority_score = sum(v for k, v in tc if k in priority_cats)

            evid: List[Dict[str, str]] = []
            for h in sorted(hs, key=lambda x: -(x.get("ts") or 0))[:4]:
                evid.append(
                    {
                        "date": h.get("date", ""),
                        "session": h.get("session_name", ""),
                        "text": self._clean_snippet(h["content"], 120),
                    }
                )

            last_active = ""
            if hs:
                last_active = max((h.get("date") or "") for h in hs)

            contact_results.append(
                {
                    "username": username,
                    "id": c.get("id"),
                    "name": name,
                    "remark": c.get("remark") or "",
                    "nickname": c.get("nick_name") or "",
                    "description": self._clean_snippet(c.get("description"), 100),
                    "cats": [k for k, _ in tc],
                    "scores": {k: round(v, 1) for k, v in tc},
                    "supply_score": round(supply_score, 1),
                    "priority_score": round(priority_score, 1),
                    "hit_count": len(hs),
                    "last_active": last_active,
                    "evidence": evid,
                    "is_valid": is_valid,
                    "is_internal": is_internal,
                    "internal_role": internal_by_user.get(username, ""),
                    "groups": [
                        g["name"]
                        for g in group_results
                        if g["username"] in room_of.get(username, [])
                    ][:6],
                    "group_count": len(room_of.get(username, [])),
                }
            )

        # 第二遍：每个群的关键成员（该群内高评分联系人）
        contact_by_user = {x["username"]: x for x in contact_results}
        for g in group_results:
            names = []
            for m in g["members"]:
                cc = contact_by_user.get(m)
                if cc and cc["priority_score"] >= 4 and cc["name"]:
                    names.append((cc["priority_score"], cc["name"]))
            g["key_members"] = [n for _, n in sorted(names, reverse=True)[:12]]

        # ------------------------------------------------------------ 分级筛选
        valid_contacts = [x for x in contact_results if x["is_valid"]]
        internal_list = [x for x in contact_results if x["is_internal"]]
        key_contacts = [
            x for x in valid_contacts if x["priority_score"] >= 3 and not x["is_internal"]
        ]
        key_contacts.sort(key=lambda x: -x["priority_score"])
        supply_contacts = [
            x
            for x in key_contacts
            if (x["supply_score"] >= 1 or any(k in x["cats"] for k in supply_cats))
        ]
        good_groups = [g for g in group_results if g["value"] >= 6 or g["hit_count"] >= 3]
        good_groups.sort(key=lambda g: -g["value"])

        for x in key_contacts:
            x["tier"] = self._tier(x["priority_score"])
        for g in group_results:
            g["tier"] = self._group_tier(g["value"])

        return {
            "meta": {
                "generated": t0.isoformat(timespec="seconds"),
                "n_db_records": len(contacts),
                "n_valid_people": len(valid_contacts),
                "n_contacts": len(contacts),
                "n_rooms": len(rooms),
                "n_sessions": len(slim),
                "total_messages": profile.get("stats", {}).get("total_messages", 0),
                "scanned_text_messages": hits.get("meta", {}).get("total_text_messages", 0),
                "hit_messages": hits.get("meta", {}).get("hit_messages", 0),
                "sessions_with_hits": hits.get("meta", {}).get("sessions_with_hits", 0),
                "n_key_contacts": len(key_contacts),
                "n_supply_contacts": len(supply_contacts),
                "n_good_groups": len(good_groups),
                "n_internal": len(internal_list),
            },
            "internal_members": internal_list,
            "key_contacts": key_contacts,
            "good_groups": good_groups,
            "all_groups": group_results,
            "all_contacts": contact_results,
            "categories": list(dicts.categories.keys()),
        }

    # ---------------------------------------------------------------- 工具
    @staticmethod
    def _display_name(c: Dict[str, Any]) -> str:
        return (c.get("remark") or c.get("nick_name") or c.get("alias") or c.get("username") or "").strip()

    @staticmethod
    def _text_of(c: Dict[str, Any]) -> str:
        return " ".join(
            str(c.get(k) or "") for k in ("remark", "nick_name", "alias", "description")
        )

    @staticmethod
    def _clean_snippet(s: Any, n: int = 110) -> str:
        import re

        s = re.sub(r"^[\w@.\-]+[:：]\s*", "", str(s or ""))
        s = s.replace("\n", " ").replace("\r", " ")
        s = re.sub(r"\s+", " ", s).strip()
        return s[:n]

    @staticmethod
    def _recency(last: str, t0: datetime.datetime) -> float:
        """按最近活跃日期算 recency（0.1 ~ 1.0）。"""
        if not last:
            return 1.0
        try:
            d = datetime.datetime.strptime(last, "%Y-%m-%d")
            days = (t0 - d).days
            return max(0.1, 1 - days / 365)
        except (ValueError, TypeError):
            return 1.0

    @staticmethod
    def _tier(score: float) -> str:
        if score >= 10:
            return "S"
        if score >= 6:
            return "A"
        if score >= 3:
            return "B"
        return "C"

    @staticmethod
    def _group_tier(value: float) -> str:
        if value >= 12:
            return "S"
        if value >= 8:
            return "A"
        if value >= 6:
            return "B"
        return "C"
