# -*- coding: utf-8 -*-
"""通用品类/角色/公司/手机/证据 词典与规则函数。

内置一套「通用」词典，覆盖常见人脉/资源维度（供应链/制造、电子/硬件、
软件/AI、投资/金融、医疗/健康、教育/学术、法律/合规、渠道/贸易/出海、
媒体/品牌、设计/创意、政府/机构/社群 等）。

行业专属词（如某品牌、客户、物料型号）不写进代码，一律通过
config.yaml 的 dictionaries 配置补充（见 config.example.yaml 注释示例）。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 通用品类词典：{ 品类名: {strong: 强信号词, weak: 弱信号词} }
# strong=3 分，weak=1 分（见 cat_scores）。
# ---------------------------------------------------------------------------
DEFAULT_CATEGORIES: Dict[str, Dict[str, List[str]]] = {
    "供应链/制造": {
        "strong": ["供应链", "供应商", "工厂", "厂家", "制造", "代工", "采购", "验厂", "OEM", "ODM", "源头工厂"],
        "weak": ["生产", "加工", "组装", "量产", "打样", "模具", "集采"],
    },
    "电子/硬件": {
        "strong": ["芯片", "模组", "电路板", "PCB", "传感器", "硬件", "单片机", "MCU", "蓝牙", "射频", "嵌入式"],
        "weak": ["电子", "器件", "焊接", "元器件", "板卡"],
    },
    "软件/互联网/AI": {
        "strong": ["软件", "算法", "人工智能", "大模型", "互联网", "SaaS", "小程序", "机器学习"],
        "weak": ["开发", "程序", "数据", "云计算", "App"],
    },
    "投资/金融": {
        "strong": ["投资", "融资", "基金", "资本", "股权", "尽调", "估值", "路演", "创投", "天使轮"],
        "weak": ["金融", "理财", "证券", "股票", "风投"],
    },
    "医疗/健康": {
        "strong": ["医疗", "医院", "医生", "药品", "器械", "健康", "临床", "诊断", "诊疗"],
        "weak": ["保健", "养生", "体检", "康复"],
    },
    "教育/学术": {
        "strong": ["大学", "教授", "学院", "研究院", "校友", "博士", "硕士", "导师"],
        "weak": ["课程", "培训", "学习", "讲师"],
    },
    "法律/合规": {
        "strong": ["律师", "法务", "法律", "合规", "诉讼", "仲裁", "知识产权"],
        "weak": ["律所", "公证", "合同"],
    },
    "媒体/品牌/营销": {
        "strong": ["品牌", "营销", "公关", "广告", "媒体", "市场推广", "新媒体"],
        "weak": ["宣传", "推广", "运营", "文案"],
    },
    "渠道/贸易/出海": {
        "strong": ["渠道", "经销商", "贸易", "跨境电商", "出海", "亚马逊", "众筹", "海外仓", "外贸"],
        "weak": ["零售", "电商", "分销", "代理商"],
    },
    "设计/创意": {
        "strong": ["工业设计", "产品设计", "平面设计", "UI", "UX", "创意设计"],
        "weak": ["设计", "艺术", "视觉", "原型"],
    },
    "政府/机构/社群": {
        "strong": ["政府", "协会", "联盟", "商会", "孵化器", "产业园", "社群", "行业协会"],
        "weak": ["机构", "组织", "俱乐部", "园区"],
    },
}

# ---------------------------------------------------------------------------
# 通用角色规则：[(角色名, [身份信号词, ...]), ...]，按优先级从上到下，命中即取。
# ---------------------------------------------------------------------------
DEFAULT_ROLE_RULES: List[Tuple[str, List[str]]] = [
    ("医生/医疗", ["医生", "主任医师", "副主任医师", "主治", "医师", "医院", "诊所", "护士", "护理"]),
    ("律师/法务", ["律师", "法务", "律所", "法律", "合规", "诉讼"]),
    ("投资人/机构", ["投资", "资本", "基金", "融资", "创投", "天使", "投行", "FA", "VC", "LP", "股权"]),
    ("供应链/采购", ["供应商", "供应链", "采购", "代工", "ODM", "OEM", "厂家", "工厂", "验厂", "供货"]),
    ("工程师/技术", ["工程师", "架构师", "技术总监", "CTO", "程序员", "研发", "开发", "算法"]),
    ("创始人/企业家", ["创始人", "联合创始人", "CEO", "总裁", "董事长", "总经理", "合伙人", "老板"]),
    ("销售/渠道/市场", ["销售", "渠道", "市场", "商务", "BD", "营销", "经销商", "贸易", "客户经理"]),
    ("设计/创意", ["设计师", "设计总监", "创意", "工业设计", "艺术", "视觉"]),
    ("教师/学者", ["教授", "老师", "研究员", "导师", "院长", "校长", "学者", "讲师"]),
    ("校友", ["校友"]),
    ("政府/机构/协会", ["政府", "协会", "联盟", "商会", "机构", "孵化器", "产业园"]),
]

# 证据清洗信号词：只保留含这些词的聊天证据片段（通用资源信号）。
DEFAULT_SIGNAL_KEYWORDS: List[str] = [
    "公司", "工厂", "供应商", "供应", "合作", "对接", "资源", "介绍",
    "投资", "融资", "基金", "股权", "尽调", "资本",
    "采购", "报价", "价格", "样品", "规格", "交期", "量产",
    "技术", "方案", "开发", "产品", "设计",
    "医院", "医生", "医疗", "健康",
    "律师", "法律", "合规",
    "教授", "校友", "学校", "大学",
    "渠道", "销售", "客户", "品牌", "市场", "出海",
]

# 「供应链」类目（默认）：用于 supply_score 计算与供应链联系人筛选。
DEFAULT_SUPPLY_CATEGORIES: List[str] = ["供应链/制造", "电子/硬件"]

# 参与综合评分 priority_score 的类目；空 = 全部类目。
DEFAULT_PRIORITY_CATEGORIES: List[str] = []

# 公司提取（保守：命中公司后缀词）
COMPANY_RE = re.compile(
    r"[\u4e00-\u9fa5A-Za-z0-9（）()]{2,20}?"
    r"(?:公司|科技|电子|影像|智能|实业|集团|股份|有限|医疗|健康|光学|声学|模具|制造|"
    r"通信|半导体|新能源|机器人|实验室|研究院|律所|事务所)"
)

# 中国大陆手机号提取
PHONE_RE = re.compile(r"1[3-9]\d{9}")


class Dictionaries:
    """通用词典容器 + 规则函数。"""

    def __init__(
        self,
        categories: Dict[str, Dict[str, List[str]]],
        role_rules: List[Tuple[str, List[str]]],
        signal_keywords: List[str],
        supply_categories: List[str],
        priority_categories: List[str],
    ) -> None:
        self.categories = categories
        self.role_rules = role_rules
        self.signal_keywords = signal_keywords
        self.supply_categories = supply_categories
        # 空 = 全部类目参与评分
        self.priority_categories = priority_categories or list(categories.keys())

        # 预编译正则
        self._cat_re: Dict[str, re.Pattern] = {}
        self._strong_re: Dict[str, re.Pattern] = {}
        for c, cfg in categories.items():
            words = cfg.get("strong", []) + cfg.get("weak", [])
            if words:
                self._cat_re[c] = re.compile("|".join(re.escape(w) for w in words), re.I)
            strong = cfg.get("strong", [])
            if strong:
                self._strong_re[c] = re.compile("|".join(re.escape(w) for w in strong), re.I)

    # ---------------------------------------------------------------- 工厂
    @classmethod
    def merge(cls, cfg_dict: Optional[Dict[str, Any]]) -> "Dictionaries":
        """把内置默认词典与 config.dictionaries 合并，构造新实例。

        - categories：按品类名合并，覆盖 strong/weak，新增品类；
        - role_rules：用户规则**前插**（优先级更高）；
        - signal_keywords：追加；
        - supply_categories / priority_categories：有则整体覆盖。
        """
        categories: Dict[str, Dict[str, List[str]]] = {
            c: {"strong": list(v.get("strong", [])), "weak": list(v.get("weak", []))}
            for c, v in DEFAULT_CATEGORIES.items()
        }
        role_rules: List[Tuple[str, List[str]]] = [
            (r, list(kws)) for r, kws in DEFAULT_ROLE_RULES
        ]
        signal_keywords = list(DEFAULT_SIGNAL_KEYWORDS)
        supply_categories = list(DEFAULT_SUPPLY_CATEGORIES)
        priority_categories = list(DEFAULT_PRIORITY_CATEGORIES)

        cfg = cfg_dict or {}
        for c, v in (cfg.get("categories") or {}).items():
            existing = categories.setdefault(str(c), {"strong": [], "weak": []})
            if isinstance(v, dict):
                if "strong" in v:
                    existing["strong"] = [str(x) for x in (v.get("strong") or [])]
                if "weak" in v:
                    existing["weak"] = [str(x) for x in (v.get("weak") or [])]

        for rule in (cfg.get("role_rules") or []):
            if isinstance(rule, (list, tuple)) and len(rule) >= 2:
                role_rules.insert(0, (str(rule[0]), [str(k) for k in rule[1]]))

        signal_keywords.extend(str(k) for k in (cfg.get("signal_keywords") or []))
        if "supply_categories" in cfg:
            supply_categories = [str(x) for x in (cfg.get("supply_categories") or [])]
        if "priority_categories" in cfg:
            priority_categories = [str(x) for x in (cfg.get("priority_categories") or [])]

        return cls(categories, role_rules, signal_keywords, supply_categories, priority_categories)

    def keyword_map(self) -> Dict[str, List[str]]:
        """返回 {品类名: strong+weak 词表}，供扫描阶段使用。"""
        return {c: cfg.get("strong", []) + cfg.get("weak", []) for c, cfg in self.categories.items()}

    # ---------------------------------------------------------------- 评分
    def cat_scores(self, text: Optional[str], cap: int = 3) -> Dict[str, int]:
        """对一段文本打分：每个品类 strong 命中计 3，weak 命中计 1，封顶 cap。"""
        out: Dict[str, int] = {}
        t = text or ""
        for c in self.categories:
            all_re = self._cat_re.get(c)
            strong_re = self._strong_re.get(c)
            if all_re is None:
                continue
            strong = len(strong_re.findall(t)) if strong_re else 0
            allm = len(all_re.findall(t))
            if allm:
                out[c] = min(cap, strong * 3 + (allm - strong) * 1)
        return out

    @staticmethod
    def top_cats(scores: Dict[str, int], k: int = 4) -> List[Tuple[str, int]]:
        """按分值取前 k 个品类。"""
        return sorted(scores.items(), key=lambda x: -x[1])[:k]

    # ---------------------------------------------------------------- 角色
    def pick_role(self, text: Optional[str], company: str = "") -> str:
        """从文本中挑角色（按 role_rules 优先级命中即取）；无命中但识别出公司则归为
        「公司/企业」，否则「个人/其他」。"""
        if text:
            for role, kws in self.role_rules:
                for kw in kws:
                    if self._kw_match(text, kw):
                        return role
        if company:
            return "公司/企业"
        return "个人/其他"

    @staticmethod
    def _kw_match(text: str, kw: str) -> bool:
        """关键词匹配：中文用子串，ASCII 用词边界（避免 CEO/VC 误伤普通词）。"""
        if not text or not kw:
            return False
        if kw.isascii():
            return re.search(r"(?<![A-Za-z0-9])" + re.escape(kw) + r"(?![A-Za-z0-9])", text, re.I) is not None
        return kw in text

    # ---------------------------------------------------------------- 公司
    @staticmethod
    def pick_company(text: Optional[str]) -> str:
        """从文本中保守提取公司名；无则空串。"""
        if not text:
            return ""
        m = COMPANY_RE.search(text)
        return m.group(0) if m else ""

    # ---------------------------------------------------------------- 手机
    @staticmethod
    def pick_phone(*texts: Optional[str]) -> str:
        """按优先级从多个文本中提取中国大陆手机号；无则空串。"""
        for t in texts:
            if not t:
                continue
            m = PHONE_RE.search(t)
            if m:
                return m.group(0)
        return ""

    # ---------------------------------------------------------------- 证据
    def clean_evidence(self, ev_list: List[Any]) -> List[Dict[str, str]]:
        """证据清洗：只保留含信号词的消息，最多 2 条，截断到 120 字。"""
        out: List[Dict[str, str]] = []
        for e in ev_list or []:
            txt = (e.get("text") or "") if isinstance(e, dict) else str(e)
            if not txt:
                continue
            if any(kw in txt for kw in self.signal_keywords):
                date = e.get("date", "") if isinstance(e, dict) else ""
                out.append({"date": date, "text": txt[:120]})
            if len(out) >= 2:
                break
        return out
