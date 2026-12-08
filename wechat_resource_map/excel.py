# -*- coding: utf-8 -*-
"""可选 xlsx 导出（P2，惰性 import openpyxl）。

仅当 export.excel=true 时由 pipeline 调用；openpyxl 未安装会给出友好报错。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict

from .models import EXIT_STAGE, WrmError

# Excel 单元格不允许的控制字符
_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class ExcelExporter:
    """Excel 导出器。"""

    def write_excel(self, resource_data: Dict[str, Any], out_path: Path) -> None:
        """把 resource_data 导出为多 sheet 的 xlsx。"""
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Alignment, Font, PatternFill
            from openpyxl.utils import get_column_letter
        except ImportError as exc:  # pragma: no cover
            raise WrmError(
                EXIT_STAGE,
                "导出 Excel 需要 openpyxl，请执行：pip install openpyxl",
            ) from exc

        wb = Workbook()
        hdr_fill = PatternFill("solid", fgColor="1F4E79")
        hdr_font = Font(color="FFFFFF", bold=True)

        def safe(v: Any) -> Any:
            if isinstance(v, str):
                return _ILLEGAL_RE.sub("", v)
            return v

        def sheet(title: str, headers: list, rows: list, widths: list | None = None) -> None:
            ws = wb.create_sheet(title)
            ws.append([safe(h) for h in headers])
            for cell in ws[1]:
                cell.fill = hdr_fill
                cell.font = hdr_font
                cell.alignment = Alignment(vertical="center")
            for r in rows:
                ws.append([safe(v) for v in r])
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for i, w in enumerate(widths or [16] * len(headers), 1):
                ws.column_dimensions[get_column_letter(i)].width = w

        wb.remove(wb.active)
        m = resource_data.get("meta", {})
        sheet(
            "00_概览",
            ["指标", "数值"],
            [
                ["数据库记录数(含群成员缓存)", m.get("n_db_records", 0)],
                ["真实人脉数(有备注/聊过/单聊)", m.get("n_valid_people", 0)],
                ["内部名单(已剥离)", m.get("n_internal", 0)],
                ["微信群总数", m.get("n_rooms", 0)],
                ["会话总数", m.get("n_sessions", 0)],
                ["聊天消息总数", m.get("total_messages", 0)],
                ["已扫描文本消息", m.get("scanned_text_messages", 0)],
                ["关键词命中消息", m.get("hit_messages", 0)],
                ["有命中的会话数", m.get("sessions_with_hits", 0)],
                ["重点联系人(评分>=3)", m.get("n_key_contacts", 0)],
                ["重点微信群", m.get("n_good_groups", 0)],
                ["生成时间", m.get("generated", "")],
                [
                    "说明",
                    "数据库记录数≠好友数：微信把加过的所有群成员都写入本地库（大量是未加好友的群成员缓存）。"
                    "本表只分析『真实人脉』(有备注/有聊天/有过单聊)。评分为规则化打分，需人工复核。",
                ],
            ],
            [26, 90],
        )

        kc = resource_data.get("key_contacts", [])
        sheet(
            "01_重点联系人",
            ["等级", "姓名/备注", "微信昵称", "分类", "综合评分", "命中消息数", "最近活跃", "所在群数", "代表群", "资源证据"],
            [
                [
                    x.get("tier", ""),
                    x.get("name", ""),
                    x.get("nickname", ""),
                    " / ".join(x.get("cats", [])),
                    x.get("priority_score", 0),
                    x.get("hit_count", 0),
                    x.get("last_active", ""),
                    x.get("group_count", 0),
                    " / ".join((x.get("groups") or [])[:3]),
                    " || ".join(e.get("text", "") for e in (x.get("evidence") or [])[:3]),
                ]
                for x in kc
            ],
            [8, 26, 24, 30, 11, 12, 13, 10, 34, 80],
        )

        gg = resource_data.get("good_groups", [])
        sheet(
            "02_重点微信群",
            ["等级", "群名称", "分类", "价值分", "成员数", "消息数", "最近活跃", "命中数", "关键成员", "群摘要", "证据"],
            [
                [
                    g.get("tier", ""),
                    g.get("name", ""),
                    " / ".join(g.get("cats", [])),
                    g.get("value", 0),
                    g.get("member_count", 0),
                    g.get("msg_count", 0),
                    g.get("last_date", ""),
                    g.get("hit_count", 0),
                    " / ".join((g.get("key_members") or [])[:8]),
                    g.get("summary", ""),
                    " || ".join((g.get("evidence") or [])[:3]),
                ]
                for g in gg
            ],
            [8, 34, 30, 10, 10, 10, 13, 10, 50, 40, 80],
        )

        ag = sorted(resource_data.get("all_groups", []), key=lambda g: -(g.get("msg_count") or 0))[:200]
        sheet(
            "03_全部群_按活跃度",
            ["群名称", "分类", "价值分", "成员数", "消息数", "最近活跃", "命中数", "关键成员"],
            [
                [
                    g.get("name", ""),
                    " / ".join(g.get("cats", [])),
                    g.get("value", 0),
                    g.get("member_count", 0),
                    g.get("msg_count", 0),
                    g.get("last_date", ""),
                    g.get("hit_count", 0),
                    " / ".join((g.get("key_members") or [])[:6]),
                ]
                for g in ag
            ],
            [38, 30, 10, 10, 10, 13, 10, 50],
        )

        internal = resource_data.get("internal_members", [])
        if internal:
            sheet(
                "04_内部名单_非外部资源",
                ["姓名", "角色/分工", "聊天命中数", "备注"],
                [
                    [x.get("name", ""), x.get("internal_role", ""), x.get("hit_count", 0), "已从外部资源清单中剥离"]
                    for x in internal
                ],
                [16, 80, 12, 24],
            )

        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        wb.save(str(out_path))
