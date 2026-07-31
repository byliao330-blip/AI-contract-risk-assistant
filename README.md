# 合同明镜 · AI 合同风险助手

> 基于 InfiniSynapse Server API 的智能合同风险分析 Web 应用，帮助普通用户识别合同中的潜在风险，辅助合同决策。

## 项目简介

「合同明镜」是一个面向普通用户的 AI 合同风险分析工具。用户上传合同文件（PDF / Word / 图片）或直接粘贴合同文本，系统会自动识别合同类型、提取关键信息，对合同条款进行智能分析，识别潜在风险点，并生成通俗易懂的分析报告，包括评分、风险详情、修改建议、检查清单和协商话术。

## 核心功能

- **多格式输入**：支持 PDF、Word、图片（JPG/PNG）、纯文本
- **智能类型识别**：自动识别房屋租赁、劳动合同、买卖合同、服务合同等 7 种合同类型
- **风险条款分析**：基于知识库逐条审核，识别押金返还、维修责任、提前退租等风险
- **动态评分**：根据风险数量与严重程度（高/中/低）动态计算综合评分
- **修改建议**：为每个风险提供具体的条款修改建议
- **协商话术**：生成温和版与坚定版两套沟通话术，降低用户沟通成本

## 技术栈

- **后端**：Python + FastAPI + Uvicorn
- **前端**：原生 HTML / CSS / JavaScript
- **AI 能力**：InfiniSynapse Server API（知识库 + Agent）
- **文件解析**：：PyPDF2、python-docx；图片合同通过 AI 多模态能力进行内容识别
- **部署**：Render

## 项目结构

```
AI合同风险助手/
├── app/                          # 后端
│   ├── prompts/                  # 系统提示
│   ├── analysis_service.py       # 分析服务
│   ├── config.py                 # 配置
│   ├── file_parser.py            # 文件解析
│   ├── infin_client.py           # InfiniSynapse API 客户端
│   ├── main.py                   # FastAPI 入口
│   └── models.py
├── static/                       # 前端
│   ├── app.js
│   ├── index.html
│   └── style.css
├── CC_Risk_Knowledge/            # 风险知识库规则
├── requirements.txt
├── Procfile                      # 部署启动命令
├── render.yaml                   # Render 部署配置
└── runtime.txt                   # Python 版本
```

## 本地开发

### 环境要求

- Python 3.11+

### 安装依赖

```bash
pip install -r requirements.txt
```

### 配置环境变量

复制 `.env.example` 为 `.env`，填写 InfiniSynapse API Key：

```
INFIN_API_URL=https://app.infinisynapse.cn
INFIN_API_KEY=你的API Key
INFIN_KNOWLEDGE_BASES=CC_Risk_Knowledge
LLM_TIMEOUT=120
MAX_FILE_SIZE_MB=10
```

### 启动服务

```bash
python run_dev.py
```

访问 http://127.0.0.1:8000

## 部署

项目已适配 Render 云部署，详见 `render.yaml`。

1. 推送代码到 GitHub
2. 在 Render 创建 Web Service，连接仓库
3. 在环境变量中配置 `INFIN_API_KEY`
4. 部署完成

## API 接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/` | GET | 前端页面 |
| `/health` | GET | 健康检查 |
| `/api/analyze` | POST | 合同分析（支持 file / images / text） |

### 分析接口示例

```bash
# 文本分析
curl -X POST https://<your-domain>/api/analyze \
  -F "text=合同文本内容"

# 文件分析
curl -X POST https://<your-domain>/api/analyze \
  -F "file=@contract.pdf"
```

## 参赛信息

本项目参加 **InfiniSynapse Vibe Coding 比赛**，使用 InfiniSynapse Server API 实现合同风险智能分析。

## License

MIT
