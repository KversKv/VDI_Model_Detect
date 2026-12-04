# VDI_Model_Detect — TRAE 规则（小项目版）
## 0. 前置
本文件即全部规则，开工前通读；有 README.md 先看运行方式。
## 1. 栈
Windows 桌面；Python 3.10+；PySide6、Requests、PyInstaller。结构：`main.py` + `vdi_model_detect/core/` + `vdi_model_detect/ui/`。
## 2. 硬红线
- 禁`print`，用`logging.getLogger(__name__)`；异常`exc_info=True`，禁裸`except`。
- 业务逻辑禁依赖UI；UI层禁阻塞IO，走线程/异步+回调。
- 地址/凭据/路径禁硬编码，走配置（`config.py`/`.env`）。
- （GUI适用）对话框必传`parent`；确认/取消显式二元化。
- 中文→简体；不增删无关注释；不主动`git commit`。
- 禁提交真实地址、API Key、探测报告；测试凭据走环境变量，用户凭据用 DPAPI 加密存储，报告放忽略目录。
## 3. 同步
依赖→`requirements.txt`；运行方式/配置→`README.md` 与 `AGENTS.md` §5；新坑→`AGENTS.md` §7。
## 4. 备忘
<!-- 一行一条：现象→原因→做法 -->
- <示例>
