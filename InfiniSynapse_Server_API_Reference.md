# InfiniSynapse Server API 完整参考文档

> 📅 更新日期：2026-07-26  
> 🌐 官方文档：https://infinisynapse.com/en/docs  
> 🖥️ 控制台：https://app.infinisynapse.cn/tasks  
> 📦 API 基础 URL：`https://api.infinisynapse.cn`

---

## 目录

1. [认证方式](#1-认证方式)
   - [1.1 API Key 认证](#11-api-key-认证)
   - [1.2 Partner SSO 认证](#12-partner-sso-认证)
2. [核心 API 端点](#2-核心-api-端点)
   - [2.1 任务创建与管理](#21-任务创建与管理)
   - [2.2 实时事件流 (SSE)](#22-实时事件流-sse)
   - [2.3 简单查询](#23-简单查询)
   - [2.4 工作区与文件](#24-工作区与文件)
   - [2.5 数据源管理](#25-数据源管理)
   - [2.6 知识库 (RAG)](#26-知识库-rag)
   - [2.7 分享与发布](#27-分享与发布)
3. [请求/响应格式](#3-请求响应格式)
4. [异步任务模式](#4-异步任务模式)
5. [代码示例](#5-代码示例)
6. [错误处理与最佳实践](#6-错误处理与最佳实践)
7. [API 端点速查表](#7-api-端点速查表)

---

## 1. 认证方式

### 1.1 API Key 认证

所有 API 请求均需通过 **Bearer Token** 方式进行认证。

#### 获取 API Key

1. 注册 InfiniSynapse 账号：https://app.infinisynapse.cn
2. 登录后进入控制台 → **设置 / API Keys**
3. 点击「创建 API Key」，获取密钥（格式：`sk-xxxx...`）
4. 新注册用户赠送 500 积分，可直接兑换 Token 额度

#### 在请求中使用

```
Header: Authorization: Bearer sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

> ⚠️ **安全警告**：API Key 应仅保存在服务端环境变量中，绝不要硬编码在客户端代码或提交至代码仓库。

**示例**：

```bash
curl -X POST "https://api.infinisynapse.cn/v1/query" \
  -H "Authorization: Bearer sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx" \
  -H "Content-Type: application/json" \
  -d '{"query": "分析最近一周的销售数据"}'
```

```python
import requests

headers = {
    "Authorization": "Bearer sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
    "Content-Type": "application/json"
}
```

```javascript
const headers = {
    "Authorization": `Bearer ${process.env.INFINISYNAPSE_API_KEY}`,
    "Content-Type": "application/json"
};
```

### 1.2 Partner SSO 认证

对于需要用户以自己的 InfiniSynapse 账号授权的应用（多租户场景），可使用 Partner SSO 方式：

**流程**：

```
用户点击登录 → 重定向至 InfiniSynapse 授权页 → 用户授权 
→ 回调返回 authorization_code → 换取用户级 API Key (withApiKey)
```

**特点**：
- 每个用户的 API 调用可独立归因和计费
- 应用不接触用户的 API Key 原始值
- 支持 `withApiKey` 参数获取与应用关联的 Partner API Key
- 任务和用量可归因至相应用户

**适用场景**（参赛作品已实践）：
- 多用户 SaaS 应用，如 SEO Health Checker、上岸参谋
- 需要用户自带 Key (BYOK) 的应用，如 语感工坊
- 医数智析（双端架构的患者-医生平台）

---

## 2. 核心 API 端点

### 2.1 任务创建与管理

#### 2.1.1 创建分析任务

```
POST /api/ai/message
```

这是最核心的端点，用于向 InfiniSynapse 提交 AI 分析任务。

**请求格式**：

```json
{
  "connId": "optional-connection-id",
  "mode": "act",
  "taskType": "newTask",
  "query": "用中文描述你的分析需求...",
  "dataSources": [
    {"type": "database", "id": "your_datasource_id"},
    {"type": "file", "id": "uploaded_file_id"}
  ],
  "autoApprovalSettings": {
    "enableWebSearch": true
  },
  "context": {
    "systemPrompt": "你是一个专业的合同风险分析 Agent...",
    "knowledgeBases": ["CC_Risk_Knowledge"]
  }
}
```

**参数说明**：

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `connId` | string | 否 | SSE 连接 ID，用于事件关联 |
| `mode` | string | 是 | 运行模式：`act`（直接执行）或 `plan`（先规划） |
| `taskType` | string | 是 | `newTask`（新建任务）或 `askResponse`（追问） |
| `query` | string | 是 | 自然语言分析指令 |
| `dataSources` | array | 否 | 数据源列表 |
| `autoApprovalSettings` | object | 否 | 自动审批设置 |
| `context.systemPrompt` | string | 否 | 自定义系统提示词 |
| `context.knowledgeBases` | array | 否 | 要启用的知识库列表 |

**响应格式**：

```json
{
  "taskId": "850b9073-e8d9-49cb-9d03-9434f1f76a68",
  "connId": "conn-xxxx",
  "status": "created",
  "message": "任务已成功创建"
}
```

---

#### 2.1.2 追问已有任务

```
POST /api/ai/message
```

对已有任务发起多轮追问（实测热任务响应时间 5.4–7.6 秒）：

```json
{
  "connId": "same-conn-id",
  "taskType": "askResponse",
  "taskId": "existing-task-id",
  "query": "只看广东海关的岗位"
}
```

---

#### 2.1.3 查询任务状态

```
GET /api/ai_task/tasks?taskId={taskId}
```

或轮询方式：

```
GET /api/ai_task/tasks/{taskId}
```

**响应格式**：

```json
{
  "taskId": "850b9073-e8d9-49cb-9d03-9434f1f76a68",
  "status": "running",
  "progress": 65,
  "tokensUsed": 12345,
  "createdAt": "2026-07-26T10:00:00Z",
  "updatedAt": "2026-07-26T10:05:00Z"
}
```

**任务状态枚举**：

| 状态 | 说明 |
|------|------|
| `created` | 任务已创建，等待调度 |
| `running` | 任务执行中 |
| `completed` | 任务已完成 |
| `failed` | 任务执行失败 |
| `cancelled` | 任务已取消 |

---

#### 2.1.4 删除任务

```
DELETE /api/ai_task/tasks/{taskId}
```

配合 `taskUpload` 实现"分析后即焚"模式（如 鼹鼠 应用）。

---

#### 2.1.5 任务内上传文件

```
POST /api/ai_task/tasks/{taskId}/upload
```

在任务上下文中上传附件（合同文件、数据表等）。

**请求格式**：`multipart/form-data`

| 字段 | 类型 | 说明 |
|------|------|------|
| `file` | file | 要上传的文件 |

---

### 2.2 实时事件流 (SSE)

```
GET /api/ai/events
```

通过 Server-Sent Events 实时接收任务执行进度。

**调用方式**（必须先建立 SSE 连接，再发起任务）：

```javascript
// 1. 先建立 SSE 连接
const eventSource = new EventSource(
  "https://api.infinisynapse.cn/api/ai/events",
  { headers: { Authorization: "Bearer sk-xxxx" } }
);

// 2. 监听事件
eventSource.addEventListener("progress", (e) => {
  const data = JSON.parse(e.data);
  console.log(`进度: ${data.progress}%`);
});

eventSource.addEventListener("complete", (e) => {
  const data = JSON.parse(e.data);
  console.log("任务完成!", data);
});

// 3. 再发起任务（带上 connId）
await fetch("https://api.infinisynapse.cn/api/ai/message", {
  method: "POST",
  headers: { "Authorization": "Bearer sk-xxxx", "Content-Type": "application/json" },
  body: JSON.stringify({
    connId: connId,
    mode: "act",
    taskType: "newTask",
    query: "分析这份合同的风险"
  })
});
```

**SSE 事件类型**：

| 事件类型 | 说明 |
|----------|------|
| `connected` | SSE 连接建立，返回 `connId` |
| `progress` | 任务进度更新 |
| `status_change` | 任务状态变更 |
| `message` | Agent 输出消息 |
| `complete` | 任务完成，包含结果摘要 |
| `error` | 任务出错 |

---

### 2.3 简单查询

```
POST /v1/query
```

适用于简单的同步分析场景，无需 SSE 连接。

**请求格式**：

```json
{
  "query": "分析最近一周的销售数据，找出下滑最明显的品类",
  "data_source": "your_datasource_id"
}
```

**代码示例**（来自官方比赛文档）：

```python
import requests

response = requests.post(
    "https://api.infinisynapse.cn/v1/query",
    headers={"Authorization": "Bearer sk-xxxx"},
    json={
        "query": "分析最近一周的销售数据，找出下滑最明显的品类",
        "data_source": "your_datasource_id"
    }
)
print(response.json())
```

---

### 2.4 工作区与文件

任务完成后，可通过以下端点获取输出产物。

#### 2.4.1 获取工作区文件列表

```
GET /api/ai_task/tasks/{taskId}/workspace
```

**响应格式**：

```json
{
  "files": [
    {
      "name": "report.md",
      "type": "markdown",
      "size": 15240,
      "url": "/api/ai_task/tasks/{taskId}/files/report.md"
    },
    {
      "name": "chart_1.svg",
      "type": "image",
      "size": 28400,
      "url": "/api/ai_task/tasks/{taskId}/files/chart_1.svg"
    },
    {
      "name": "report.pdf",
      "type": "pdf",
      "size": 102400,
      "url": "/api/ai_task/tasks/{taskId}/files/report.pdf"
    }
  ]
}
```

---

#### 2.4.2 下载/预览文件

```
GET /api/ai_task/tasks/{taskId}/files/{filename}
```

用于下载任务生成的报告、图表等产物。

**预览专用**：

```
GET /api/ai_task/tasks/{taskId}/files/{filename}?preview=true
```

支持预览 SVG、Markdown、PDF 文件。

---

### 2.5 数据源管理

#### 2.5.1 注册数据库连接

```
POST /api/ai_database/add
```

将用户的数据库注册为 InfiniSynapse 数据源。

```json
{
  "name": "yugan_study_db",
  "type": "mysql",
  "host": "your-db-host",
  "port": 3306,
  "database": "your_database",
  "username": "readonly_user",
  "password": "encrypted_password"
}
```

> ⚠️ 连接凭据仅瞬时过境，不落库不落日志。建议使用只读账号。

**注册后**，在创建任务时引用：

```json
{
  "dataSources": [
    {"type": "database", "id": "yugan_study_db"}
  ]
}
```

---

#### 2.5.2 数据洞察查询

```
POST /api/insights/ask
```

直接对已注册的数据源发起查询。

---

### 2.6 知识库 (RAG)

#### 2.6.1 保存到知识库

```
POST /api/rag/save
```

将分析产生的结构化知识固化为可复用的知识库条目。

```json
{
  "taskId": "task-id",
  "knowledgeType": "contract_rule",
  "content": {
    "rule": "押金返还风险",
    "triggers": ["未约定返还时间", "未说明扣除条件"],
    "riskLevel": "medium",
    "advice": "建议补充押金返还具体时间..."
  }
}
```

---

### 2.7 分享与发布

#### 2.7.1 设置分享

```
POST /api/share/set
```

```json
{
  "taskId": "task-id",
  "type": "public",
  "expiresAt": "2026-08-26T00:00:00Z"
}
```

#### 2.7.2 公开任务页

```
GET /api/share/public/{taskId}
```

生成免登录可访问的任务结果页面（含可核验的 taskId）。

#### 2.7.3 公开文件预览

```
GET /api/share/public/{taskId}/files/{filename}
```

---

## 3. 请求/响应格式

### 通用请求头

```
Content-Type: application/json
Authorization: Bearer sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

### 通用响应格式

**成功响应**：

```json
{
  "taskId": "uuid-v4",
  "status": "completed",
  "data": {},
  "tokensUsed": 12345
}
```

**错误响应**：

```json
{
  "error": {
    "code": "AUTH_FAILED",
    "message": "API Key 无效或已过期"
  }
}
```

### HTTP 状态码

| 状态码 | 说明 |
|--------|------|
| `200` | 请求成功 |
| `201` | 任务创建成功 |
| `400` | 请求参数错误 |
| `401` | 认证失败（API Key 无效） |
| `403` | 权限不足 |
| `404` | 资源不存在 |
| `429` | 请求频率过高 |
| `500` | 服务器内部错误 |

---

## 4. 异步任务模式

InfiniSynapse 核心采用 **异步任务模式**，这是平台最重要的架构特点：

```
┌──────────┐     ┌─────────────────┐     ┌──────────────┐
│  你的应用  │────▶│ POST /api/ai/    │────▶│ InfiniSynapse │
│  (Client) │     │ message (newTask)│     │   任务队列     │
└──────────┘     └─────────────────┘     └──────┬───────┘
       ▲                                        │
       │  SSE /api/ai/events                    ▼
       │  (实时推送进度/结果)           ┌──────────────┐
       ├──────────────────────────────│   Agent 执行  │
       │                              │  (数据分析)    │
       │  GET /api/ai_task/tasks/{id} └──────────────┘
       │  (轮询状态)
       │
       │  GET /api/ai_task/tasks/{id}/workspace
       ├──────────────────────────────▶ 获取报告/图表/数据
```

**两种结果获取方式**：

| 方式 | 端点 | 适用场景 |
|------|------|----------|
| SSE 实时推送 | `GET /api/ai/events` | 需要实时进度展示的交互式应用 |
| 轮询查询 | `GET /api/ai_task/tasks/{id}` | 简单集成、后台任务 |
| 简单查询 | `POST /v1/query` | 短耗时、同步等待场景 |

---

## 5. 代码示例

### 5.1 完整的 ContractGuard 集成示例（Python）

```python
import requests
import json
import time

BASE_URL = "https://api.infinisynapse.cn"
API_KEY = "sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"  # 环境变量读取

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json"
}

def create_contract_analysis_task(contract_text: str) -> dict:
    """创建合同风险分析任务"""
    
    # 步骤 1: 建立 SSE 连接（简化版，生产环境用 aiohttp/httpx）
    # 此处以轮询方式演示
    
    # 步骤 2: 创建任务
    payload = {
        "mode": "act",
        "taskType": "newTask",
        "query": f"""请对以下合同进行风险分析：
        
## 角色
你是 ContractGuard，专业的合同风险分析 Agent。

## 分析规则
请按照 CC_Risk_Knowledge 知识库中的规则进行审核：
1. 押金返还风险
2. 维修责任风险
3. 提前退租风险
4. 单方面进入房屋风险

## 评分规则
- 高风险项：-20分
- 中风险项：-10分
- 低风险项：-5分

## 输出要求
生成包含风险评分、风险清单、沟通建议、行动清单和签署建议的完整报告。

## 合同内容
{contract_text}""",
        "context": {
            "systemPrompt": "你是 ContractGuard，专业的合同风险分析 Agent。严格按照 CC_Risk_Knowledge 知识库规则进行分析。",
            "knowledgeBases": ["CC_Risk_Knowledge"]
        },
        "autoApprovalSettings": {
            "enableWebSearch": False
        }
    }
    
    resp = requests.post(
        f"{BASE_URL}/api/ai/message",
        headers=headers,
        json=payload,
        timeout=30
    )
    resp.raise_for_status()
    task_data = resp.json()
    
    return task_data


def poll_task_result(task_id: str, max_wait: int = 300, interval: int = 5) -> dict:
    """轮询等待任务完成"""
    
    elapsed = 0
    while elapsed < max_wait:
        resp = requests.get(
            f"{BASE_URL}/api/ai_task/tasks/{task_id}",
            headers=headers
        )
        resp.raise_for_status()
        task = resp.json()
        
        status = task.get("status")
        if status == "completed":
            return task
        elif status == "failed":
            raise Exception(f"任务失败: {task.get('error')}")
        
        print(f"任务进行中... ({task.get('progress', '?')}%)")
        time.sleep(interval)
        elapsed += interval
    
    raise TimeoutError(f"任务超时 ({max_wait}s)")


def download_report(task_id: str, output_path: str):
    """下载分析报告"""
    
    import shutil
    
    # 获取工作区文件列表
    resp = requests.get(
        f"{BASE_URL}/api/ai_task/tasks/{task_id}/workspace",
        headers=headers
    )
    files = resp.json().get("files", [])
    
    # 下载 Markdown 报告
    for f in files:
        if f["name"].endswith(".md"):
            file_resp = requests.get(
                f"{BASE_URL}/api/ai_task/tasks/{task_id}/files/{f['name']}",
                headers=headers,
                stream=True
            )
            with open(output_path, "wb") as out:
                shutil.copyfileobj(file_resp.raw, out)
            print(f"报告已下载: {output_path}")
            return
    
    print("未找到 Markdown 报告文件")


# ---- 使用示例 ----
if __name__ == "__main__":
    # 读取合同文件
    with open("租赁合同.txt", "r", encoding="utf-8") as f:
        contract = f.read()
    
    # 创建分析任务
    result = create_contract_analysis_task(contract)
    task_id = result["taskId"]
    print(f"任务已创建: {task_id}")
    
    # 等待完成
    final = poll_task_result(task_id, max_wait=600)
    print(f"任务完成! 消耗 Token: {final.get('tokensUsed')}")
    
    # 下载报告
    download_report(task_id, "contract_risk_report.md")
```

### 5.2 Node.js 示例

```javascript
const INFINI_BASE = "https://api.infinisynapse.cn";
const API_KEY = process.env.INFINISYNAPSE_API_KEY;

async function createTask(query, systemPrompt) {
  const res = await fetch(`${INFINI_BASE}/api/ai/message`, {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${API_KEY}`,
      "Content-Type": "application/json"
    },
    body: JSON.stringify({
      mode: "act",
      taskType: "newTask",
      query,
      context: { systemPrompt },
      autoApprovalSettings: { enableWebSearch: true }
    })
  });
  return res.json();
}

async function pollUntilDone(taskId, maxWaitMs = 300000) {
  const start = Date.now();
  while (Date.now() - start < maxWaitMs) {
    const res = await fetch(
      `${INFINI_BASE}/api/ai_task/tasks/${taskId}`,
      { headers: { Authorization: `Bearer ${API_KEY}` } }
    );
    const task = await res.json();
    if (task.status === "completed") return task;
    if (task.status === "failed") throw new Error(task.error?.message);
    await new Promise(r => setTimeout(r, 5000));
  }
  throw new Error("Task timeout");
}
```

### 5.3 注册数据源示例

```bash
curl -X POST "https://api.infinisynapse.cn/api/ai_database/add" \
  -H "Authorization: Bearer sk-xxxx" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "my_contracts_db",
    "type": "mysql",
    "host": "db.example.com",
    "port": 3306,
    "database": "contracts",
    "username": "readonly",
    "password": "***"
  }'
```

### 5.4 多轮追问示例

```bash
# 第一轮：创建任务
curl -X POST "https://api.infinisynapse.cn/api/ai/message" \
  -H "Authorization: Bearer sk-xxxx" \
  -H "Content-Type: application/json" \
  -d '{
    "connId": "conn-abc123",
    "mode": "act",
    "taskType": "newTask",
    "query": "分析这份租赁合同的风险"
  }'

# 第二轮：追问
curl -X POST "https://api.infinisynapse.cn/api/ai/message" \
  -H "Authorization: Bearer sk-xxxx" \
  -H "Content-Type: application/json" \
  -d '{
    "connId": "conn-abc123",
    "taskType": "askResponse",
    "taskId": "returned-task-id",
    "query": "押金返还条款具体有哪些风险？"
  }'
```

---

## 6. 错误处理与最佳实践

### 6.1 安全要求

| 规则 | 说明 |
|------|------|
| 🔐 Key 仅存服务端 | API Key 绝不出现在前端代码、URL、LocalStorage 或代码仓库 |
| 🔐 环境变量注入 | 使用 `process.env` 或密钥管理服务 |
| 🔐 连接凭据不落盘 | 数据库连接密码仅瞬时过境 |
| 🔐 HTTPS Only | 所有请求走 HTTPS |

### 6.2 可靠性设计

| 模式 | 说明 |
|------|------|
| 🔄 超时控制 | 设置合理的请求超时（建议 300-600 秒） |
| 🔄 网络重试 | 实现指数退避重试（最多 3 次） |
| 🔄 断线恢复 | SSE 断开后重连并恢复快照 |
| 🔄 降级策略 | AI 不可用时切换到本地兜底模板 |
| 🔄 任务持久化 | 保存 taskId，支持跨会话恢复 |

### 6.3 常见错误码

| 错误码 | 原因 | 解决方案 |
|--------|------|----------|
| `AUTH_FAILED` | API Key 无效 | 检查 Key 是否正确、是否过期 |
| `RATE_LIMITED` | 请求频率过高 | 实现请求节流，退避重试 |
| `TASK_TIMEOUT` | 任务执行超时 | 减小数据量或延长超时设置 |
| `INSUFFICIENT_TOKENS` | Token 额度不足 | 充值或等待额度重置 |

---

## 7. API 端点速查表

| 方法 | 端点 | 用途 |
|------|------|------|
| `POST` | `/api/ai/message` | 创建分析任务 / 追问 |
| `GET` | `/api/ai/events` | SSE 实时事件流 |
| `POST` | `/v1/query` | 简单同步查询 |
| `GET` | `/api/ai_task/tasks/{taskId}` | 查询任务状态 |
| `DELETE` | `/api/ai_task/tasks/{taskId}` | 删除任务 |
| `POST` | `/api/ai_task/tasks/{taskId}/upload` | 任务内上传文件 |
| `GET` | `/api/ai_task/tasks/{taskId}/workspace` | 获取工作区文件列表 |
| `GET` | `/api/ai_task/tasks/{taskId}/files/{name}` | 下载/预览文件 |
| `POST` | `/api/ai_database/add` | 注册数据源 |
| `POST` | `/api/insights/ask` | 数据洞察查询 |
| `POST` | `/api/rag/save` | 保存到知识库 |
| `POST` | `/api/share/set` | 设置分享 |
| `GET` | `/api/share/public/{taskId}` | 公开任务页 |

---

## 附录：官方资源

| 资源 | 地址 |
|------|------|
| 📘 官方文档 | https://infinisynapse.com/en/docs |
| 🖥️ Web 控制台 | https://app.infinisynapse.cn/tasks |
| 🧰 Agent 工具市场 | https://www.infinisynapse.cn |
| 📦 平台主页 | https://infinisynapse.cn |
| 🏆 Vibe Coding 大赛 | https://infinisynapse.cn/contest/vibe-coding/gallery |

> **注**：本文档基于 InfiniSynapse 官方比赛文档、参赛作品集成说明及公开资料整理。完整的 Server API Reference 见 https://infinisynapse.com/en/docs 侧栏导航。