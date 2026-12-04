# VDI Model Detect

<img src="assets/app_icon.png" alt="VDI Model Detect 图标" width="96">

基于 **Python、PySide6 和 Requests** 的 Windows 桌面工具，用于获取 OpenAI 兼容服务的模型列表，并通过实际请求探测模型能力。

模型能力不依赖模型名称猜测，而是通过最小化 API 请求进行验证。支持后台执行、实时进度、错误详情以及 JSON/CSV 报告导出。

## 功能

- 获取 `/models` 模型列表，显示模型 ID 和提供方。
- 探测对话、流式输出、工具调用、JSON 输出、视觉输入和向量嵌入。
- 支持探测勾选模型或全部模型，可按需关闭部分能力测试。
- 区分“支持”“不支持”“未确认”“错误”“跳过”和“未测”。
- 显示每项能力的耗时、响应摘要和错误详情。
- 查看模型原始元数据及完整探测结果。
- 导出不含 API Key 的 JSON 或 UTF-8 CSV 报告。
- 默认记住上次的连接配置和加密后的 API Key。
- 提供应用窗口、任务栏和 exe 文件图标。
- 所有网络请求和报告导出均在后台线程执行，不阻塞界面。

## 运行环境

- Windows 10/11
- 直接运行打包版本时无需安装 Python
- 源码运行需要 Python 3.10+，已在 Python 3.12 验证

## 方式一：直接运行 exe

打包产物位于：

```text
dist/VDIModelDetect.exe
```

双击运行后：

1. 输入完整的 API 基础地址，例如 `http://服务器地址:端口/v1`。
2. 输入 API Key；如果服务不需要认证，可以留空。
3. 点击“获取模型列表”。
4. 勾选需要测试的模型和能力。
5. 点击“探测勾选模型”或“探测全部模型”。
6. 点击表格行查看详情，完成后点击“导出结果”。

API 地址应填写到 `/v1` 等基础路径，不要在末尾添加 `/models` 或 `/chat/completions`。

## 方式二：从源码运行

在项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

## 配置记忆与安全

界面默认保存以下内容：

- API 基础地址
- API Key
- 请求超时
- HTTPS 证书验证选项

API Key 不会明文保存。程序使用 **Windows DPAPI** 按当前 Windows 用户加密密钥，再将加密后的 Base64 数据写入应用设置。

注意事项：

- 已保存的 Key 通常只能由同一 Windows 用户解密。
- 切换用户、系统或凭据损坏时，需要重新输入 API Key。
- 清空 API Key 输入框后执行探测或正常关闭程序，会删除已保存的 Key。
- JSON/CSV 报告不包含 API Key。
- 请勿将真实地址、API Key 或探测报告提交到源码仓库。

## 可选环境变量

API 地址和 API Key 环境变量优先于界面已保存的配置。`VDI_TIMEOUT` 和 `VDI_VERIFY_TLS` 用于首次运行时的初始值，之后以界面保存为准。

| 环境变量 | 说明 | 初始默认值 |
|---|---|---|
| `VDI_API_BASE_URL` | OpenAI 兼容 API 基础地址 | 空 |
| `VDI_API_KEY` | API 认证密钥 | 空 |
| `VDI_TIMEOUT` | 单次网络请求超时秒数 | `30` |
| `VDI_VERIFY_TLS` | 是否验证 HTTPS 证书 | `true` |

PowerShell 示例：

```powershell
$env:VDI_API_BASE_URL = "http://服务器地址:端口/v1"
$env:VDI_API_KEY = "你的 API Key"
$env:VDI_TIMEOUT = "30"
$env:VDI_VERIFY_TLS = "true"
python main.py
```

`VDI_VERIFY_TLS` 可设为 `false`，但仅建议在证书可信的内网环境中临时使用。

## 能力探测方式

| 能力 | 探测方式 |
|---|---|
| 对话 | 请求 `/chat/completions`，检查有效消息响应 |
| 流式输出 | 使用 `stream=true`，读取并验证 SSE 数据块 |
| 工具调用 | 提供测试函数并请求模型调用，检查 `tool_calls` 或旧版 `function_call` |
| JSON 输出 | 使用 `response_format={"type":"json_object"}`，并验证内容确实是 JSON 对象 |
| 视觉输入 | 发送内嵌的小型 PNG `image_url`，检查接口是否返回有效响应 |
| 向量嵌入 | 请求 `/embeddings`，检查返回的向量及维度 |

探测会发送真实请求，可能产生少量 Token 或服务调用费用。

### 状态含义

| 状态 | 含义 |
|---|---|
| 支持 | 接口返回成功，且响应包含该能力所需的有效内容 |
| 不支持 | 服务通过 HTTP 400、404、409、422 或 501 等状态明确拒绝请求 |
| 未确认 | 接口接受了请求，但返回内容不足以确认能力，例如未实际调用工具 |
| 错误 | 超时、认证失败、网络中断、服务内部错误或其他请求错误 |
| 跳过 | 用户取消后尚未执行的测试 |
| 未测 | 未选择或尚未执行该能力测试 |

超时会被标记为“错误”，不会直接判定为“不支持”。

## 报告导出

点击“导出结果”，可选择：

- **JSON**：包含服务基础地址、导出时间、模型元数据、各项状态、耗时和详情。
- **CSV**：使用 UTF-8 with BOM，便于 Excel 直接打开；每项能力分别包含状态、耗时和详情列。

API Key 永远不会写入报告。

## 测试

运行离线自动化测试：

```powershell
.\.venv\Scripts\Activate.ps1
pytest -q
```

测试覆盖模型解析、认证请求头、对话、SSE 流式响应、不支持状态、报告脱敏、DPAPI 加解密以及窗口配置记忆与清除。

项目还提供真实接口联调脚本，凭据通过环境变量传入：

```powershell
$env:VDI_API_BASE_URL = "http://服务器地址:端口/v1"
$env:VDI_API_KEY = "你的 API Key"
python tests/live_probe.py --list-only
python tests/live_probe.py --model "模型 ID" --capabilities chat stream tools json vision embeddings
```

## 打包

安装依赖后执行：

```powershell
.\.venv\Scripts\Activate.ps1
pyinstaller --clean --noconfirm VDIModelDetect.spec
```

生成文件：

```text
dist/VDIModelDetect.exe
```

`VDIModelDetect.spec` 已配置：

- Windows 单文件、无控制台模式
- 多尺寸 ICO 作为 exe 文件图标
- PNG 图标作为窗口和任务栏运行时资源

## 项目结构

```text
VDI_Model_Detect/
├── main.py                    # 应用入口、字体和图标
├── version.py                 # 版本号唯一来源
├── config.py                  # VDI_* 环境变量配置
├── assets/
│   ├── app_icon.png           # 高清应用图标
│   └── app_icon.ico           # 多尺寸 Windows 图标
├── vdi_model_detect/
│   ├── core/
│   │   ├── probe.py           # OpenAI 兼容接口与能力探测
│   │   ├── credentials.py     # Windows DPAPI 凭据加密
│   │   └── report.py          # JSON / CSV 报告导出
│   └── ui/main_window.py      # 界面、配置记忆与 QThread 后台任务
├── tests/
│   ├── test_probe.py          # 核心逻辑离线测试
│   ├── test_credentials.py    # 凭据与配置记忆测试
│   └── live_probe.py          # 真实接口联调脚本
├── VDIModelDetect.spec        # PyInstaller 单文件打包配置
├── requirements.txt
├── AGENTS.md                  # AI 协作约定与项目备忘
└── README.md
```

依赖方向为 `main.py → ui → core`，业务逻辑不依赖界面。

## 使用注意事项

- Requests 会话默认禁用系统代理，适用于内网直连。
- 每个能力和模型按顺序探测；大量模型或高延迟服务需要等待。
- 取消操作不会强制中断正在执行的网络请求，会等待其响应或超时后停止后续任务。
- 视觉测试只能确认接口接受图像请求，不代表对模型视觉理解质量进行评估。
- 工具调用的“未确认”可能表示模型没有按提示调用工具，并不必然代表接口完全不支持。
- 更多开发约定和踩坑记录见 [AGENTS.md](AGENTS.md)。
