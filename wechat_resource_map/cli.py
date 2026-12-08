# -*- coding: utf-8 -*-
"""argparse CLI：子命令/flag 解析与入口编排。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .config import Config
from .logging_setup import get_logger, setup_logging
from .models import EXIT_CONFIG, EXIT_OK, WrmError
from .pipeline import Pipeline

# 项目根目录（源码检出时 = 仓库根；pip 安装时 = 包所在 site-packages 的上级）
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class CLI:
    """命令行接口。"""

    def parse_args(self, argv: Optional[List[str]] = None) -> argparse.Namespace:
        parser = argparse.ArgumentParser(
            prog="wechat-resource-map",
            description="微信本地资源地图生成工具：解密、提取、分析本地微信数据，"
                        "产出离线交互式 HTML 报告（数据全程本地、不联网）。",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog=(
                "示例：\n"
                "  python main.py --init-config    # 生成 config.yaml 模板\n"
                "  python main.py                  # 全量流水线\n"
                "  python main.py --from analyze   # 从分析阶段续跑\n"
                "  python main.py --stage report   # 只生成 HTML 报告\n"
            ),
        )
        parser.add_argument("--config", default=None, help="配置文件路径（默认 ./config.yaml）")
        parser.add_argument(
            "--init-config",
            action="store_true",
            help="复制 config.example.yaml 为 config.yaml 后退出",
        )
        parser.add_argument(
            "--key-source",
            choices=["memory", "config", "decrypted"],
            default=None,
            help="密钥来源（覆盖 config.key_source）",
        )
        parser.add_argument(
            "--stage",
            choices=Pipeline.STAGES,
            default=None,
            help="仅运行指定阶段",
        )
        parser.add_argument(
            "--from",
            dest="from_stage",
            choices=Pipeline.STAGES,
            default=None,
            help="从指定阶段开始续跑",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="忽略已存在的中间产物，强制重跑",
        )
        parser.add_argument(
            "--list-stages",
            action="store_true",
            help="列出全部阶段并退出",
        )
        parser.add_argument(
            "--log-level",
            default="INFO",
            choices=["DEBUG", "INFO", "WARNING", "ERROR"],
            help="日志级别（默认 INFO）",
        )
        parser.add_argument(
            "--version",
            action="version",
            version=f"%(prog)s {__version__}",
        )
        return parser.parse_args(argv)

    def main(self, argv: Optional[List[str]] = None) -> int:
        """CLI 主入口，返回进程退出码。"""
        args = self.parse_args(argv)
        setup_logging(args.log_level)
        log = get_logger("cli")

        if args.list_stages:
            print("阶段：")
            for i, s in enumerate(Pipeline.STAGES, 1):
                print(f"  {i}. {s}")
            return EXIT_OK

        if args.init_config:
            return self._init_config(args)

        cfg_path = Path(args.config or (Path.cwd() / "config.yaml"))
        try:
            cfg = Config.load(cfg_path)
            cfg.validate(args.key_source)
        except WrmError as exc:
            log.error(exc.message)
            if exc.guidance:
                log.error(exc.guidance)
            return exc.exit_code

        return Pipeline().run_pipeline(cfg, args)

    # ---------------------------------------------------------------- 内部
    @staticmethod
    def _find_template() -> Path:
        """定位 config.example.yaml 模板。"""
        candidates = [
            PROJECT_ROOT / "config.example.yaml",
            Path.cwd() / "config.example.yaml",
        ]
        for cand in candidates:
            if cand.exists():
                return cand
        raise WrmError(EXIT_CONFIG, "找不到 config.example.yaml 模板文件")

    def _init_config(self, args: argparse.Namespace) -> int:
        log = get_logger("cli")
        try:
            template = self._find_template()
            dest = Path(args.config or (Path.cwd() / "config.yaml")).resolve()
            out = Config.init_config(template, dest)
        except WrmError as exc:
            log.error(exc.message)
            return exc.exit_code
        print(f"已生成配置模板：{out}")
        print("请编辑 db_dir（微信本地库目录）后运行：python main.py")
        return EXIT_OK


def main_entry() -> int:
    """console_scripts 入口（供 `pip install` 后直接调用 wechat-resource-map）。"""
    return CLI().main(sys.argv[1:])


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main_entry())
