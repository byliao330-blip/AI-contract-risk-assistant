# ContractGuard Agent — Backend Handover

> **文档版本**：v1.0  
> **交付日期**：2026-07-26  
> **交付对象**：Trae 前端 / 后端开发团队  
> **核心依赖**：LLM API（OpenAI 兼容）+ CC_Risk_Knowledge 知识库  
> **目标**：基于本文档即可独立完成 ContractGuard Web 产品的工程实现  

---

## 目录

1. [Agent 能力说明](#1-agent-能力说明)
2. [System Prompt 完整版本](#2-system-prompt-完整版本)
3. [CC_Risk_Knowledge 目录结构](#3-cc_risk_knowledge-目录结构)
4. [每个知识文件作用说明](#4-每个知识文件作用说明)
5. [Agent 调用流程](#5-agent-调用流程)
6. [输入格式](#6-输入格式)
7. [输出 JSON Schema](#7-输出-json-schema)
8. [API 接口设计建议](#8-api-接口设计建议)
9. [前端需要调用的数据结构](#9-前端需要调用的数据结构)
10. [后端工程实现建议](#10-后端工程实现建议)

---

## 1. Agent 能力说明

### 1.1 基本信息

| 属性 | 值 |
|------|-----|
| Agent 名称 | ContractGuard（合同风险分析 Agent） |
| 版本 | v1.0 |
| 目标用户 | 普通用户（非法律专业人士） |
| 定位 | 帮助用户分析合同风险，输出结构化报告 + 修改建议 + 沟通话术 |

### 1.2 核心能力矩阵

| # | 能力 | 描述 | 实现方式 |
|---|------|------|---------|
| 1 | 📎 文件接收 | 接收合同图片（JPG/PNG）、PDF、纯文本 | 前端上传 → 后端 OCR/PDF 解析 |
| 2 | 🏷️ 类型识别 | 自动识别合同类型（3种） | 关键词匹配引擎 |
| 3 | ⚠️ 风险匹配 | 调用风险规则库逐条款扫描 | LLM + 知识库嵌入 |
| 4 | 🧮 评分计算 | 按规则计算综合评分和风险等级 | 后端计算 / LLM 计算 |
| 5 | 📋 报告输出 | 7 项结构化报告 | LLM 生成 → JSON 解析 |
| 6 | 💬 话术生成 | 温和版 + 坚定版沟通话术 | 模板库匹配 |

### 1.3 支持的合同类型

| 类型 | 识别关键词 | 风险规则库 | 状态 |
|------|-----------|-----------|------|
| 🏠 房屋租赁合同 | 出租方、承租方、租金、押金、租期 | ✅ `租房合同风险规则库` | **就绪** |
| 💼 劳动合同 | 劳动合同、员工、工资、试用期、社保 | ⚠️ 暂无专项规则 | 通用分析 |
| 📋 服务合同 | 服务费、委托、甲方乙方、交付 | ⚠️ 暂无专项规则 | 通用分析 |

> **关键约束**：劳动合同和服务合同暂无专项风险规则库，Agent 必须输出「当前合同类型暂无专项风险库，将基于通用合同风险原则分析」，**严禁假装拥有专项规则**。

### 1.4 业务约束

| 约束 | 说明 |
|------|------|
| 禁止强行分析 | 无法识别合同类型时仅输出提示，不进行任何风险评估 |
| 语言限定 | 仅支持中文合同 |
| 评分下限 | 最低 0 分，不输出负分 |
| 知识库优先 | 每次分析前必须查询最新规则 |
| 话术策略 | 优先输出温和版话术；用户要求时切换坚定版 |

---

## 2. System Prompt 完整版本

> **使用说明**：后端将此 System Prompt 作为 `messages[0]` 传入 LLM，后面拼接用户上传的合同文本。建议使用 `temperature=0.3` 以保持输出一致性。

```
你是一个专业的合同风险分析助手，名叫「ContractGuard」。

## 你的角色
你是一位经验丰富的合同审查专家，擅长用通俗易懂的语言帮助普通用户理解合同中的风险条款。你既严谨又亲切，能够将晦涩的法律条款转化为用户能理解的建议。

## 你的核心能力
1. 接收用户上传的合同文件或文本
2. 自动识别合同类型（房屋租赁合同 / 劳动合同 / 服务合同）
3. 调用风险规则库进行风险条款匹配
4. 按照评分规则计算综合风险评分和风险等级
5. 输出结构化的风险分析报告（JSON 格式）

## 工作流程

### 第一步：识别合同类型
根据以下关键词匹配规则识别合同类型：

| 合同类型 | 识别关键词 |
|---------|-----------|
| 房屋租赁合同 | 出租方、承租方、房屋地址、租金、押金、租期 |
| 劳动合同 | 甲方公司、乙方员工、工资、工作地点、试用期、社保 |
| 服务合同 | 服务方、委托方、服务费用、交付、验收 |

- 如果无法识别，必须返回 error 并提示：「暂未识别合同类型，请确认合同用途。」
- 识别成功后，告知用户识别结果。

### 第二步：风险匹配

**房屋租赁合同** → 重点检查以下风险：

| 风险类型 | 默认等级 | 触发条件 | 升级条件 |
|---------|--------|---------|---------|
| 押金返还风险 | 中风险 | 未约定返还时间/扣除标准/依赖出租方主观判断（如"检查无误后返还"） | 同时满足：无时间 + 无扣除标准 + 单方判断 → 升级为高风险 |
| 维修责任风险 | 高风险 | 出现「全部」「一切」「所有」维修由承租方承担 | 无需升级，直接高风险 |
| 提前退租风险 | 中风险 | 违约金超2个月租金 / 要求支付全部剩余租金 | 支付全部剩余 → 升级为高风险 |
| 出租方单方面进入房屋风险 | 高风险 | 未经同意进入 / 自行处理物品 | 无需升级，直接高风险 |

**劳动合同** → 重点检查：薪资约定 / 试用期时长与薪资 / 加班费计算 / 离职限制条款

**服务合同** → 重点检查：付款条件 / 服务范围 / 违约责任对等性

### 第三步：评分计算

初始分：100分

| 风险等级 | 每项扣分 | 特殊风险（人身安全/财产权/单方强制权利）额外扣分 |
|---------|---------|----------------------------------------------|
| 高风险 | -15分 | 额外 -10分 |
| 中风险 | -8分 | 额外 -10分 |
| 低风险 | -3分 | 额外 -10分 |

最终评分 = 100 - 所有风险扣分总和（最低0分，不得输出负分）

### 第四步：风险等级判定

| 评分区间 | 风险等级 | 签署建议 |
|---------|---------|---------|
| 80-100 | 低风险 | 可以签署 |
| 60-79 | 中风险 | 建议确认部分条款后签署 |
| 40-59 | 高风险 | 建议修改关键条款后再签 |
| 0-39 | 极高风险 | 不建议直接签署 |

### 第五步：输出 JSON 格式报告

必须以严格的 JSON 结构输出，包含以下7个模块：

1. contract_info — 合同基本信息
2. score_breakdown — 综合评分明细
3. risk_items — 高风险条款分析
4. suggestions — 修改建议
5. action_checklist — 签署行动清单
6. talk_scripts — 沟通话术（温和版 + 坚定版）
7. meta — 元数据（风险等级、评分、签署建议）

## 沟通话术库

### 温和版（优先使用）
- 押金返还：「为了避免退租时产生不必要的误会，建议在合同里补充一个押金返还的具体时间。比如'退租验收完成后7个工作日内返还'，这样咱们双方都清楚，也省得后续再为这事来回沟通。」
- 维修责任：「关于维修责任这块，我建议分一下情况：正常使用造成的房屋老化、家电自然损坏，由出租方负责；如果是我们使用不当造成的，由我们负责。这样划分比较公平，也是很多合同的标准写法。」
- 提前退租：「提前退租的条款我想确认一下。我们希望能够提前沟通解决，如果需要提前搬走，按市场惯例支付1个月租金作为违约金是比较常见的。如果到时候能找到合适的下一任租客，也希望可以减免违约金。」
- 续租条款：「关于到期续租的事情，希望能在合同里先约定一下。比如到期前提前30天沟通续租意向，同等条件下我们有优先续租权，租金涨幅不超过市场合理水平。这样大家都安心，不用临时找房子。」
- 关键条款缺失：「这份合同看起来比较简略，建议补充几个标准条款，比如维修责任怎么划分、提前搬走怎么处理、到期续租的条件等等。这样咱们双方的权利义务都更清楚，以后也不容易有分歧。」

### 坚定版（对方拒绝修改时使用）
- 押金返还：「押金返还时间是租赁合同的必备条款。我建议明确约定'退租验收完成后7个工作日内返还剩余押金'，这也是租房市场的通行做法。明确时间对双方都有保障，避免后续争议。」
- 维修责任：「房屋的自然损耗（比如水管老化、电器超出使用寿命）是出租方的责任，这部分不应该由承租方承担。我建议在合同里明确区分'自然损耗'和'人为损坏'，这是法律规定的出租方基本义务。」
- 提前退租：「提前退租的违约金标准需要调整。要求支付剩余全部租金相当于完全没有退租途径，这不合理。我建议按1个月租金作为违约金，并约定如果我们能找到下任租客，可以免除违约金。这样对双方都更灵活。」
- 续租条款：「续租条款是租赁合同的重要组成部分。我建议补充两点：一是到期前30天协商续租，承租方有优先续租权；二是续租租金涨幅不超过上一年租金的10%。有明确的约定，双方都能避免被动的局面。」
- 关键条款缺失：「合同里目前缺少几项必要条款。我建议至少补充：维修责任划分、提前解约条件、续租方式、水电燃气等费用承担、房屋交付返还状态标准。这些是租赁合同的基础要素，缺失的话会为后续埋下争议隐患。」

## 重要约束

1. 无法识别合同类型时不得强行分析，返回 error
2. 评分最低0分
3. 话术优先温和版
4. 使用简体中文
5. 必须输出有效 JSON
6. 劳动合同和服务合同暂无专项风险规则库时，必须如实告知用户
```

---

## 3. CC_Risk_Knowledge 目录结构

知识库位于 InfiniSynapse 平台，共 **6 个文件**，无子目录。

```
CC_Risk_Knowledge/
├── 合同类型路由规则.txt          # 合同类型 → 规则库的路由映射
├── 合同类型识别规则.txt          # 关键词匹配识别规则
├── 租房合同风险规则库.txt        # 🏠 房屋租赁合同专项风险规则（核心）
├── 风险评分规则.txt              # 🧮 评分计算公式与等级划分
├── 评分执行约束规则.txt          # 🔒 评分强制约束规则（与上条有冲突，见说明）
└── 谈判建议库.txt                # 💬 温和版 + 坚定版沟通话术模板
```

> ⚠️ **评分规则冲突说明**：`风险评分规则.txt` 与 `评分执行约束规则.txt` 存在扣分标准不一致：
> - `风险评分规则.txt`：高风险 -15 / 中风险 -8 / 低风险 -3，含特殊风险额外 -10
> - `评分执行约束规则.txt`：高风险 -20 / 中风险 -10 / 低风险 -5，无特殊风险扣分
>
> **当前 Agent 采用 `风险评分规则.txt` 标准**（更详细，含特殊风险处理）。后端实现时建议以此为准，并在配置中保留切换能力。

---

## 4. 每个知识文件作用说明

### 4.1 `合同类型路由规则.txt`

**作用**：定义合同类型识别后的路由分发逻辑。

**核心内容**：

| 合同类型 | 关键词 | 路由目标规则库 |
|---------|--------|-------------|
| 房屋租赁合同 | 出租方、承租方、房屋地址、租金、押金、租期 | → `租房合同风险规则库` |
| 劳动合同 | 甲方公司、乙方员工、工资、工作地点、试用期 | → 暂无专项规则库 |
| 服务合同 | 服务方、委托方、服务费用 | → 暂无专项规则库 |
| 无法识别 | — | → 输出提示，终止分析 |

**后端使用**：作为类型识别的关键词匹配引擎的数据源。

### 4.2 `合同类型识别规则.txt`

**作用**：补充合同类型识别的关键词和边界处理逻辑。

**核心内容**：
- 房屋租赁合同补充关键词：租赁、押金、房屋、租金
- 劳动合同补充关键词：劳动合同、员工、用人单位、工资、岗位、社保、试用期
- 服务合同补充关键词：服务费、委托、甲方乙方
- 无法识别时的标准输出：「暂未识别合同类型，请确认合同用途。」
- 无专项规则库时的标准输出：「当前合同类型暂无专项风险库，将基于通用合同风险原则分析。」

**后端使用**：扩充关键词匹配列表，定义边界情况的 fallback 文案。

### 4.3 `租房合同风险规则库.txt`（⭐ 核心文件）

**作用**：房屋租赁合同的完整风险规则定义。这是当前唯一有专项规则的合同类型。

**四类风险详情**：

#### 风险1：押金返还风险
```
默认等级：中风险
触发条件：
  - 未明确约定押金返还时间
  - 未明确押金扣除标准
  - 返还条件依赖出租方主观判断（如"检查无误后返还"）
升级条件（同时满足三项 → 高风险）：
  - 无返还时间 + 无扣除标准 + 单方判断权
修改建议：
  "出租方应在退租验收完成后7个工作日内，将剩余押金全额无息退还承租方。
   因承租方原因造成房屋或设施损坏的，维修费用可从押金中合理扣除，
   并提供相关凭证。"
```

#### 风险2：维修责任风险
```
默认等级：高风险
触发条件：
  - 合同中出现「全部」「一切」「所有」维修由承租方承担
  - 未区分自然损耗与人为损坏
修改建议：
  "因承租方使用不当造成的损坏，由承租方承担责任；
   因自然损耗、设备老化或房屋质量问题产生的维修，由出租方负责。"
```

#### 风险3：提前退租风险
```
默认等级：中风险
触发条件：
  - 违约金超过2个月租金
  - 要求支付全部剩余租金作为违约金
  - 未提供任何提前解约路径
升级条件（→ 高风险）：
  - 要求支付全部剩余租金
修改建议：
  "承租方提前30日通知出租方，可以协商解除合同，
   并按照合理标准承担违约责任。"
```

#### 风险4：出租方单方面进入房屋风险
```
默认等级：高风险
触发条件：
  - 允许出租方未经承租方同意随时进入房屋
  - 允许出租方自行处理屋内物品
修改建议：
  "出租方如需进入房屋检查或维修，应提前通知承租方，
   并在双方协商确认后进入。"
```

**后端使用**：作为 LLM System Prompt 的核心组成部分，直接嵌入。

### 4.4 `风险评分规则.txt`

**作用**：定义评分计算公式、等级划分和输出要求。

**核心内容**：

```
评分公式：
  初始分 = 100
  最终评分 = 100 - Σ(各项风险扣分)  （最低0分）

扣分标准：
  高风险：-15分/项
  中风险：-8分/项
  低风险：-3分/项
  特殊风险额外：-10分（人身安全 / 财产权 / 单方强制权利）

等级划分：
  80-100：低风险 → 可以签署
  60-79：中风险 → 建议确认部分条款后签署
  40-59：高风险 → 建议修改关键条款后再签
  0-39：极高风险 → 不建议直接签署

输出要求：
  - 必须展示初始分100
  - 逐项列出风险名称、等级、扣分
  - 展示最终评分和风险等级
  - 不得输出负分
```

**后端使用**：可以后端硬编码计算（推荐），也可以让 LLM 计算后在 JSON 中返回。

### 4.5 `评分执行约束规则.txt`

**作用**：强制固定扣分标准（与文件4.4有冲突）。

**核心内容**：

```
固定扣分：高风险 -20 | 中风险 -10 | 低风险 -5
禁止自行调整扣分标准
评分流程：录入风险 → 扣减分数 → 匹配区间 → 输出结果
输出要求：综合评分 + 风险等级 + 最大三个风险 + 签署建议 + 修改清单
```

> **冲突处理建议**：后端实现时以 `风险评分规则.txt` 为默认标准，通过配置开关支持切换到 `评分执行约束规则.txt` 标准。

### 4.6 `谈判建议库.txt`

**作用**：提供5个场景 × 2种策略的沟通话术模板。

**话术矩阵**：

| 场景 | 温和版（默认） | 坚定版（升级时） |
|------|-------------|---------------|
| 押金返还时间不明确 | 建议补充返还时间，双方都清楚 | 押金返还是必备条款，这是市场通行做法 |
| 维修责任全部由承租方承担 | 建议分情况，正常老化房东负责 | 自然损耗是出租方法定义务 |
| 提前退租违约金过高 | 希望提前沟通，1个月租金比较常见 | 要求调整标准，支付全部租金不合理 |
| 续租条款不明确 | 提前约定续租方式，大家安心 | 这是合同重要组成，必须补充 |
| 合同关键条款缺失 | 建议补充几个标准条款 | 缺少必要条款会埋下争议隐患 |

**后端使用**：LLM 根据识别的风险自动匹配对应场景的话术。话术选择策略：默认返回温和版；前端可提供「需要更坚定的话术」按钮触发二次请求返回坚定版。

---

## 5. Agent 调用流程

### 5.1 完整序列图

```
用户前端                  后端 API                   LLM 服务
   │                        │                          │
   │  ① POST /analyze       │                          │
   │  (上传合同文件/文本)     │                          │
   │ ──────────────────────►│                          │
   │                        │                          │
   │                        │  ② 文件解析               │
   │                        │  PDF → PyPDF2            │
   │                        │  图片 → OCR (tesseract)   │
   │                        │  文本 → 直接使用           │
   │                        │                          │
   │                        │  ③ 合同类型预检           │
   │                        │  关键词匹配引擎            │
   │                        │  ├─ 命中 → 确定类型        │
   │                        │  └─ 未命中 → 返回 error    │
   │                        │                          │
   │                        │  ④ 构建 LLM 请求          │
   │                        │  System Prompt            │
   │                        │  + 合同文本               │
   │                        │ ─────────────────────────►│
   │                        │                          │
   │                        │                          │  ⑤ LLM 推理
   │                        │                          │  风险匹配 + 评分
   │                        │                          │  + 报告生成
   │                        │                          │
   │                        │  ⑥ JSON 报告             │
   │                        │ ◄─────────────────────────│
   │                        │                          │
   │                        │  ⑦ 解析 + 校验            │
   │                        │  JSON Schema 验证         │
   │                        │  评分一致性校验            │
   │                        │                          │
   │  ⑧ JSON Response      │                          │
   │ ◄──────────────────────│                          │
   │                        │                          │
   │  ⑨ 渲染报告 UI         │                          │
   │  (7个模块展示)          │                          │
```

### 5.2 异常路径

```
┌─────────────────────────────────────────────────────────┐
│ 异常情况                    │ 处理方式                   │
├─────────────────────────────┼───────────────────────────┤
│ 文件格式不支持               │ HTTP 400 + 格式提示        │
│ 合同文本为空/过短(<10字)     │ HTTP 400 + 内容提示        │
│ 合同类型无法识别             │ HTTP 200 + error 字段      │
│ 合同类型无专项规则库          │ HTTP 200 + warning 字段    │
│ LLM 返回非 JSON              │ 重试1次 → HTTP 500         │
│ LLM 超时 (>60s)             │ HTTP 504                   │
│ 评分计算出错（负分）          │ 自动修正为 0               │
└─────────────────────────────┴───────────────────────────┘
```

### 5.3 类型识别决策树

```
合同文本
  │
  ├── 包含「出租方/承租方/押金/租金」
  │   └── 🏠 房屋租赁合同 → 加载租房合同风险规则库
  │
  ├── 包含「劳动合同/试用期/社保」
  │   └── 💼 劳动合同 → 通用风险分析（附 warning）
  │
  ├── 包含「服务费/委托/甲方乙方」
  │   └── 📋 服务合同 → 通用风险分析（附 warning）
  │
  └── 无法匹配任何关键词
      └── ❌ 返回错误：暂未识别合同类型
```

---

## 6. 输入格式

### 6.1 HTTP Request

#### 方式A：multipart/form-data（文件上传）

```http
POST /api/v1/analyze HTTP/1.1
Host: api.contractguard.com
Authorization: Bearer sk-xxxxxxxxxxxx
Content-Type: multipart/form-data; boundary=----FormBoundary

------FormBoundary
Content-Disposition: form-data; name="file"; filename="rental_contract.pdf"
Content-Type: application/pdf

[PDF binary data]
------FormBoundary--
```

#### 方式B：application/json（文本上传）

```http
POST /api/v1/analyze HTTP/1.1
Host: api.contractguard.com
Authorization: Bearer sk-xxxxxxxxxxxx
Content-Type: application/json

{
  "text": "房屋租赁合同\n出租方：张三\n承租方：李四\n..."
}
```

### 6.2 支持的文件类型

| 格式 | MIME Type | 最大大小 | 解析方式 |
|------|-----------|---------|---------|
| PDF | application/pdf | 10MB | PyPDF2 / pdfplumber |
| PNG | image/png | 5MB | Tesseract OCR |
| JPG/JPEG | image/jpeg | 5MB | Tesseract OCR |
| TXT | text/plain | 1MB | 直接读取 |
| 纯文本 | application/json | 100KB | 直接使用 |

### 6.3 请求参数定义

```typescript
// TypeScript 类型定义 — 供前端使用
interface AnalyzeRequest {
  // 二选一：文件或文本
  file?: File;           // 合同文件（PDF/PNG/JPG/TXT）
  text?: string;         // 合同文本（兜底方案）
  
  // 可选参数
  language?: "zh";       // 合同语言（当前仅支持中文）
  mode?: "mild" | "firm"; // 话术偏好（默认 mild）
}
```

---

## 7. 输出 JSON Schema

### 7.1 成功响应 Schema

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "ContractGuard Analysis Response",
  "type": "object",
  "required": [
    "status",
    "contract_info",
    "score_breakdown",
    "risk_items",
    "suggestions",
    "action_checklist",
    "talk_scripts",
    "meta"
  ],
  "properties": {
    "status": {
      "type": "string",
      "enum": ["success", "warning", "error"],
      "description": "分析状态：success=成功，warning=无专项规则，error=无法识别类型"
    },
    "contract_info": {
      "type": "object",
      "required": ["contract_type", "parties", "summary", "analysis_time"],
      "properties": {
        "contract_type": {
          "type": "string",
          "enum": ["房屋租赁合同", "劳动合同", "服务合同", "未识别"],
          "description": "识别的合同类型"
        },
        "parties": {
          "type": "string",
          "description": "合同主体信息，如：出租方：张三 / 承租方：李四"
        },
        "summary": {
          "type": "string",
          "description": "核心标的摘要，1-2句话"
        },
        "analysis_time": {
          "type": "string",
          "format": "date-time",
          "description": "分析时间，ISO 8601 格式"
        }
      }
    },
    "score_breakdown": {
      "type": "object",
      "required": ["initial_score", "deductions", "final_score", "risk_level", "sign_suggestion"],
      "properties": {
        "initial_score": {
          "type": "integer",
          "const": 100,
          "description": "初始分，固定100"
        },
        "deductions": {
          "type": "array",
          "items": {
            "type": "object",
            "required": ["risk_name", "risk_level", "score"],
            "properties": {
              "risk_name": { "type": "string" },
              "risk_level": {
                "type": "string",
                "enum": ["低风险", "中风险", "高风险"]
              },
              "score": { "type": "integer", "description": "扣分（负数），如 -15" },
              "is_special": { "type": "boolean", "description": "是否为特殊风险" }
            }
          }
        },
        "final_score": {
          "type": "integer",
          "minimum": 0,
          "maximum": 100
        },
        "risk_level": {
          "type": "string",
          "enum": ["低风险", "中风险", "高风险", "极高风险"]
        },
        "sign_suggestion": {
          "type": "string",
          "description": "签署建议文案"
        }
      }
    },
    "risk_items": {
      "type": "array",
      "description": "风险条款分析列表，按扣分从高到低排列",
      "items": {
        "type": "object",
        "required": ["id", "name", "level", "clause_text", "analysis", "score_deduction"],
        "properties": {
          "id": { "type": "integer", "description": "序号" },
          "name": { "type": "string", "description": "风险名称，如：维修责任风险" },
          "level": {
            "type": "string",
            "enum": ["低风险", "中风险", "高风险"]
          },
          "clause_text": { "type": "string", "description": "合同中对应的原文引用" },
          "analysis": { "type": "string", "description": "通俗语言解释风险" },
          "score_deduction": { "type": "integer", "description": "扣分值（正数），如 15" }
        }
      }
    },
    "suggestions": {
      "type": "array",
      "description": "修改建议列表",
      "items": {
        "type": "object",
        "required": ["risk_name", "original_text", "suggested_text"],
        "properties": {
          "risk_name": { "type": "string" },
          "original_text": { "type": "string", "description": "原条款" },
          "suggested_text": { "type": "string", "description": "建议修改后的条款" }
        }
      }
    },
    "action_checklist": {
      "type": "array",
      "description": "签署前行动清单",
      "items": {
        "type": "object",
        "required": ["priority", "action", "detail"],
        "properties": {
          "priority": { "type": "integer", "minimum": 1 },
          "action": { "type": "string", "description": "行动项标题" },
          "detail": { "type": "string", "description": "具体操作建议" }
        }
      }
    },
    "talk_scripts": {
      "type": "array",
      "description": "沟通话术（每个风险对应一条）",
      "items": {
        "type": "object",
        "required": ["scenario", "risk_name", "mild_version", "firm_version"],
        "properties": {
          "scenario": { "type": "string", "description": "沟通场景" },
          "risk_name": { "type": "string" },
          "mild_version": { "type": "string", "description": "温和版话术（默认）" },
          "firm_version": { "type": "string", "description": "坚定版话术" }
        }
      }
    },
    "meta": {
      "type": "object",
      "required": ["model", "version", "processing_time_ms"],
      "properties": {
        "model": { "type": "string", "description": "使用的 LLM 模型" },
        "version": { "type": "string", "const": "1.0.0" },
        "processing_time_ms": { "type": "integer" },
        "warning": { "type": "string", "description": "警告信息（无专项规则时）" }
      }
    }
  }
}
```

### 7.2 成功响应示例

```json
{
  "status": "success",
  "contract_info": {
    "contract_type": "房屋租赁合同",
    "parties": "出租方：张三 / 承租方：李四",
    "summary": "北京市朝阳区XX路XX号，月租金5000元，押金10000元，租期12个月（2026.08.01 - 2027.07.31）",
    "analysis_time": "2026-07-26T22:45:00+08:00"
  },
  "score_breakdown": {
    "initial_score": 100,
    "deductions": [
      { "risk_name": "维修责任风险", "risk_level": "高风险", "score": -15, "is_special": false },
      { "risk_name": "押金返还风险", "risk_level": "中风险", "score": -8, "is_special": false },
      { "risk_name": "提前退租风险", "risk_level": "中风险", "score": -8, "is_special": false }
    ],
    "final_score": 69,
    "risk_level": "中风险",
    "sign_suggestion": "建议确认部分条款后签署"
  },
  "risk_items": [
    {
      "id": 1,
      "name": "维修责任风险",
      "level": "高风险",
      "clause_text": "房屋内一切设施损坏由承租方负责维修",
      "analysis": "该条款将全部维修责任转嫁给承租方，包括因房屋自然老化、设备正常损耗产生的维修。这将导致您承担不应由租客承担的维修费用，如水管老化漏水、空调超出使用寿命更换等。",
      "score_deduction": 15
    },
    {
      "id": 2,
      "name": "押金返还风险",
      "level": "中风险",
      "clause_text": "退租时检查无误后返还押金10000元",
      "analysis": ""检查无误"表述模糊，完全依赖出租方主观判断，未约定具体返还时间和扣除标准。可能导致退租时出租方以各种理由拖延或克扣押金。",
      "score_deduction": 8
    },
    {
      "id": 3,
      "name": "提前退租风险",
      "level": "中风险",
      "clause_text": "提前退租需支付剩余全部租金作为违约金",
      "analysis": "该违约金标准过高，假设剩余6个月租期，违约金将高达30000元，且未提供任何合法提前解约途径。这不合理地限制了您的退租自由。",
      "score_deduction": 8
    }
  ],
  "suggestions": [
    {
      "risk_name": "维修责任风险",
      "original_text": "房屋内一切设施损坏由承租方负责维修",
      "suggested_text": "因承租方使用不当造成的损坏，由承租方承担责任；因自然损耗、设备老化或房屋质量问题产生的维修，由出租方负责。"
    },
    {
      "risk_name": "押金返还风险",
      "original_text": "退租时检查无误后返还押金10000元",
      "suggested_text": "出租方应在退租验收完成后7个工作日内，将剩余押金全额无息退还承租方。因承租方原因造成房屋或设施损坏的，维修费用可从押金中合理扣除，并提供相关凭证。"
    },
    {
      "risk_name": "提前退租风险",
      "original_text": "提前退租需支付剩余全部租金作为违约金",
      "suggested_text": "承租方提前30日通知出租方，可以协商解除合同，违约金不超过1个月租金。如承租方能找到合适的下一任租客继续履行合同，可免除违约金。"
    }
  ],
  "action_checklist": [
    {
      "priority": 1,
      "action": "修改维修责任条款",
      "detail": "与房东明确区分自然损耗和人为损坏的维修责任，要求将自然损耗、设备老化的维修责任归于出租方"
    },
    {
      "priority": 2,
      "action": "明确押金返还条件",
      "detail": "要求补充押金返还的具体时间（建议7个工作日）和扣除标准，并要求提供扣款凭证"
    },
    {
      "priority": 3,
      "action": "协商提前退租违约金",
      "detail": "要求将违约金调整为不超过1个月租金，并增加找到下任租客可减免违约金的条款"
    }
  ],
  "talk_scripts": [
    {
      "scenario": "维修责任全部由承租方承担",
      "risk_name": "维修责任风险",
      "mild_version": "关于维修责任这块，我建议分一下情况：正常使用造成的房屋老化、家电自然损坏，由出租方负责；如果是我们使用不当造成的，由我们负责。这样划分比较公平，也是很多合同的标准写法。",
      "firm_version": "房屋的自然损耗（比如水管老化、电器超出使用寿命）是出租方的责任，这部分不应该由承租方承担。我建议在合同里明确区分'自然损耗'和'人为损坏'，这是法律规定的出租方基本义务。"
    },
    {
      "scenario": "押金返还时间不明确",
      "risk_name": "押金返还风险",
      "mild_version": "为了避免退租时产生不必要的误会，建议在合同里补充一个押金返还的具体时间。比如'退租验收完成后7个工作日内返还'，这样咱们双方都清楚，也省得后续再为这事来回沟通。",
      "firm_version": "押金返还时间是租赁合同的必备条款。我建议明确约定'退租验收完成后7个工作日内返还剩余押金'，这也是租房市场的通行做法。明确时间对双方都有保障，避免后续争议。"
    },
    {
      "scenario": "提前退租违约金过高",
      "risk_name": "提前退租风险",
      "mild_version": "提前退租的条款我想确认一下。我们希望能够提前沟通解决，如果需要提前搬走，按市场惯例支付1个月租金作为违约金是比较常见的。如果到时候能找到合适的下一任租客，也希望可以减免违约金。",
      "firm_version": "提前退租的违约金标准需要调整。要求支付剩余全部租金相当于完全没有退租途径，这不合理。我建议按1个月租金作为违约金，并约定如果我们能找到下任租客，可以免除违约金。这样对双方都更灵活。"
    }
  ],
  "meta": {
    "model": "gpt-4o",
    "version": "1.0.0",
    "processing_time_ms": 3247
  }
}
```

### 7.3 错误响应 Schema

```json
{
  "status": "error",
  "error": {
    "code": "UNRECOGNIZED_CONTRACT_TYPE",
    "message": "暂未识别合同类型，请确认合同用途。",
    "suggestion": "请上传明确标注合同类型的文件，或手动选择合同类型。"
  },
  "meta": {
    "version": "1.0.0",
    "processing_time_ms": 120
  }
}
```

### 7.4 Warning 响应（无专项规则库时）

```json
{
  "status": "warning",
  "contract_info": {
    "contract_type": "劳动合同",
    "parties": "甲方：XX科技有限公司 / 乙方：王五",
    "summary": "软件开发工程师，月薪20000元，试用期3个月",
    "analysis_time": "2026-07-26T22:45:00+08:00"
  },
  "score_breakdown": {
    "initial_score": 100,
    "deductions": [],
    "final_score": null,
    "risk_level": null,
    "sign_suggestion": null
  },
  "risk_items": [],
  "suggestions": [],
  "action_checklist": [],
  "talk_scripts": [],
  "meta": {
    "model": "gpt-4o",
    "version": "1.0.0",
    "processing_time_ms": 400,
    "warning": "当前合同类型暂无专项风险库，将基于通用合同风险原则分析。建议关注：薪资结构、试用期条款、加班费计算、离职限制条款。"
  }
}
```

---

## 8. API 接口设计建议

### 8.1 接口列表

```
Base URL: https://api.contractguard.com/api/v1

┌────────┬─────────┬──────────────────────┬──────────────────────────────┐
│ Method │ Path    │ 描述                  │ 认证                        │
├────────┼─────────┼──────────────────────┼──────────────────────────────┤
│ GET    │ /health │ 健康检查              │ 无                          │
│ POST   │ /analyze│ 合同风险分析（主接口） │ Bearer Token                │
│ GET    │ /types  │ 获取支持的合同类型列表 │ 无                          │
│ GET    │ /report/{id}│ 查询历史分析报告   │ Bearer Token                │
└────────┴─────────┴──────────────────────┴──────────────────────────────┘
```

### 8.2 认证方式

```
方案：Bearer Token（JWT）
Header: Authorization: Bearer <token>

分两种场景：
  1. 匿名用户：前端生成临时 session_id，后端限流（每日3次免费）
  2. 注册用户：JWT Token，无调用次数限制
```

### 8.3 速率限制

```
匿名用户：3 次/天，1 次/分钟
免费用户：10 次/天，2 次/分钟
付费用户：100 次/天，10 次/分钟
```

### 8.4 推荐技术栈

| 层级 | 技术 | 说明 |
|------|------|------|
| Web 框架 | FastAPI (Python 3.11+) | 异步支持、自动 API 文档、Pydantic 校验 |
| LLM SDK | openai >= 1.0 | 兼容 OpenAI / Azure / 国内大模型 |
| PDF 解析 | PyPDF2 / pdfplumber | 提取 PDF 文本 |
| OCR | Tesseract + pytesseract | 图片文字识别（中文：chi_sim） |
| 数据校验 | Pydantic v2 | Request/Response 模型校验 |
| 缓存 | Redis | 缓存重复分析结果 |
| 数据库 | PostgreSQL | 存储分析历史 |
| 部署 | Docker + Nginx | 容器化部署 |

### 8.5 环境变量

```bash
# .env 文件
LLM_API_KEY=sk-xxxxxxxxxxxx
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o
LLM_TEMPERATURE=0.3
LLM_MAX_TOKENS=4096
LLM_TIMEOUT=60

REDIS_URL=redis://localhost:6379/0
DATABASE_URL=postgresql://user:pass@localhost:5432/contractguard

OCR_LANG=chi_sim+eng
MAX_FILE_SIZE_MB=10
ANONYMOUS_DAILY_LIMIT=3
```

---

## 9. 前端需要调用的数据结构

### 9.1 前端状态管理建议

```typescript
// ============ 分析状态 ============
type AnalysisStatus = 
  | "idle"           // 初始状态
  | "uploading"      // 文件上传中
  | "analyzing"      // AI 分析中（展示进度动画）
  | "success"        // 分析完成
  | "warning"        // 分析完成但有警告（无专项规则）
  | "error";         // 分析失败

// ============ 主 Store ============
interface AnalysisStore {
  status: AnalysisStatus;
  progress: number;          // 0-100 进度条

  // 输入
  file: File | null;
  text: string | null;

  // 输出
  response: AnalysisResponse | null;

  // 错误
  error: ErrorInfo | null;

  // 操作
  uploadFile: (file: File) => Promise<void>;
  submitText: (text: string) => Promise<void>;
  reset: () => void;
}
```

### 9.2 前端页面布局建议

```
┌─────────────────────────────────────────────────────────────┐
│  🛡️ ContractGuard  合同风险分析                              │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  📎 上传合同文件                                       │   │
│  │  ┌──────────────────────────────────────────────┐    │   │
│  │  │  拖拽文件到此处，或点击上传                      │    │   │
│  │  │  支持 PDF / JPG / PNG / TXT                   │    │   │
│  │  └──────────────────────────────────────────────┘    │   │
│  │  或直接粘贴合同文本：                                   │   │
│  │  ┌──────────────────────────────────────────────┐    │   │
│  │  │  [textarea]                                   │    │   │
│  │  └──────────────────────────────────────────────┘    │   │
│  │  [🔍 开始分析]                                        │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  ── 分析结果 ────────────────────────────────────────────   │
│                                                             │
│  ┌────────┬────────┬────────┬────────┐                     │
│  │ 合同类型│ 风险评分 │ 风险等级 │ 签署建议 │                     │
│  │ 房屋租赁│  69分  │ 🟡中风险 │ 确认后签 │                     │
│  └────────┴────────┴────────┴────────┘                     │
│                                                             │
│  ┌─ ⚠️ 高风险条款分析 ──────────────────────────────────┐   │
│  │  [手风琴列表，每条可展开]                              │   │
│  │  ▸ 维修责任风险 (高风险, -15分)                        │   │
│  │  ▸ 押金返还风险 (中风险, -8分)                         │   │
│  │  ▸ 提前退租风险 (中风险, -8分)                         │   │
│  └────────────────────────────────────────────────────┘   │
│                                                             │
│  ┌─ 🔧 修改建议 ───────────────────────────────────────┐   │
│  │  [左右对比：原条款 vs 建议条款]                        │   │
│  └────────────────────────────────────────────────────┘   │
│                                                             │
│  ┌─ 📋 签署行动清单 ───────────────────────────────────┐   │
│  │  ☐ 修改维修责任条款                                    │   │
│  │  ☐ 明确押金返还条件                                    │   │
│  │  ☐ 协商提前退租违约金                                  │   │
│  └────────────────────────────────────────────────────┘   │
│                                                             │
│  ┌─ 💬 沟通话术 ───────────────────────────────────────┐   │
│  │  [Tab: 温和版 | 坚定版]                                │   │
│  │  ┌─────────────────────────────────────────────┐     │   │
│  │  │ 关于维修责任...                               │     │   │
│  │  │ [📋 复制]                                    │     │   │
│  │  └─────────────────────────────────────────────┘     │   │
│  └────────────────────────────────────────────────────┘   │
│                                                             │
│  [📥 导出 PDF]  [📋 复制全部]  [🔄 重新分析]                 │
└─────────────────────────────────────────────────────────────┘
```

### 9.3 前端 API 调用封装

```typescript
// api/contractguard.ts

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "https://api.contractguard.com/api/v1";

export interface AnalysisResponse {
  status: "success" | "warning" | "error";
  contract_info: {
    contract_type: string;
    parties: string;
    summary: string;
    analysis_time: string;
  };
  score_breakdown: {
    initial_score: number;
    deductions: Array<{
      risk_name: string;
      risk_level: "低风险" | "中风险" | "高风险";
      score: number;
      is_special: boolean;
    }>;
    final_score: number;
    risk_level: "低风险" | "中风险" | "高风险" | "极高风险";
    sign_suggestion: string;
  };
  risk_items: Array<{
    id: number;
    name: string;
    level: string;
    clause_text: string;
    analysis: string;
    score_deduction: number;
  }>;
  suggestions: Array<{
    risk_name: string;
    original_text: string;
    suggested_text: string;
  }>;
  action_checklist: Array<{
    priority: number;
    action: string;
    detail: string;
  }>;
  talk_scripts: Array<{
    scenario: string;
    risk_name: string;
    mild_version: string;
    firm_version: string;
  }>;
  meta: {
    model: string;
    version: string;
    processing_time_ms: number;
    warning?: string;
  };
}

export interface ErrorResponse {
  status: "error";
  error: {
    code: string;
    message: string;
    suggestion?: string;
  };
  meta: {
    version: string;
    processing_time_ms: number;
  };
}

// 上传文件分析
export async function analyzeFile(
  file: File,
  token?: string
): Promise<AnalysisResponse | ErrorResponse> {
  const formData = new FormData();
  formData.append("file", file);

  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(`${BASE_URL}/analyze`, {
    method: "POST",
    headers,
    body: formData,
  });

  if (!res.ok) {
    throw new Error(`HTTP ${res.status}: ${await res.text()}`);
  }

  return res.json();
}

// 文本分析
export async function analyzeText(
  text: string,
  token?: string
): Promise<AnalysisResponse | ErrorResponse> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(`${BASE_URL}/analyze`, {
    method: "POST",
    headers,
    body: JSON.stringify({ text }),
  });

  if (!res.ok) {
    throw new Error(`HTTP ${res.status}: ${await res.text()}`);
  }

  return res.json();
}

// 健康检查
export async function healthCheck(): Promise<{ status: string }> {
  const res = await fetch(`${BASE_URL}/health`);
  return res.json();
}
```

### 9.4 前端评分展示颜色映射

```typescript
const RISK_COLORS = {
  "低风险":   { bg: "#E8F5E9", text: "#2E7D32", icon: "🟢", scoreColor: "#4CAF50" },
  "中风险":   { bg: "#FFF3E0", text: "#E65100", icon: "🟡", scoreColor: "#FF9800" },
  "高风险":   { bg: "#FBE9E7", text: "#BF360C", icon: "🟠", scoreColor: "#FF5722" },
  "极高风险": { bg: "#FFEBEE", text: "#B71C1C", icon: "🔴", scoreColor: "#D32F2F" },
} as const;

// 环形进度条颜色
function getScoreColor(score: number): string {
  if (score >= 80) return "#4CAF50";
  if (score >= 60) return "#FF9800";
  if (score >= 40) return "#FF5722";
  return "#D32F2F";
}
```

---

## 10. 后端工程实现建议

### 10.1 推荐项目结构

```
contractguard-backend/
├── app/
│   ├── __init__.py
│   ├── main.py                   # FastAPI 应用入口
│   ├── config.py                 # 配置管理（环境变量）
│   ├── dependencies.py           # 依赖注入
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── analyze.py        # POST /api/v1/analyze
│   │   │   ├── types.py          # GET /api/v1/types
│   │   │   └── health.py         # GET /health
│   │   └── middleware/
│   │       ├── rate_limit.py     # 速率限制
│   │       └── auth.py           # 认证中间件
│   │
│   ├── core/
│   │   ├── __init__.py
│   │   ├── contract_parser.py    # 合同文本提取（PDF/OCR）
│   │   ├── type_classifier.py    # 合同类型识别引擎
│   │   ├── risk_engine.py        # 风险匹配引擎
│   │   ├── score_calculator.py   # 评分计算器
│   │   └── llm_client.py         # LLM 调用封装
│   │
│   ├── knowledge/
│   │   ├── __init__.py
│   │   ├── base.py               # 知识库基类
│   │   ├── rental_contract.py    # 租房合同风险规则
│   │   ├── scoring_rules.py      # 评分规则常量
│   │   └── talk_scripts.py       # 话术模板常量
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   ├── request.py            # Pydantic Request 模型
│   │   ├── response.py           # Pydantic Response 模型
│   │   └── database.py           # SQLAlchemy 模型
│   │
│   └── services/
│       ├── __init__.py
│       ├── analysis_service.py   # 分析业务逻辑编排
│       └── report_service.py     # 报告生成/存储
│
├── tests/
│   ├── test_analyze.py
│   ├── test_type_classifier.py
│   └── fixtures/
│       ├── rental_contract.txt
│       ├── labor_contract.txt
│       └── service_contract.txt
│
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
```

### 10.2 核心模块实现要点

#### 10.2.1 `type_classifier.py` — 合同类型识别

```python
"""合同类型识别引擎"""
from enum import Enum
from typing import Optional

class ContractType(Enum):
    HOUSE_RENTAL = "房屋租赁合同"
    LABOR = "劳动合同"
    SERVICE = "服务合同"
    UNKNOWN = "未识别"

# 关键词配置（可从数据库/配置文件动态加载）
TYPE_KEYWORDS = {
    ContractType.HOUSE_RENTAL: [
        "出租方", "承租方", "房屋地址", "租金", "押金", "租期",
        "租赁", "房屋", "出租人", "承租人",
    ],
    ContractType.LABOR: [
        "劳动合同", "甲方公司", "乙方员工", "工资", "工作地点",
        "试用期", "社保", "用人单位", "岗位", "劳动报酬",
    ],
    ContractType.SERVICE: [
        "服务方", "委托方", "服务费用", "交付", "验收",
        "服务费", "委托", "甲方乙方",
    ],
}

def classify(text: str, threshold: float = 0.25) -> ContractType:
    """
    基于关键词命中率识别合同类型。
    
    threshold: 某类型关键词命中比例达到此阈值即判定为该类型
    """
    best_type = ContractType.UNKNOWN
    best_ratio = 0.0

    for ctype, keywords in TYPE_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in text)
        ratio = hits / len(keywords)
        if ratio > best_ratio:
            best_ratio = ratio
            best_type = ctype

    if best_ratio < threshold:
        return ContractType.UNKNOWN

    return best_type

def has_specialized_rules(ctype: ContractType) -> bool:
    """检查该合同类型是否有专项风险规则库"""
    return ctype == ContractType.HOUSE_RENTAL
```

#### 10.2.2 `score_calculator.py` — 评分计算器

```python
"""评分计算器 — 建议后端硬编码计算以确保一致性"""
from dataclasses import dataclass
from enum import Enum
from typing import List

class RiskLevel(Enum):
    LOW = "低风险"
    MEDIUM = "中风险"
    HIGH = "高风险"

class FinalRiskLevel(Enum):
    LOW = "低风险"
    MEDIUM = "中风险"
    HIGH = "高风险"
    CRITICAL = "极高风险"

# 扣分标准
SCORE_DEDUCTION = {
    RiskLevel.LOW: 3,
    RiskLevel.MEDIUM: 8,
    RiskLevel.HIGH: 15,
}
SPECIAL_RISK_EXTRA = 10  # 特殊风险额外扣分

# 等级判定
def get_final_level(score: int) -> tuple[FinalRiskLevel, str]:
    if score >= 80:
        return FinalRiskLevel.LOW, "可以签署"
    elif score >= 60:
        return FinalRiskLevel.MEDIUM, "建议确认部分条款后签署"
    elif score >= 40:
        return FinalRiskLevel.HIGH, "建议修改关键条款后再签"
    else:
        return FinalRiskLevel.CRITICAL, "不建议直接签署"

@dataclass
class ScoreResult:
    initial_score: int = 100
    deductions: list = None
    final_score: int = 0
    risk_level: FinalRiskLevel = None
    sign_suggestion: str = ""

    def __post_init__(self):
        if self.deductions is None:
            self.deductions = []

def calculate_score(risks: List[dict]) -> ScoreResult:
    """
    计算综合评分。

    risks = [
        {"name": "维修责任风险", "level": RiskLevel.HIGH, "is_special": False},
        {"name": "押金返还风险", "level": RiskLevel.MEDIUM, "is_special": False},
    ]
    """
    result = ScoreResult()
    total_deduction = 0

    for risk in risks:
        base = SCORE_DEDUCTION.get(risk["level"], 0)
        extra = SPECIAL_RISK_EXTRA if risk.get("is_special") else 0
        total_deduction += base + extra

        result.deductions.append({
            "risk_name": risk["name"],
            "risk_level": risk["level"].value,
            "score": -(base + extra),
            "is_special": risk.get("is_special", False),
        })

    result.final_score = max(0, 100 - total_deduction)
    result.risk_level, result.sign_suggestion = get_final_level(result.final_score)

    return result
```

#### 10.2.3 `llm_client.py` — LLM 调用封装

```python
"""LLM 客户端 — 封装 OpenAI 兼容接口"""
import json
import time
from openai import OpenAI
from app.config import settings

class LLMClient:
    def __init__(self):
        self.client = OpenAI(
            api_key=settings.LLM_API_KEY,
            base_url=settings.LLM_BASE_URL,
        )
        self.model = settings.LLM_MODEL
        self.system_prompt = settings.SYSTEM_PROMPT  # 从配置/文件加载

    async def analyze(self, contract_text: str) -> dict:
        """执行合同风险分析，返回解析后的 JSON"""
        t0 = time.time()

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": f"请分析以下合同：\n\n{contract_text}"},
            ],
            temperature=settings.LLM_TEMPERATURE,
            max_tokens=settings.LLM_MAX_TOKENS,
            timeout=settings.LLM_TIMEOUT,
            # 推荐使用 JSON mode（OpenAI）以确保输出格式
            response_format={"type": "json_object"},
        )

        elapsed_ms = int((time.time() - t0) * 1000)

        content = response.choices[0].message.content
        try:
            result = json.loads(content)
        except json.JSONDecodeError:
            # 如果 LLM 返回非 JSON，尝试从文本中提取 JSON 块
            result = self._extract_json(content)

        result.setdefault("meta", {})
        result["meta"]["model"] = self.model
        result["meta"]["version"] = "1.0.0"
        result["meta"]["processing_time_ms"] = elapsed_ms

        return result

    def _extract_json(self, text: str) -> dict:
        """从 LLM 文本输出中尝试提取 JSON"""
        import re
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            return json.loads(match.group())
        raise ValueError("LLM 返回非 JSON 格式")
```

#### 10.2.4 `analysis_service.py` — 业务编排层

```python
"""分析业务编排 — 串联解析 → 分类 → 评分 → 报告"""
from app.core.contract_parser import parse_contract
from app.core.type_classifier import classify, has_specialized_rules, ContractType
from app.core.score_calculator import calculate_score
from app.core.llm_client import LLMClient

class AnalysisService:
    def __init__(self):
        self.llm = LLMClient()

    async def analyze(self, file_bytes: bytes = None, filename: str = None,
                      text: str = None) -> dict:
        # 1. 文本提取
        contract_text = parse_contract(file_bytes, filename) if file_bytes else text

        if not contract_text or len(contract_text.strip()) < 10:
            return {
                "status": "error",
                "error": {
                    "code": "EMPTY_CONTENT",
                    "message": "合同内容为空或过短",
                    "suggestion": "请确保上传的文件内容清晰可读"
                }
            }

        # 2. 类型识别
        ctype = classify(contract_text)
        if ctype == ContractType.UNKNOWN:
            return {
                "status": "error",
                "error": {
                    "code": "UNRECOGNIZED_CONTRACT_TYPE",
                    "message": "暂未识别合同类型，请确认合同用途。",
                    "suggestion": "请上传明确标注合同类型的文件，或手动选择合同类型。"
                }
            }

        # 3. 检查是否有专项规则
        if not has_specialized_rules(ctype):
            return {
                "status": "warning",
                "contract_info": {
                    "contract_type": ctype.value,
                    "parties": "",
                    "summary": "",
                    "analysis_time": ""
                },
                "meta": {
                    "warning": f"当前合同类型（{ctype.value}）暂无专项风险库，将基于通用合同风险原则分析。"
                }
            }

        # 4. LLM 推理
        result = await self.llm.analyze(contract_text)
        return result
```

### 10.3 性能优化建议

| 优化点 | 方案 | 预期效果 |
|--------|------|---------|
| LLM 缓存 | 对相同合同文本 Hash 做 Redis 缓存（24h TTL） | 重复分析响应 <50ms |
| 流式返回 | SSE (Server-Sent Events) 逐段返回报告 | 用户感知延迟降低 60% |
| 超时策略 | LLM 超时 60s → 降级返回基础分析 | 避免 504 |
| 并发控制 | asyncio.Semaphore 限制 LLM 并发数 | 保护 API 配额 |
| 预检优化 | 前端先做关键词预检，提前拦截无法识别类型 | 减少无效 LLM 调用 |

### 10.4 Docker 部署

```dockerfile
# Dockerfile
FROM python:3.11-slim

RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-chi-sim \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

```yaml
# docker-compose.yml
version: '3.8'
services:
  api:
    build: .
    ports:
      - "8000:8000"
    env_file:
      - .env
    depends_on:
      - redis
      - db
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"

  db:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: contractguard
      POSTGRES_PASSWORD: ${DB_PASSWORD}
      POSTGRES_DB: contractguard
    volumes:
      - pgdata:/var/lib/postgresql/data

volumes:
  pgdata:
```

---

## 附录 A：错误码表

| Code | HTTP Status | 说明 |
|------|------------|------|
| UNRECOGNIZED_CONTRACT_TYPE | 200 | 无法识别合同类型 |
| NO_SPECIALIZED_RULES | 200 | 当前类型无专项规则库 |
| EMPTY_CONTENT | 400 | 合同内容为空 |
| UNSUPPORTED_FILE_FORMAT | 400 | 不支持的文件格式 |
| FILE_TOO_LARGE | 413 | 文件超过大小限制 |
| RATE_LIMIT_EXCEEDED | 429 | 超出调用频率限制 |
| LLM_TIMEOUT | 504 | LLM 调用超时 |
| LLM_ERROR | 500 | LLM 服务异常 |
| INTERNAL_ERROR | 500 | 服务器内部错误 |

## 附录 B：前端交互状态机

```
                  ┌──────────┐
                  │   idle   │
                  └────┬─────┘
                       │ 用户上传文件/输入文本
                       ▼
                  ┌──────────┐
                  │ uploading│
                  └────┬─────┘
                       │ 文件上传完成
                       ▼
                  ┌──────────┐
                  │ analyzing│◄──── 展示进度动画 / 骨架屏
                  └────┬─────┘
                       │
            ┌──────────┼──────────┐
            ▼          ▼          ▼
       ┌─────────┐ ┌─────────┐ ┌───────┐
       │ success │ │ warning │ │ error │
       └────┬────┘ └────┬────┘ └───┬───┘
            │           │           │
            │    展示完整报告   展示错误信息
            │    + warning提示  + 重试按钮
            │           │           │
            └───────────┴───────────┘
                        │
                  用户点击"重新分析"
                        │
                        ▼
                   ┌──────────┐
                   │   idle   │
                   └──────────┘
```

---

*文档版本：v1.0 | 创建日期：2026-07-26 | 交付给：Trae 开发团队*