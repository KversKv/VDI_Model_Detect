# VDI_Model_Detect - AI Agents 协作指引（小项目版）

> 本文件是 VDI_Model_Detect 的**唯一 AI 协作入口**，包含工作流程、硬红线、结构地图、命令、踩坑与决策。
> 小项目不建 `docs/ai/` 与子模块 `AGENTS.md`，所有约定集中在此，篇幅短，**允许通读**。

---

## 1. 工作流程（每次任务）

1. 读本文件，重点看 §2 硬红线和 §7 踩坑备忘。
2. 用 `Grep` / `Read` 定位涉及的文件，**只读相关文件**，禁止逐个通读全仓。
3. 改动超过 3 个文件或涉及结构调整时，先列出简要计划，再执行。
4. 改完自测：至少确保 `python main.py` 能启动；有测试时运行 `pytest`。

### 收尾同步（任务结尾）

| 改动类型 | 同步位置 |
|---|---|
| 新增 / 删除依赖 | `requirements.txt` |
| 运行方式、配置项变更 | 本文件 §5（如存在 `README.md` 则同步） |
| 新增目录 / 模块 | 本文件 §4 |
| 新踩的坑 | 本文件 §7（一行一条） |
| 重要取舍 / 方案选择 | 本文件 §8（一行一条） |
| 发版 | `version.py` |

只记要点，不写长篇背景。

---

## 2. 硬红线

1. 禁 `print()`，统一用 `logging.getLogger(__name__)`；异常日志带 `exc_info=True`，禁裸 `except`。
2. 业务逻辑禁依赖 UI；UI / 入口层禁阻塞 IO，改用线程 / 异步 + 回调。
3. 地址、凭据、路径禁硬编码，统一走配置（`config.py` / `.env` 二选一）。外部设备或服务较多时，再引入工厂 + `MockXxx`。
4. 所有外部 IO 必须设超时；轮询必须有上限，禁止无界阻塞。
5. （GUI 项目适用）对话框必传 `parent`；确认 / 取消按钮显式二元化（default / autoDefault）。
6. 中文一律简体；不增删无关注释；**不主动 `git commit`**。
7. 版本号只在 `version.py` 定义，禁止在其他位置写死。
8. 调试临时文件放 `./tests/`，禁放根目录。数据产物（csv / xlsx / log 等）放到 `.gitignore` 已覆盖的目录。
9. 禁止将真实 API 地址、API Key 或探测报告提交到源码；测试凭据只走环境变量，报告导出目录须被 `.gitignore` 覆盖。

---

## 3. 项目概述

**VDI_Model_Detect** 是基于 Python、PySide6 与 Requests 的 Windows 桌面工具，用于探测 OpenAI 兼容服务的模型列表及实际 API 能力。

---

## 4. 结构地图

```
VDI_Model_Detect/
├── main.py                    # 入口
├── version.py                 # 版本号唯一来源
├── config.py                  # VDI_* 环境变量配置
├── assets/                    # 应用 PNG 与多尺寸 ICO 图标
├── vdi_model_detect/
│   ├── core/probe.py          # OpenAI 兼容接口与能力探测
│   ├── core/credentials.py    # Windows DPAPI 凭据加密
│   ├── core/report.py         # JSON / CSV 报告导出
│   └── ui/main_window.py      # 界面与 QThread 后台任务
├── tests/                     # 离线测试与真实接口联调脚本
├── VDIModelDetect.spec        # PyInstaller 单文件打包配置
├── requirements.txt
└── README.md                  # 安装、使用、测试与打包说明
```

依赖方向：`main.py → ui → core`，单向，禁反向引用。

> 按实际目录增删。文件很少时可不拆子包，但第 2 条硬红线仍需遵守。

---

## 5. 运行 / 测试

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
pytest -q
pyinstaller --clean --noconfirm VDIModelDetect.spec
```

可选环境变量：`VDI_API_BASE_URL`、`VDI_API_KEY`、`VDI_TIMEOUT`、`VDI_VERIFY_TLS`。
打包产物：`dist/VDIModelDetect.exe`。界面默认保存地址、超时及经 Windows DPAPI 加密的 API Key；环境变量优先。

---

## 6. 编辑铁律：追加内容 / 定位 EOF（高频坑）

> `SearchReplace` 类编辑只替换**首个**匹配。如果 `old_str` 在文件中多处重复（如通用的 `return`、`def close` 尾行），会误插到靠前的结构中，劈裂已有类或函数。

1. 追加到文件末尾前，先用 `Grep -n "^class |^def "` 或 `Read` 确认真实的最后一行，禁止凭印象定位 EOF。
2. `old_str` 必须全局唯一：先 `Grep` 统计出现次数，次数不少于 2 时，叠加上文的唯一行扩展锚点。
3. 编辑后立即复核结构，确认相邻类或函数未被劈裂；如果误插，先删除误插块、恢复原结构，再重新追加。
4. PowerShell 不支持 heredoc（`<<'EOF'`）。多行内容改用多个 `-m` 参数，或写入临时文件。

---

## 7. 踩坑备忘

<!-- 格式：现象 → 原因 → 做法。一行一条，超过 15 条时考虑升级完整版。 -->

- 直接运行联调脚本报 `No module named config` → Python 只加入 `tests/` → 脚本启动时加入项目根目录。
- 离屏 Qt 截图全部方框 → offscreen 后端字体列表为空 → 测试时显式加载 `msyh.ttc`，Windows 程序优先使用雅黑。
- `hs-glm5.3-flash` 的 `/embeddings` 45 秒超时 → 服务未返回明确不支持状态 → 记为“错误”，不要误判“不支持”。

---

## 8. 关键决策

<!-- 格式：日期 | 决策 | 理由。只记会影响后续实现的取舍。 -->

- 2026-12-04 | 使用 Requests + QThread，而非 OpenAI SDK | 内网兼容接口差异大，原始请求便于控制超时、流式响应和能力判定。
- 2026-12-04 | 默认禁用系统代理，API Key 使用 DPAPI 按当前用户加密保存 | 适配内网直连，在满足记忆需求的同时避免明文凭据落盘。

---

## 9. 升级条件（满足任一项即切换完整版）

- 源文件超过约 20 个，或出现多个职责独立的子模块。
- 需要打包发布（PyInstaller 等），或对接多种外部设备 / 服务。
- 多人协作，或 §7 踩坑超过 15 条、§8 决策超过 10 条。