# Gemini 智能输入法 (`Gemini IME`)

搜狗手感 Windows 中文智能输入法 · **个人词库预输入记忆** · **星空暗夜 / 清透浅色双主题猫娘皮肤** · **原生系统键盘 `Win + Space` 切换** · **自由选盘独立图形安装包**。

---

## 界面预览

| 星空暗夜候选窗（Q版猫娘趴线 + 智能避让） | 命中邮箱记忆词（金粉星芒提示） |
| :---: | :---: |
| ![星空暗夜候选窗](docs/screenshots/dark_cand_fffff.png) | ![命中邮箱记忆词](docs/screenshots/dark_cand_memory.png) |

| 悬浮状态栏四宫格 | 独立图形安装向导（支持自选磁盘与无损升级） |
| :---: | :---: |
| ![悬浮状态栏](docs/screenshots/dark_status_bar.png) | ![安装向导](docs/screenshots/setup_wizard.png) |

---

## 核心特性

- **个人输入记忆与预输入补全**：
  - 自动学习你常输入的邮箱、网址、英文词、英文数字编号和中文长词；打前几个字母（例如打 `das`）直接弹出 `dasheng@gmail.com` 等记忆词条，`Tab` 或数字键一键上屏。
  - **隐私保护**：自动跳过密码框，内置 `KeePass` / `1Password` / `Bitwarden` 等忽略应用名单与高熵随机密码启发式过滤；支持右键「置顶记忆」「忘掉此词」。
- **搜狗式拼音与智能容错**：
  - 8 万+ 本地词库（[data/pinyin.db](data/pinyin.db)）+ 口语简拼 + 全拼简拼混打（如 `nizaigansm` → `你在干什么`）+ **分段锁词组合输入**（如选 `你在干` 后继续敲 `sm` → `你在干什么`）。
  - 支持常见相邻键/换位拼写纠错（如 `nijao` → `你好`）、可选常见模糊音、平滑调频置顶（多选几次自动升至第 1 位）。
- **搜狗一致的小键盘与符号体验**：
  - 打拼音时按主键盘数字 `1~5` 选词，按右侧数字小键盘可直接在框内追加编号（如 `dasheng` + 小键盘 `123456` → `dasheng123456`）。
  - 支持中文标点（`！ @ # ￥ % …… & * （ ） —— + · ， 。 ？ “ ”` 等），候选态按 `@` 留在框内拼邮箱，按其他符号立即上屏首选词并紧跟符号。
- **双主题萌系猫娘皮肤 & 自由拖拽**：
  - 默认 **深邃星空紫黑** 主题，右键状态栏一键切换 **搜狗清透浅色**。
  - 候选框任意位置按住可自由拖动；拼音变长时上排 Q 版猫娘自动渐隐避让不挡字。
- **Windows 原生系统键盘切换**：
  - 内置 64 位原生 COM TSF 桥接（`tsf/GeminiTSF.dll`），加入 Windows「已安装的键盘」列表，支持 `Win + Space` 与微软拼音 / 搜狗输入法无缝切换，切走时自动隐藏状态栏且无隐藏托盘图标。
- **独立安装包与在线检查更新**：
  - 单文件 `Gemini输入法_Setup.exe` 支持自选 `C:` / `D:` / 任意磁盘与文件夹、开始菜单与「设置 → 应用」正规卸载。
  - 个人词库和配置独立保存在 `%LOCALAPPDATA%\GeminiIME`，重新安装或覆盖升级 100% 保留词库与皮肤。
  - **在线检查更新**：「设置 → 版本与更新」内置 GitHub Releases 一键检查更新与自动下载安装，随时获取新版。

---

## 下载与安装（普通用户）

1. 打开本仓库右侧 **Releases** 页面，下载最新版的 `Gemini输入法_Setup.exe`。
2. 双击运行安装程序，选择任意磁盘或文件夹（例如 `D:\GeminiIME`），点击 **立即安装**。
3. 安装完成后可通过 **`Win + Space`** 切换到「Gemini 智能输入法」。

> **关于 Windows SmartScreen 提示**：由于个人开源软件未购买商业代码签名证书，部分系统在首次运行未经签名的桌面安装包或输入法钩子程序时可能弹出「Windows 已保护你的电脑」提示，可点击 **更多信息 → 仍要运行**；如不放心，也可直接检视全部源码并按下方步骤从源码本地打包。

---

## 常用快捷键

| 快捷键 | 功能 |
| :--- | :--- |
| 单按 `Shift` | 切换 中 / 英 输入模式 |
| `Space` / `1~5` | 上屏当前高亮或第 1~5 个候选词 |
| `Tab` | 一键上屏当前页首个记忆补全词条 |
| `Enter` | 上屏当前框内原字母（含邮箱/网址/编号） |
| `-` / `=` 或 `PageUp` / `PageDown` | 候选词上/下翻页 |
| `Ctrl + .` | 切换 中 / 英 标点 |
| `Ctrl + Space` | 暂停 / 恢复 Gemini 输入法 |
| `Ctrl + Shift + 1~5` | 忘掉当前页对应的记忆词条 |
| `Win + Space` | 在已安装的系统输入法间切换 |

---

## 从源码运行与打包（开发者）

### 环境要求
- Windows 10 / 11 (64 位)
- Python 3.11+（开发测试使用 Python 3.13 + PyQt6）

### 安装依赖与运行
```powershell
pip install -r requirements.txt
python main.py
```

### 运行单元测试与桌面冒烟测试
```powershell
python -m unittest discover -s tests -v
python main.py --smoke-test
```

### 构建绿色版 EXE 与单文件安装包
```powershell
# 仅构建绿色版 dist\GeminiIME\GeminiIME.exe
powershell -ExecutionPolicy Bypass -File build_exe.ps1

# 一键构建绿色版 + 单文件图形安装包 Gemini输入法_Setup.exe
powershell -ExecutionPolicy Bypass -File build_installer.ps1

# 一键运行测试、打包并推送新版本与 Release 到 GitHub（也可直接双击 一键发布到GitHub.bat）
powershell -ExecutionPolicy Bypass -File 一键发布到GitHub.ps1 -Version "4.2.1" -Notes "更新说明"
```

---

## 开源协议与免责声明

- 代码基于 **MIT License** 开源（见 [LICENSE](LICENSE)）。
- **免责声明**：本项目为个人非官方开源学习工具，与 Google（Gemini）及搜狗公司无任何隶属、赞助或官方关联。仓库内视觉素材仅用于个人界面展示与学习交流，你可以在「皮肤与外观」设置中自由替换为任意自定义 PNG / GIF 图片。
