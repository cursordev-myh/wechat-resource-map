# wechat-resource-map

> 微信本地资源地图生成工具：把聊天记录里的人脉、微信群、对接事件整理成一份
> **单文件、离线可打开**的交互式 HTML 报告。

> ⚠️ **免责声明（重要）**
> 1. **仅限本人数据**：本工具只应处理你自己的、你有权访问的微信本地数据；
> 2. **数据全程本地不联网**：加解密、扫描、分析、渲染全部在本机完成，不上传任何内容；
> 3. **自行担责**：使用本工具可能违反微信服务条款或相关法律，请自行评估风险并自行担责。

---

## 这是什么

微信 4.0 会把聊天记录以 **SQLCipher 加密的 SQLite** 形式存在本地。本工具提供一条
`解密 → 提取 → 扫描 → 分析 → 生成地图` 的流水线，产出：

- `微信资源地图.html`：交互式单文件报告（人脉索引 / 微信群 / 按品类与角色 / 事件档案）
- `resource_data.json`、`resource_map_data.js`：结构化中间产物
- 可选 `微信资源梳理.xlsx`（`export.excel=true` 时）

**基于已验证的微信 4.0 加解密方案实现，尽力兼容，不承诺全版本。** 跨版本解密可能失效。

---

## 核心特性

- **通用、脱敏、可开源**：品类/角色词典与名单全部配置化，代码不含任何真实个人信息。
- **密钥三层降级**：
  - **L1 memory**：从运行中的 `Weixin.exe` 进程内存搜索明文 hex 密钥字面量并校验
    （成功率低、需管理员权限、仅 Windows，失败自动降级）；
  - **L2 config**：在 `config.yaml` 中自备密钥（推荐）；
  - **L3 decrypted**：直接使用已解密好的数据库。
- **断点续跑**：每个阶段产物已存在则跳过，`--from <阶段>` 可从指定阶段续跑。
- **隐私隔离**：密钥、解密库、聊天证据、报告产物全部落在 `output/` 与本地配置中，
  已通过 `.gitignore` 排除，仓库只提交 `config.example.yaml` 模板。

---

## 安装

需要 Python 3.9+。

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate     Linux/macOS:  source .venv/bin/activate
pip install -r requirements.txt
```

依赖固定为：`cryptography`（唯一加密依赖）、`PyYAML`；`openpyxl` 仅在导出 Excel 时用到。

---

## 快速开始

```bash
# 1. 生成配置模板 config.yaml
python main.py --init-config

# 2. 编辑 config.yaml，至少填写 db_dir（微信本地库目录）：
#    C:/Users/<你>/Documents/xwechat_files/<wxid>_xxx/db_storage

# 3. 跑全量流水线
python main.py
```

### 指定密钥来源

```bash
python main.py --key-source config      # 使用 config.yaml 里的 keys（默认）
python main.py --key-source memory      # 尝试从进程内存抓取（需管理员、Windows）
python main.py --key-source decrypted   # 使用 output/decrypted 下已解密的库
```

### 只跑某个阶段 / 断点续跑

```bash
python main.py --stage decrypt          # 只解密
python main.py --stage report           # 只生成 HTML 报告
python main.py --from analyze           # 从分析阶段续跑
python main.py --force                  # 忽略已存在产物，强制重跑
python main.py --list-stages            # 查看全部阶段
```

---

## 目录结构

```
wechat-resource-map/
├── main.py                    # 入口
├── config.example.yaml        # 配置模板（--init-config 复制为 config.yaml）
└── wechat_resource_map/
    ├── config.py              # 配置加载/校验
    ├── models.py              # 数据类 + 各阶段 JSON schema 契约
    ├── crypto.py              # SQLCipher 微信 4.0 加解密原语
    ├── keystore.py            # 密钥三层降级调度
    ├── memory/win_reader.py   # L1 内存抓取（仅 Windows）
    ├── decrypt.py             # 多库批量解密
    ├── extract.py             # 联系人/群/会话提取
    ├── scan.py                # 聊天关键词扫描 + 发送人归因
    ├── dictionaries.py        # 通用品类/角色词典 + 规则函数
    ├── analyze.py             # 资源分类/评分/分级
    ├── mapdata.py             # 生成资源地图数据
    ├── report.py              # 生成单文件离线 HTML
    ├── excel.py               # 可选 xlsx 导出
    ├── pipeline.py            # 阶段编排 + 断点续跑
    └── cli.py                 # argparse CLI
```

运行时产物（整体 gitignore）：

```
output/
├── keys.json                  # L1 抓取 / L2 导入的密钥
├── decrypted/                 # 解密后的 .db
├── profile/                   # profile.json / message_hits.json / resource_data.json / resource_map_data.js
├── 微信资源地图.html           # 最终交付物
└── 微信资源梳理.xlsx           # 可选
```

---

## 常见问题

**Q：为什么 `db_dir` 下找不到库？**
微信 4.0 的库目录一般是 `xwechat_files/<wxid>_xxx/db_storage`，里面按子目录存放
`contact/contact.db`、`message/message_0.db`、`session/session.db` 等。

**Q：L1 内存抓取为什么总是失败？**
L1 依赖微信运行中、密钥仍以明文 hex 形式驻留内存，并且 `OpenProcess` 需要能读取
微信进程内存（通常需要管理员权限）。成功率低是正常的，失败请改 L2 自备密钥。

**Q：报告里的「真实人脉」是什么口径？**
微信会把加过的所有群成员都写进本地库（大量是「从未加过好友的群成员缓存」）。本工具
只分析「真实人脉」：有备注、或有过聊天、或有过单聊的联系人；并已剔除 `internal_members`
名单里的内部成员。角色/品类标签为规则初判，建议人工复核。

---

## License

MIT License，见 [LICENSE](LICENSE)。
