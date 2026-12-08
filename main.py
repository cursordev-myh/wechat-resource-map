# -*- coding: utf-8 -*-
"""wechat-resource-map 命令行入口。

用法示例：
    python main.py --help
    python main.py --init-config
    python main.py                    # 全量流水线
"""
import sys

from wechat_resource_map.cli import CLI


def main() -> int:
    """CLI 入口，返回进程退出码。"""
    return CLI().main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
