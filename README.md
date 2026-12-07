# EchoAgent

<div align="center">

### 🫧 Echo — 观察型桌面 AI Agent  
**不是替你操作，而是陪你观察、理解、提示、协作。**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](#)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](#)
[![Electron](https://img.shields.io/badge/Electron-Desktop-47848F?logo=electron&logoColor=white)](#)
[![Status](https://img.shields.io/badge/Stage-MVP-orange)](#)
[![License](https://img.shields.io/badge/License-MIT-green)](#)

</div>

---

## ✨ 项目简介

**EchoAgent** 是一个强调“观察与协作”的桌面 AI Agent。  
和传统自动化 Agent 不同，Echo 的设计理念是：

- 👀 **理解当前屏幕与上下文**
- 🧠 **结合短中期记忆进行辅助判断**
- 🛟 **在关键时刻主动提醒，而不是接管控制**
- 🙋 **始终把最终决策权交给用户**

> Echo 的目标不是“替你做事”，而是“在你做事时，成为更懂你的智能搭子”。

---

## 🧩 核心能力

- **多模态交互**：文本 / 图片 / 语音输入  
- **Windows 单窗观察**：在本机查看窗口清单，按窗口实例授权或禁止。确认后端和视觉服务后开始观察，可随时撤销。[使用说明](docs/desktop-observation.md)
- **分层记忆系统**：读取已有 L0 观察记录、L1 行为片段及 L2 上下文事件。当前单窗观察的结果仅在本次观察中展示。
- **工具调用能力**：时间、剪贴板、文件等系统工具  
- **联网资料读取**：通过 Firecrawl 搜索公共网页，并按需读取单页 Markdown 作为回答来源
- **流式回复与 TTS**：低延迟输出 + 语音播报  
- **可选 RAG 适配器**：Terraria 入口需自备语料、配置 embedding 并显式构建索引；默认不附带知识库，见[能力边界与用法](docs/context-and-knowledge.md)
- **本地 Obsidian 库只读接入**：`search_vault` / `read_vault_page` 的库目录随工作区迁移，换机或换库可一键重新适配，见[知识库目录适配](docs/context-and-knowledge.md)
- **运行时模型配置**：通过本地 `.env` 或授权 `/runtime-config` API 设置模型；设置页管理连接和工作区，见[配置来源与保存范围](docs/runtime-configuration.md)

当前会话检索采用本地词法搜索；L3/L4 为保留数据的兼容字段，未实现知识学习或画像提取。后台任务与结果仅在本次后端进程内保留，重启后清空且不会自动续跑；请及时复制需要保存的结果。

本地视觉模型测试见[分阶段评测方案与运行命令](docs/vision-model-benchmark-plan.md)。当前提供独立环境检查、合成坐标烟测和显式本地连接探测，实际模型部署与正式评测按方案逐阶段推进。

---

## 🏗️ 架构概览

```text
Desktop UI (Electron / Browser)
        │
        │ WebSocket / HTTP
        ▼
    FastAPI Server
        │
        ├─ ScopedObservation → VisionService
        │
        ├─ EchoAgent
        │   ├─ LLMService
        │   ├─ VisionService
        │   ├─ MemoryManager (L0/L1/L2)
        │   ├─ ToolRegistry
        │   └─ RAGService (optional)
        │
        └─ TTSService
```

---

## 🚀 快速开始

### 1. 进入项目

```bash
cd EchoAgent
```

### 2. 安装后端依赖

日常开发可使用新增的[开发启动器](docs/development-launcher.md)：安装依赖后双击根目录 `Start-Echo.cmd`，选择开发调试或本地运行，即可管理前后端、查看日志并打开开发者工具，无需重新打包。

以下命令在 Windows PowerShell、项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd frontend
npm ci
cd ..
```

### 3. 启动服务

```powershell
.\.venv\Scripts\python.exe scripts/run_backend.py
```

默认服务地址：

```
http://127.0.0.1:18000
```

### 4. 打开前端

桌面版（另开终端，在项目根目录执行）：

```powershell
cd frontend
npm run start:desktop
```

浏览器版先构建 Renderer，再访问后端入口：

```powershell
cd frontend
npm run build:renderer
```

```
http://127.0.0.1:18000/ui/renderer/index.html
```

后端首页 `/` 也会跳转到上述构建入口。不要直接打开源码 `frontend/index.html`；浏览器运行不提供 Electron 专属的窗口桥、桌面来源选择或原生窗口操作。开发调试可使用启动器，或在 frontend 运行 `npm run dev` 后打开显示的本地地址。

`app.py` 是仍保留的 Streamlit 遗留本地入口，可用 `.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1` 启动；它不包含当前 Electron 的完整设置、任务和鉴权界面，不作为默认入口。

---

## ⚙️ 配置方式

配置来源与保存范围详见[运行时配置说明](docs/runtime-configuration.md)。

### A. `.env`（传统方式）

在项目根目录创建 `.env`。启动时同名进程环境变量优先于项目 `.env`；`.env` 只提供本地默认值，修改后重启后端。模型使用 PRIMARY_* / VISION_* 配置键，旧 LLM_* 仅作兼容回退。

### B. 授权运行时 API

`POST /runtime-config` 支持模型参数和工作区更新；配置 admin token 时使用 `X-Admin-Token` 请求头授权，不把凭据放 URL。模型字段为 `primary_api_key`、`primary_base_url`、`primary_model_name` 及相应 `vision_*` 字段。

模型更新只影响当前后端进程，不写 `.env` 或服务端 JSON，重启后重新读取启动配置。工作区选择保存到本地 runtime JSON；若启动环境定义了 ECHO_WORKSPACE_ROOT，它仍优先。

当前桌面设置页管理后端地址、访问凭据、观察偏好和工作区，没有 Chat/Vision 模型参数表单；这些客户端偏好与服务端模型配置的保存范围不同。

### Firecrawl 联网工具

`search_web` 和 `scrape_web_page` 使用后端进程环境中的 Firecrawl 配置。将以下内容加入本机 `.env` 后重启后端：

```dotenv
FIRECRAWL_API_KEY=fc-your-api-key
# FIRECRAWL_API_URL=https://api.firecrawl.dev
```

当前版本只开放公共网页搜索和单页读取，不开放整站抓取、批量抓取或 Firecrawl Agent。网页正文会限制返回长度，API key 不会作为工具参数传给模型。

### 治理式视觉技能学习（开发预览）

Echo 可以把用户对已执行视觉控制周期的明确纠正保存为文字证据，再生成需要人工审核的视觉技能候选。该能力默认关闭，不保存截图，也不会改变现有 Lease、动作白名单或确认策略。开发配置、教学流程和隐私边界见 [治理式视觉技能学习](docs/visual-skill-learning.md)。

---

## 🧪 典型使用场景

- 写代码时让 Echo 观察任务上下文，在关键时刻提醒  
- 游戏场景（如 Terraria）中进行状态识别与节奏辅助  
- 日常学习 / 办公中的轻量协作与陪伴式 AI 反馈  

---

## 📁 项目结构（简版）

```text
.
├── api_server.py           # FastAPI + WebSocket 主入口
├── app.py                  # Streamlit 入口（可选）
├── config.py               # 配置读取
├── core/
│   ├── agent.py            # EchoAgent 主流程
│   ├── llm_service.py      # LLM 调用
│   ├── vision_service.py   # 视觉模型调用
│   ├── memory.py           # 分层记忆管理
│   ├── tts_service.py      # 语音合成
│   ├── rag_service.py      # 检索增强
│   ├── web/                # Firecrawl 等联网访问适配层
│   └── tools/              # 工具系统
└── frontend/
    ├── src/                # Vue + TypeScript Renderer 源码
    ├── renderer/           # npm run build:renderer 的产物（不提交）
    ├── launcher/           # 开发启动器
    ├── index.html          # Vite 源码入口
    ├── main.js             # Electron 桌面入口
    └── electron-shell.js   # 窗口、preload 与 IPC 编排
```

---

## 🛣️ Roadmap

- 更完整的工具权限控制与审计日志  
- 更稳定的多轮工具调用策略  
- 记忆层 TTL / 清理策略可视化  
- Docker 一键部署  
- 多角色 Agent 协作模式  

---

## 🤝 贡献指南

欢迎提 Issue / PR，一起把“协作型 Agent”这条路线做深。

建议提交前：

- 保持变更最小闭环  
- 补充必要说明与验证步骤  
- 避免引入与目标无关的大改  

---

## 📜 License

MIT License.

---

<div align="center">

EchoAgent = 观察 + 理解 + 协作，而不是接管。  

如果你也相信 **更自然的人机协作**，欢迎一起打磨这个项目 ✨

</div>
