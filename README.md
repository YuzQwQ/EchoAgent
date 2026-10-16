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
- **观察模式（Observer）**：屏幕状态感知 + 变化检测 + 分级触发提醒  
- **分层记忆系统**：L0 观察、L1 行为片段、L2 上下文事件  
- **工具调用能力**：时间、剪贴板、文件等系统工具  
- **联网资料读取**：通过 Firecrawl 搜索公共网页，并按需读取单页 Markdown 作为回答来源
- **流式回复与 TTS**：低延迟输出 + 语音播报  
- **RAG 知识检索**：支持领域知识增强（如 Terraria 场景）  
- **运行时模型配置**：可在前端设置中填写 API / Base URL / 模型名，便于同学快速试用

---

## 🏗️ 架构概览

```text
Desktop UI (Electron / Browser)
        │
        │ WebSocket / HTTP
        ▼
    FastAPI Server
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

### 1. 克隆项目

```bash
git clone <your-repo-url>
cd EchoAgent
```

### 2. 安装后端依赖

日常开发可使用新增的[开发启动器](docs/development-launcher.md)：安装依赖后双击根目录 `Start-Echo.cmd`，选择开发调试或本地运行，即可管理前后端、查看日志并打开开发者工具，无需重新打包。

```bash
pip install -r requirements.txt
```

### 3. 启动服务

```bash
python api_server.py
```

默认服务地址：

```
http://127.0.0.1:18000
```

### 4. 打开前端

桌面版：

```
启动 Electron 客户端
```

浏览器版：

```
http://127.0.0.1:18000/ui/index.html
```

---

## ⚙️ 配置方式

你有两种方式配置模型：

### A. `.env`（传统方式）

适合本机长期开发。

### B. 前端设置页（推荐）

在设置弹窗中填写：

- Chat API Key / Base URL / Model  
- Vision API Key / Base URL / Model  

保存后即可下发到后端运行时生效（无需重启进程），并保存在本地浏览器存储中。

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
└── desktop-app/
    ├── index.html          # 前端 UI
    └── main.js             # Electron 主进程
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
