# 🛡️ ContractGuard Agent — Server API 完整调用示例

> 本文档演示如何通过 InfiniSynapse Server API 调用预配置的 ContractGuard 合同风险分析 Agent。

---

## 重要说明：Agent 调用机制

InfiniSynapse 与传统低代码 Agent 平台（Dify/Coze）的架构差异：

| 传统平台 | InfiniSynapse |
|----------|---------------|
| 先创建 Agent → 获得 Agent ID → 通过 ID 调用 | **Agent 定义内联于每次 API 调用** |
| Agent 配置存储在平台侧 | Agent 配置由调用方在请求中携带 |
| 调用时只需传 `agent_id` + 输入 | 调用时传完整的 `context.systemPrompt` + `query` |

**这意味着**：你不会获得一个 `agent-abc123` 这样的 ID。你在 `/tasks` 页面保存的工作流模板，是给 Web 控制台用的。通过 API 调用时，Agent 的"身份"由你在请求中携带的 System Prompt 和知识库配置决定。

> ✅ **好消息**：你只需要把 ContractGuard 的 System Prompt **写一次**，然后封装在你的后端代码中，每次调用时注入即可——效果完全等同于"调用预配置 Agent"。

---

## 一、Endpoint URL

```
POST https://api.infinisynapse.cn/api/ai/message
```

---

## 二、Header 鉴权方式

```
Authorization: Bearer sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
Content-Type: application/json
```

获取 API Key：登录 https://app.infinisynapse.cn → 设置 → API Keys → 创建密钥（格式 `sk-` 开头）

---

## 三、Agent 配置传递方式

Agent 的身份和行为通过请求体中的 **`context`** 对象来定义：

```json
"context": {
  "systemPrompt": "你是 ContractGuard，专业的合同风险分析 Agent...",
  "knowledgeBases": ["CC_Risk_Knowledge"]
}
```

| 字段 | 作用 |
|------|------|
| `context.systemPrompt` | 定义 Agent 角色、分析规则、输出格式 |
| `context.knowledgeBases` | 绑定 RAG 知识库（如 `CC_Risk_Knowledge`） |

> 📌 **这就是你的 "Agent ID"**——每次调用时携带相同的 `context`，效果等同于调用同一个 Agent。

---

## 四、完整请求 JSON 示例

### 场景：用户上传了一份房屋租赁合同，要求 ContractGuard 进行风险分析

```json
{
  "mode": "act",
  "taskType": "newTask",
  "query": "请对以下合同进行完整的风险分析，识别所有风险点并给出签署建议。\n\n## 合同内容\n甲方（出租方）：张三\n乙方（承租方）：李四\n\n一、房屋基本情况\n甲方将位于北京市朝阳区XX路XX号XX室出租给乙方使用。\n\n二、租赁期限\n租赁期限为一年，自2026年8月1日至2027年7月31日。\n\n三、押金条款\n乙方需支付押金人民币6000元。退租时经甲方检查确认无误后返还。\n\n四、维修责任\n租赁期间房屋及附属设施的全部维修责任由乙方承担。\n\n五、提前退租\n若乙方提前退租，需支付全部剩余租金作为违约金。\n\n六、甲方权利\n甲方在租赁期间有权随时进入房屋检查，并可自行处理乙方物品。",
  "context": {
    "systemPrompt": "你是 ContractGuard，专业的合同风险分析 Agent。\n\n## 你的职责\n1. 自动识别合同类型（租赁合同/劳动合同/服务合同等）\n2. 调用 CC_Risk_Knowledge 知识库中的风险规则逐条审核\n3. 计算综合风险评分，输出风险等级和签署建议\n4. 为每个风险提供温和版和坚定版沟通话术\n\n## 风险识别规则（房屋租赁合同）\n- 押金返还风险：未约定返还时间 / 未说明扣除条件 / 依赖出租方主观判断 → 中/高风险\n- 维修责任风险：全部由承租方承担 / 未区分自然损耗和人为损坏 → 高风险\n- 提前退租风险：违约金>2个月租金 / 要求支付全部剩余租金 / 未提供解除路径 → 中/高风险\n- 单方面进入房屋风险：未经同意可进入 / 可自行处理物品 → 高风险\n\n## 评分规则\n- 高风险项：-20分\n- 中风险项：-10分\n- 低风险项：-5分\n- 涉及人身安全或财产权：额外-10分\n- 最低0分\n\n## 最终等级\n- 80-100分：低风险，可以签署\n- 60-79分：中风险，建议确认部分条款后签署\n- 40-59分：高风险，建议修改关键条款后再签\n- 0-39分：极高风险，不建议直接签署\n\n## 输出格式\n生成包含以下内容的 Markdown 报告：\n1. 综合风险评分与等级\n2. 识别到的风险清单（按严重程度排序，含触发条款原文）\n3. 📋 签署前行动清单（每个风险附沟通话术）\n4. 最终签署建议",
    "knowledgeBases": ["CC_Risk_Knowledge"]
  },
  "autoApprovalSettings": {
    "enableWebSearch": false
  }
}
```

---

## 五、响应 JSON 示例

### 5.1 任务创建成功（异步模式）

```json
{
  "taskId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "connId": "conn-abc123def456",
  "status": "created",
  "message": "任务已成功创建"
}
```

### 5.2 轮询任务状态（异步模式）

```
GET https://api.infinisynapse.cn/api/ai_task/tasks/a1b2c3d4-e5f6-7890-abcd-ef1234567890
```

**执行中**：

```json
{
  "taskId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "status": "running",
  "progress": 60,
  "tokensUsed": 8500
}
```

**已完成**：

```json
{
  "taskId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "status": "completed",
  "progress": 100,
  "tokensUsed": 15600,
  "result": {
    "summary": "合同综合风险评分 25 分，等级：极高风险，不建议直接签署。识别到 4 项风险：维修责任全部由承租方承担（高）、甲方可随时进入并处理物品（高）、提前退租需支付全部剩余租金（高）、押金返还未明确时间和扣除条件（中）。",
    "files": [
      { "name": "contract_risk_report.md", "type": "markdown", "size": 8500 },
      { "name": "risk_radar_chart.svg", "type": "image", "size": 15000 }
    ]
  }
}
```

### 5.3 获取报告内容

```
GET https://api.infinisynapse.cn/api/ai_task/tasks/a1b2c3d4-e5f6-7890-abcd-ef1234567890/files/contract_risk_report.md
```

**响应**（Markdown 正文）：

```markdown
# 📋 合同风险分析报告

## 综合评估
- **风险评分**：25 / 100
- **风险等级**：🔴 极高风险
- **签署建议**：不建议直接签署，需大幅修改关键条款

## 识别到的风险清单

### 1. 🔴 维修责任风险（高风险，-20分）
- **触发条款**："租赁期间房屋及附属设施的全部维修责任由乙方承担"
- **问题**：未区分自然损耗与人为损坏，将全部维修责任转嫁承租方
- **法律依据**：《民法典》第712条，出租人应履行维修义务

### 2. 🔴 单方面进入房屋风险（高风险，-20分）  
- **触发条款**："甲方有权随时进入房屋检查，并可自行处理乙方物品"
- **问题**：侵犯承租方隐私权和财产权，触发特殊风险额外扣分

### 3. 🔴 提前退租风险（高风险，-20分）
- **触发条款**："若乙方提前退租，需支付全部剩余租金作为违约金"
- **问题**：违约金畸高，远超市场惯例（1个月租金）

### 4. 🟡 押金返还风险（中风险，-10分）
- **触发条款**："退租时经甲方检查确认无误后返还"
- **问题**：返还时间不明、条件依赖出租方主观判断

### 额外扣分
- 涉及财产权（物品处置权）：**-5分**
- 涉及人身权（隐私权、居住权）：**-5分**

## 📋 签署前行动清单

| 序号 | 风险项 | 沟通话术（温和版） |
|------|--------|-------------------|
| 1 | 维修责任 | "建议分一下情况：正常使用造成的损坏由出租方负责，使用不当的由我们负责。" |
| 2 | 进入房屋 | "希望约定甲方进入前需提前24小时通知，且不能随意处置我们的私人物品。" |
| 3 | 提前退租 | "按市场惯例支付1个月租金作为违约金，如果能找到下一任租客，也希望减免。" |
| 4 | 押金返还 | "建议补充押金返还的具体时间，比如'退租验收完成后7个工作日内返还'。" |

## ✅ 最终建议
**不建议直接签署**。建议就上述 4 项条款与出租方协商修改，修改后重新审核。
```

---

## 六、同步调用方式

InfiniSynapse 提供了两个层级的"同步"调用：

### 方式一：`/v1/query`（轻量同步，推荐用于短耗时场景）

适合分析内容较短（<5000字合同）场景：

```bash
curl -X POST "https://api.infinisynapse.cn/v1/query" \
  -H "Authorization: Bearer sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "你是ContractGuard合同风险分析Agent。请分析以下租赁合同的风险：\n\n甲方将房屋出租给乙方，租期一年。押金6000元退租时返还。全部维修由乙方承担。提前退租需支付全部剩余租金。甲方可随时进入检查。",
    "context": {
      "systemPrompt": "你是 ContractGuard，严格按照风险规则进行分析。",
      "knowledgeBases": ["CC_Risk_Knowledge"]
    }
  }'
```

**响应（同步返回，无需轮询）**：

```json
{
  "taskId": "quick-a1b2c3d4",
  "status": "completed",
  "tokensUsed": 4500,
  "data": {
    "text": "# 📋 合同风险分析报告\n\n## 综合评估\n- **风险评分**：30 / 100\n- **风险等级**：🔴 极高风险\n..."
  }
}
```

### 方式二：`/api/ai/message` + 轮询（标准异步，推荐用于深度分析）

适合长合同、需要联网检索或生成多文件产物的场景：

```python
import requests
import time

BASE = "https://api.infinisynapse.cn"
HEADERS = {
    "Authorization": "Bearer sk-xxxxxxxxxxxx",
    "Content-Type": "application/json"
}

# 1. 提交任务
resp = requests.post(f"{BASE}/api/ai/message", headers=HEADERS, json={
    "mode": "act",
    "taskType": "newTask",
    "query": "请分析以下合同的风险：\n\n（合同内容）",
    "context": {
        "systemPrompt": "你是 ContractGuard...",
        "knowledgeBases": ["CC_Risk_Knowledge"]
    }
})
task_id = resp.json()["taskId"]

# 2. 同步等待完成（轮询）
for _ in range(120):  # 最多等 10 分钟
    task = requests.get(
        f"{BASE}/api/ai_task/tasks/{task_id}",
        headers=HEADERS
    ).json()
    if task["status"] == "completed":
        break
    elif task["status"] == "failed":
        raise Exception(task.get("error"))
    time.sleep(5)

# 3. 获取结果
files = requests.get(
    f"{BASE}/api/ai_task/tasks/{task_id}/workspace",
    headers=HEADERS
).json()["files"]

report = requests.get(
    f"{BASE}/api/ai_task/tasks/{task_id}/files/{files[0]['name']}",
    headers=HEADERS
).text

print(report)  # 或写入文件
```

---

## 七、cURL 一行命令（直接复制可用）

将以下内容替换 `sk-YOUR_KEY` 和合同文本后直接运行：

```bash
curl -s -X POST "https://api.infinisynapse.cn/api/ai/message" \
  -H "Authorization: Bearer sk-YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "mode": "act",
    "taskType": "newTask",
    "query": "你是ContractGuard合同风险分析Agent。请对以下合同进行风险审核：\n甲方将北京市朝阳区XX路房屋出租给乙方，租期1年。押金6000元，退租时经甲方检查无误后返还。全部维修由乙方承担。提前退租需支付全部剩余租金。甲方可随时进入检查并自行处理物品。",
    "context": {
      "systemPrompt": "你是ContractGuard。按规则审核：押金返还(未约定时间/扣除条件/依赖主观判断→中高风险)、维修责任(全部由承租方承担/未区分损耗→高风险)、提前退租(违约金>2月租金/支付全部剩余→中高风险)、单方进入(未经同意可进入/可处理物品→高风险)。高风险-20分,中风险-10分,低风险-5分,人身财产权额外-10分。输出:风险评分与等级、风险清单、行动清单(含沟通话术)、签署建议。",
      "knowledgeBases": ["CC_Risk_Knowledge"]
    }
  }'
```

---

## 八、封装为可复用函数（生产级）

```python
# contractguard.py — 封装后一行调用
import requests
import time
import os

BASE_URL = "https://api.infinisynapse.cn"
API_KEY = os.environ["INFINISYNAPSE_API_KEY"]

CONTRACTGUARD_SYSTEM_PROMPT = """你是 ContractGuard，专业的合同风险分析 Agent。

## 风险识别规则（房屋租赁合同）
- 押金返还风险：未约定返还时间/未说明扣除条件/依赖出租方主观判断 → 中/高风险
- 维修责任风险：全部由承租方承担/未区分自然损耗和人为损坏 → 高风险
- 提前退租风险：违约金>2个月租金/要求支付全部剩余租金 → 中/高风险
- 单方面进入房屋风险：未经同意可进入/可自行处理物品 → 高风险

## 评分规则
- 高风险：-20分 | 中风险：-10分 | 低风险：-5分
- 涉及人身安全/财产权：额外-10分 | 最低0分

## 等级判定
80-100:低风险可签署 | 60-79:中风险建议确认 | 40-59:高风险需修改 | 0-39:极高风险不建议

## 输出
Markdown报告：风险评分与等级 → 风险清单(含触发原文) → 📋签署前行动清单(温和版话术) → 签署建议"""


def analyze_contract(contract_text: str, sync: bool = True, timeout: int = 600) -> dict:
    """
    调用 ContractGuard Agent 分析合同风险。

    Args:
        contract_text: 合同文本内容
        sync: True=同步等待结果, False=返回taskId后立即返回
        timeout: 同步模式下的最大等待秒数

    Returns:
        {
            "task_id": "xxx",
            "status": "completed|running|...",
            "risk_score": 25,
            "risk_level": "极高风险",
            "report": "Markdown 报告全文",
            "tokens_used": 15600
        }
    """
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }

    # 创建任务
    resp = requests.post(f"{BASE_URL}/api/ai/message", headers=headers, json={
        "mode": "act",
        "taskType": "newTask",
        "query": f"请对以下合同进行完整风险分析：\n\n{contract_text}",
        "context": {
            "systemPrompt": CONTRACTGUARD_SYSTEM_PROMPT,
            "knowledgeBases": ["CC_Risk_Knowledge"]
        }
    }, timeout=30)
    resp.raise_for_status()
    result = resp.json()
    task_id = result["taskId"]

    if not sync:
        return {"task_id": task_id, "status": "created"}

    # 同步等待
    start = time.time()
    while time.time() - start < timeout:
        task = requests.get(
            f"{BASE_URL}/api/ai_task/tasks/{task_id}", headers=headers
        ).json()

        if task["status"] == "completed":
            # 获取报告
            ws = requests.get(
                f"{BASE_URL}/api/ai_task/tasks/{task_id}/workspace",
                headers=headers
            ).json()

            report = ""
            for f in ws.get("files", []):
                if f["name"].endswith(".md"):
                    report = requests.get(
                        f"{BASE_URL}/api/ai_task/tasks/{task_id}/files/{f['name']}",
                        headers=headers
                    ).text
                    break

            return {
                "task_id": task_id,
                "status": "completed",
                "report": report,
                "tokens_used": task.get("tokensUsed", 0)
            }

        elif task["status"] == "failed":
            return {
                "task_id": task_id,
                "status": "failed",
                "error": task.get("error", {}).get("message", "未知错误")
            }

        time.sleep(5)

    return {"task_id": task_id, "status": "timeout"}


# ===== 使用 =====
if __name__ == "__main__":
    contract = """
    甲方将位于北京市朝阳区XX路XX室出租给乙方。
    租期1年，押金6000元，退租时经甲方检查无误后返还。
    全部维修由乙方承担。提前退租需支付全部剩余租金。
    甲方可随时进入检查并自行处理物品。
    """

    result = analyze_contract(contract, sync=True, timeout=300)
    
    if result["status"] == "completed":
        print(result["report"])
        # 保存到文件
        with open("contract_risk_report.md", "w") as f:
            f.write(result["report"])
    else:
        print(f"任务状态: {result['status']}, taskId: {result['task_id']}")
```

---

## 九、多轮追问示例

对同一份合同进行追问（复用 `taskId`）：

```bash
# 第一轮：完整分析
curl -X POST "https://api.infinisynapse.cn/api/ai/message" \
  -H "Authorization: Bearer sk-YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "connId": "contract-session-001",
    "mode": "act",
    "taskType": "newTask",
    "query": "分析这份租赁合同的风险：\n（合同内容）",
    "context": {
      "systemPrompt": "你是 ContractGuard...",
      "knowledgeBases": ["CC_Risk_Knowledge"]
    }
  }'

# 第二轮：追问押金条款
curl -X POST "https://api.infinisynapse.cn/api/ai/message" \
  -H "Authorization: Bearer sk-YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "connId": "contract-session-001",
    "taskType": "askResponse",
    "taskId": "第一轮返回的taskId",
    "query": "押金条款具体怎么修改？给我一个修改后的条款模板",
    "context": {
      "systemPrompt": "你是 ContractGuard..."
    }
  }'
```

---

## 十、总结对照表

| 你的需求 | 实现方式 |
|----------|----------|
| **Endpoint URL** | `POST https://api.infinisynapse.cn/api/ai/message` |
| **Header 鉴权** | `Authorization: Bearer sk-xxxx` |
| **Agent ID 传递** | 通过 `context.systemPrompt` + `context.knowledgeBases` 内联定义（无独立 Agent ID） |
| **Request JSON** | 见第四部分完整示例 |
| **Response JSON** | 见第五部分：创建返回 `taskId`，轮询获取状态/结果，下载报告文件 |
| **同步调用** | 轻量用 `POST /v1/query`（直接返回结果）；标准用轮询等待 `completed` |

> 💡 **实践建议**：将 System Prompt 定义为常量存入代码或配置中心，每次调用时注入——这就是你的"Agent 模板"。效果与 Dify/Coze 的 Agent ID 调用完全一致。