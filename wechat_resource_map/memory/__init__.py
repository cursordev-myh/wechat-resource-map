# -*- coding: utf-8 -*-
"""L1 内存抓取子包。

仅 Windows 可用；实现「搜索微信进程内存中的明文 hex key 字面量 + verify_key 校验」，
失败即返回「未找到密钥」，绝不虚构成功路径，不写令牌提权。
"""
from .win_reader import WinMemoryReader

__all__ = ["WinMemoryReader"]
