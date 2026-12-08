# -*- coding: utf-8 -*-
"""阶段编排 + 断点续跑 + 失败降级。

流水线阶段（顺序固定）：
    decrypt → extract → scan → analyze → mapdata → report → excel

- 每阶段产出落盘文件；已存在且未 --force 则跳过（断点续跑）；
- --from <阶段> 从指定阶段续跑，--stage <阶段> 只跑单阶段；
- 密钥三层降级（L1 内存 / L2 配置 / L3 已解密库）在 decrypt 阶段完成；
- 捕获 WrmError 后打印「下一步指引」而非裸 traceback。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from .analyze import Analyzer
from .config import Config
from .decrypt import Decryptor
from .dictionaries import Dictionaries
from .excel import ExcelExporter
from .extract import Extractor
from .keystore import KeyStore
from .logging_setup import get_logger
from .mapdata import MapBuilder
from .models import (
    EXIT_CONFIG,
    EXIT_KEY,
    EXIT_OK,
    EXIT_STAGE,
    StageResult,
    WrmError,
    read_json,
    write_json,
)
from .report import ReportRenderer
from .scan import Scanner

_KEY_GUIDANCE = (
    "三选一：1) 在 config.yaml 的 keys 里填入 enc_key（推荐）；"
    "2) 用 --key-source memory 尝试从内存抓取（需管理员、仅 Windows）；"
    "3) 手动放置已解密库到 output/decrypted，并用 --key-source decrypted。"
)


class Pipeline:
    """流水线编排器。"""

    STAGES = ["decrypt", "extract", "scan", "analyze", "mapdata", "report", "excel"]

    def run_pipeline(self, cfg: Config, opts: Any) -> int:
        """按选项运行流水线，返回退出码。"""
        log = get_logger("pipeline")
        self._opts = opts
        try:
            stages = self._select_stages(opts)
        except WrmError as exc:
            log.error(exc.message)
            return exc.exit_code

        for name in stages:
            if name == "excel" and not cfg.export.get("excel"):
                log.info("跳过阶段 excel（export.excel=false）")
                continue
            if self.output_exists(name, cfg) and not getattr(opts, "force", False):
                log.info(f"阶段 {name} 产物已存在，跳过（--force 可强制重跑）")
                continue

            log.info(f"开始阶段：{name}")
            try:
                result = self.run_stage(name, cfg)
            except WrmError as exc:
                log.error(exc.message)
                if exc.guidance:
                    log.error(exc.guidance)
                return exc.exit_code
            except Exception as exc:  # 意外错误兜底
                log.error(f"阶段 {name} 意外失败：{exc}")
                return EXIT_STAGE
            if not result.ok:
                log.error(f"阶段 {name} 失败：{result.message}")
                return EXIT_STAGE
            log.info(f"阶段 {name} 完成：{result.message}")

        self._print_summary(cfg)
        return EXIT_OK

    # ------------------------------------------------------------ 阶段调度
    def _select_stages(self, opts: Any) -> list:
        stage = getattr(opts, "stage", None)
        if stage:
            if stage not in self.STAGES:
                raise WrmError(EXIT_CONFIG, f"未知阶段：{stage}，可选：{', '.join(self.STAGES)}")
            return [stage]
        frm = getattr(opts, "from_stage", None)
        if frm:
            if frm not in self.STAGES:
                raise WrmError(EXIT_CONFIG, f"未知阶段：{frm}，可选：{', '.join(self.STAGES)}")
            return self.STAGES[self.STAGES.index(frm):]
        return list(self.STAGES)

    def output_exists(self, name: str, cfg: Config) -> bool:
        """判断某阶段产物是否已存在（用于断点续跑）。"""
        if name == "decrypt":
            return cfg.decrypted_dir.exists() and any(cfg.decrypted_dir.rglob("*.db"))
        outputs = {
            "extract": cfg.profile_dir / "profile.json",
            "scan": cfg.profile_dir / "message_hits.json",
            "analyze": cfg.profile_dir / "resource_data.json",
            "mapdata": cfg.profile_dir / "resource_map_data.js",
            "report": cfg.output_dir / "微信资源地图.html",
            "excel": cfg.output_dir / "微信资源梳理.xlsx",
        }
        return outputs.get(name, Path("__none__")).exists()

    def run_stage(self, name: str, cfg: Config) -> StageResult:
        """执行单个阶段。"""
        if name == "decrypt":
            return self._decrypt(cfg)
        if name == "extract":
            return self._extract(cfg)
        if name == "scan":
            return self._scan(cfg)
        if name == "analyze":
            return self._analyze(cfg)
        if name == "mapdata":
            return self._mapdata(cfg)
        if name == "report":
            return self._report(cfg)
        if name == "excel":
            return self._excel(cfg)
        raise WrmError(EXIT_STAGE, f"未知阶段：{name}")

    # ------------------------------------------------------------ 各阶段实现
    def _decrypt(self, cfg: Config) -> StageResult:
        log = get_logger("pipeline")
        ks = KeyStore()
        source = ks.resolve_source(cfg, getattr(self._opts, "key_source", None))

        if source == "decrypted":
            if not (cfg.decrypted_dir.exists() and any(cfg.decrypted_dir.rglob("*.db"))):
                raise WrmError(
                    EXIT_KEY,
                    "key_source=decrypted 但 output/decrypted 下未找到已解密库",
                    _KEY_GUIDANCE,
                )
            return StageResult("decrypt", message="使用已解密库（跳过解密）")

        keys: Dict[str, Dict[str, Any]] = {}
        if source == "memory":
            log.warning("L1 内存抓取：成功率低、需管理员权限、仅支持 Windows，可能失败")
            result = ks.scan_memory(cfg.db_dir)
            if result.success and result.keys:
                keys = result.keys
                ks.save_json({**keys, "_db_dir": str(cfg.db_dir)}, cfg.keys_file)
                log.info(f"L1 命中 {len(keys)} 个密钥，已保存到 {cfg.keys_file}")
            else:
                log.warning("L1 未找到密钥，降级 L2；诊断：" + "；".join(result.details))

        if not keys:
            keys = ks.load_config_keys(cfg)
            if keys:
                log.info(f"L2 从 config.keys 读取 {len(keys)} 个密钥")

        if not keys:
            raise WrmError(EXIT_KEY, "未找到任何可用密钥", _KEY_GUIDANCE)

        result = Decryptor().decrypt_all(cfg.db_dir, cfg.decrypted_dir, keys)
        for rel, reason in result.failed:
            log.warning(f"解密失败 {rel}：{reason}")
        if not result.success:
            raise WrmError(
                EXIT_STAGE,
                f"解密失败：{len(result.failed)} 个库未通过校验（key 可能已变更）",
                _KEY_GUIDANCE,
            )
        return StageResult("decrypt", message=f"解密 {len(result.ok)} 个库")

    def _extract(self, cfg: Config) -> StageResult:
        max_recent = int(cfg.scan.get("max_recent", 12) or 12)
        profile = Extractor().extract_profile(cfg.decrypted_dir, cfg.profile_dir, max_recent)
        stats = profile.get("stats", {})
        return StageResult(
            "extract",
            message=(
                f"联系人 {stats.get('n_contacts', 0)}，群 {stats.get('n_rooms', 0)}，"
                f"会话 {stats.get('n_sessions', 0)}，消息 {stats.get('total_messages', 0)}"
            ),
        )

    def _scan(self, cfg: Config) -> StageResult:
        profile = read_json(cfg.profile_dir / "profile.json")
        msg_db = cfg.decrypted_dir / "message" / "message_0.db"
        if not msg_db.exists():
            raise WrmError(EXIT_STAGE, f"未找到消息库：{msg_db}")
        dicts = Dictionaries.merge(cfg.dictionaries)
        max_hits = int(cfg.scan.get("max_hits_per_session", 500) or 500)
        hits = Scanner().scan_messages(msg_db, profile, dicts.keyword_map(), max_hits)
        write_json(cfg.profile_dir / "message_hits.json", hits)
        meta = hits["meta"]
        return StageResult(
            "scan",
            message=(
                f"命中 {meta['hit_messages']} 条消息，覆盖 {meta['sessions_with_hits']} 个会话"
            ),
        )

    def _analyze(self, cfg: Config) -> StageResult:
        profile = read_json(cfg.profile_dir / "profile.json")
        slim = read_json(cfg.profile_dir / "sessions_slim.json")
        hits = read_json(cfg.profile_dir / "message_hits.json")
        dicts = Dictionaries.merge(cfg.dictionaries)
        data = Analyzer().analyze(profile, slim, hits, cfg.internal_members, dicts, cfg.self_wxid)
        write_json(cfg.profile_dir / "resource_data.json", data)
        meta = data["meta"]
        return StageResult(
            "analyze",
            message=(
                f"真实人脉 {meta['n_valid_people']}，重点联系人 {meta['n_key_contacts']}，"
                f"重点群 {meta['n_good_groups']}"
            ),
        )

    def _mapdata(self, cfg: Config) -> StageResult:
        mapd = self._build_map(cfg)
        js = "window.RESOURCE_MAP = " + json.dumps(mapd, ensure_ascii=False) + ";\n"
        out = cfg.profile_dir / "resource_map_data.js"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(js, encoding="utf-8")
        meta = mapd["meta"]
        return StageResult(
            "mapdata",
            message=f"人脉 {meta['n_people']}，群 {meta['n_groups']}，内部 {meta['n_internal']}",
        )

    def _report(self, cfg: Config) -> StageResult:
        mapd = self._build_map(cfg)
        out = cfg.output_dir / "微信资源地图.html"
        ReportRenderer().write_html(mapd, out)
        return StageResult("report", message=f"已生成 {out}")

    def _excel(self, cfg: Config) -> StageResult:
        data = read_json(cfg.profile_dir / "resource_data.json")
        out = cfg.output_dir / "微信资源梳理.xlsx"
        ExcelExporter().write_excel(data, out)
        return StageResult("excel", message=f"已生成 {out}")

    # ------------------------------------------------------------ 辅助
    def _build_map(self, cfg: Config) -> Dict[str, Any]:
        rd = read_json(cfg.profile_dir / "resource_data.json")
        profile = read_json(cfg.profile_dir / "profile.json")
        dicts = Dictionaries.merge(cfg.dictionaries)
        return MapBuilder().build(
            rd, profile, cfg.decrypted_dir, cfg.internal_members, cfg.events, dicts
        )

    def _print_summary(self, cfg: Config) -> None:
        """把最终产物路径与统计打印到 stdout。"""
        profile_dir = cfg.profile_dir
        html = cfg.output_dir / "微信资源地图.html"
        print("=" * 60)
        print("完成。产物如下：")
        if html.exists():
            print(f"  [报告] {html}")
        if (profile_dir / "resource_map_data.js").exists():
            print(f"  [数据] {profile_dir / 'resource_map_data.js'}")
        if (profile_dir / "resource_data.json").exists():
            print(f"  [分析] {profile_dir / 'resource_data.json'}")
        if (profile_dir / "message_hits.json").exists():
            print(f"  [命中] {profile_dir / 'message_hits.json'}")
        xlsx = cfg.output_dir / "微信资源梳理.xlsx"
        if xlsx.exists():
            print(f"  [Excel] {xlsx}")
        print("全部数据仅存本机，未联网。")
