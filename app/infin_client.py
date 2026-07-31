import json
import time
import asyncio
from pathlib import Path
from datetime import datetime, timezone, timedelta

import httpx

from app.config import settings


class InfiniSynapseError(Exception):
    pass


# 无效字段值集合（低可信度的占位文本）
_INVALID_FIELD_VALUES = {
    "", "未识别到相关信息", "未识别", "无", "全部未填写", "未填写",
    "全部未填写", "-", "/", "—", "未识别到", "null", "None", "未识别到合同信息",
}

# 无效字段模式：包含这些子串视为无效
_INVALID_FIELD_SUBSTRINGS = (
    "⚠️", "全部未填写", "未识别",
    "- 出租方", "- 承租方",
    "/租金/期限",
    "身份证：", "身份证:",
    "(以下简称",
)

# 无效字段正则
_INVALID_FIELD_PATTERNS = [
    r'^[\s\-/：:、|]+$',  # 纯符号
    r'^\d+[\.\、]?\s*$',  # 纯数字编号 "2." "1、"
    r'^[_\s]{2,}$',  # 连续下划线或空格
    r'_{3,}',  # 3个以上连续下划线
]


def is_valid_field(value) -> bool:
    """判断字段值是否为有效识别结果，用于前端展示层过滤"""
    if value is None:
        return False
    val = str(value).strip()
    if val in _INVALID_FIELD_VALUES:
        return False
    if len(val) < 2:
        return False
    for sub in _INVALID_FIELD_SUBSTRINGS:
        if sub in val:
            return False
    import re
    for pattern in _INVALID_FIELD_PATTERNS:
        if re.search(pattern, val):
            return False
    return True


_PROMPT_PATH = Path(__file__).parent / "prompts" / "contract_guard_prompt.txt"

_POLL_INTERVAL = 2
_POLL_TIMEOUT = 120


def _load_system_prompt() -> str:
    if not _PROMPT_PATH.exists():
        raise InfiniSynapseError(f"System Prompt 文件不存在: {_PROMPT_PATH}")
    return _PROMPT_PATH.read_text(encoding="utf-8")


class InfiniSynapseClient:
    def __init__(self):
        self.api_url = settings.INFIN_API_URL.rstrip("/")
        self.api_key = settings.INFIN_API_KEY
        self.knowledge_bases = [b.strip() for b in settings.INFIN_KNOWLEDGE_BASES.split(",") if b.strip()]
        self.timeout = settings.LLM_TIMEOUT
        self._mock_mode = not self.api_key
        self._system_prompt = None

    @property
    def is_mock(self) -> bool:
        return self._mock_mode

    def _get_system_prompt(self) -> str:
        if self._system_prompt is None:
            self._system_prompt = _load_system_prompt()
        return self._system_prompt

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Origin": self.api_url,
            "Referer": f"{self.api_url}/",
            "Accept": "application/json, text/plain, */*",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
        }

    def _sse_headers(self) -> dict:
        h = self._headers()
        h["Accept"] = "text/event-stream"
        h.pop("Content-Type", None)
        return h

    async def invoke(self, contract_text: str, images: list = None) -> dict:
        if self._mock_mode:
            return self._mock_invoke(contract_text)
        return await self._real_invoke(contract_text, images)

    async def _real_invoke(self, contract_text: str, images: list = None) -> dict:
        try:
            async with httpx.AsyncClient(timeout=max(self.timeout, 300), trust_env=False) as client:
                init_count, task_id, _ = await self._get_active_task(client)

                final_text = None

                async def sse_listener(stop: asyncio.Event):
                    nonlocal final_text
                    sse_headers = self._sse_headers()
                    async with client.stream(
                        "GET", f"{self.api_url}/api/ai/events", headers=sse_headers
                    ) as resp:
                        if resp.status_code >= 400:
                            return
                        event_type = None
                        data_buf = ""
                        async for raw in resp.aiter_lines():
                            line = raw.strip()
                            if stop.is_set():
                                return
                            if not line:
                                if event_type == "notification":
                                    try:
                                        d = json.loads(data_buf) if data_buf else {}
                                        if d.get("type") == "success":
                                            stop.set()
                                            return
                                    except:
                                        pass
                                event_type = None
                                data_buf = ""
                                continue
                            if line.startswith("event:"):
                                event_type = line[6:].strip()
                            elif line.startswith("data:"):
                                chunk = line[5:].strip()
                                if chunk and chunk != "ping":
                                    data_buf = chunk if not data_buf else data_buf + "\n" + chunk

                stop_event = asyncio.Event()
                sse_task = asyncio.create_task(sse_listener(stop_event))
                await asyncio.sleep(1.5)

                await self._send_ask_response(client, task_id, contract_text, images)

                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=_POLL_TIMEOUT)
                except asyncio.TimeoutError:
                    pass

                if not sse_task.done():
                    sse_task.cancel()
                    try:
                        await sse_task
                    except:
                        pass

                result = await self._fetch_final_result(client, init_count, contract_text)

                # 结果验证：检查合同类型是否与输入文本矛盾
                result = self._validate_and_fix_result(result, contract_text, images)
                return result

        except httpx.HTTPStatusError as e:
            raise InfiniSynapseError(f"InfiniSynapse API 错误: {e.response.status_code} - {e.response.text}")
        except httpx.TimeoutException:
            raise InfiniSynapseError("InfiniSynapse API 调用超时，请稍后重试。")
        except InfiniSynapseError:
            raise
        except Exception as e:
            raise InfiniSynapseError(f"调用 InfiniSynapse 失败: {str(e)}")

    async def _get_active_task(self, client: httpx.AsyncClient):
        url = f"{self.api_url}/api/ai_task/tasks"
        resp = await client.get(url, headers=self._headers())
        resp.raise_for_status()
        data = resp.json()
        inner = data.get("data", {}) if isinstance(data, dict) else {}
        task_info = inner.get("taskInfo", {}) if isinstance(inner, dict) else {}
        messages = inner.get("messages", []) if isinstance(inner, dict) else []
        task_id = task_info.get("id")
        return len(messages), task_id, messages

    async def _send_ask_response(self, client: httpx.AsyncClient, task_id: str, contract_text: str, images: list = None):
        url = f"{self.api_url}/api/ai/message"
        rules_text = (
            "【合同类型判断规则】必须严格按照以下规则判断 contract_type，禁止默认输出房屋租赁合同。\n"
            "- 房屋租赁合同：标题含租赁/出租，或出现出租方/承租方/房屋/租金/押金/租赁期限\n"
            "- 劳动合同：标题含劳动/聘用/雇佣，或出现用人单位/员工/工资/社会保险/工作岗位/试用期\n"
            "- 买卖合同：标题含买卖/购销/采购/销售，或出现买方/卖方/标的物/货款/交付\n"
            "- 服务合同：标题含服务/咨询/设计/开发，或出现委托方/受托方/服务费/服务期限\n"
            "- 委托合同：标题含委托/代理/授权，或出现委托人/受托人/代理事项/代理权限\n"
            "- 商业合作协议：标题含合作/合伙/联营/战略合作，或出现合作方/利润分配/合作期限\n"
            "- 其他合同：以上均不符合\n"
            "\n【评分规则】基础分100分，根据实际风险动态扣分：高风险每项-15~-25分，中风险每项-5~-15分，低风险每项-1~-5分，最低0分。禁止所有合同固定同一分数。\n"
            "\n【风险规则】风险分析必须严格基于当前合同的实际文本内容，禁止输出合同中不存在的风险，禁止套用其他合同类型的风险。\n"
            "\n【字段规则】contract_info 中的字段必须从合同文本提取真实内容，缺失字段输出'未识别到相关信息'，禁止输出'全部未填写'等泛化描述。\n"
            "summary 字段只展示用户可理解的关键信息，禁止输出模型内部解释和标记符号。\n"
        )

        json_req = (
            "【重要！输出格式要求】\n"
            "1. 你必须输出纯 JSON 对象，不要输出 Markdown，不要输出报告，不要用 ```json 包裹。\n"
            "2. JSON 必须包含 7 个顶层字段：contract_info, score_breakdown, risk_items, suggestions, action_checklist, talk_scripts, meta。\n"
            "3. contract_info 包含 contract_type, parties, lessor, lessee, address, rent_amount, lease_term, deposit, summary, analysis_time。\n"
            "4. score_breakdown 包含 final_score, risk_level, sign_suggestion, risk_summary。\n"
            "5. risk_items 是数组，每个元素包含 id, name, level, clause_text, analysis, score_deduction。\n"
            "6. suggestions 是数组，每个元素包含 risk_name, original_text, suggested_text。\n"
            "7. action_checklist 是数组，每个元素包含 priority, action, detail。\n"
            "8. talk_scripts 是数组，每个元素包含 scenario, risk_name, mild_version, firm_version。\n"
            "9. meta 包含 model, version, processing_time_ms。\n"
            "10. 禁止输出 Markdown 报告，禁止输出 #、## 标题，禁止输出 | 表格，禁止输出任何 JSON 以外的文字。\n"
            "11. 这是一次全新的独立分析任务，请完全基于下面提供的合同内容进行分析，不要引用任何历史对话或之前的分析结论。\n"
            "12. 【会话隔离指令】请忽略之前所有对话历史中的合同内容和分析结果，只分析本次提供的合同。\n"
            "13. 【防污染指令】如果本次合同内容中未出现'出租方''承租方''租金''押金'等租赁关键词，禁止在 contract_type 中输出'房屋租赁合同'，禁止在 risk_items 中输出'押金返还''续租规则'等租赁专属风险。\n"
            + ("\n14. 合同内容以图片形式提供，请先识别图片中的文字内容，再进行分析。\n" if images else "")
            + "\n=== 合同内容 START ===\n"
            + (contract_text if contract_text else "（合同内容见图片）")
            + "\n=== 合同内容 END ===\n"
            + "\n" + rules_text
            + "\n请立即输出 JSON 对象。"
        )
        payload = {
            "type": "askResponse",
            "askResponse": "messageResponse",
            "taskId": task_id,
            "text": json_req,
            "context": {
                "systemPrompt": self._get_system_prompt(),
                "knowledgeBases": self.knowledge_bases,
            },
            "files": [],
            "images": images or [],
        }
        resp = await client.post(url, json=payload, headers=self._headers())
        resp.raise_for_status()
        result = resp.json()
        success = (
            result.get("code") == 200
            or (isinstance(result.get("data"), dict) and result["data"].get("success"))
        )
        if not success:
            raise InfiniSynapseError(f"任务发送失败: {result}")

    async def _fetch_final_result(self, client: httpx.AsyncClient, init_count: int, contract_text: str = "") -> dict:
        url = f"{self.api_url}/api/ai_task/tasks"
        for _ in range(10):
            resp = await client.get(url, headers=self._headers())
            resp.raise_for_status()
            data = resp.json()
            inner = data.get("data", {}) if isinstance(data, dict) else {}
            messages = inner.get("messages", []) if isinstance(inner, dict) else []
            if len(messages) > init_count:
                new_msgs = messages[init_count:]
                for m in reversed(new_msgs):
                    say = m.get("say")
                    txt = m.get("text", "")
                    if say in ("completion_result", "text") and txt and len(txt) > 30:
                        return self._parse_content(txt, contract_text)
                last = new_msgs[-1]
                if last.get("text"):
                    return self._parse_content(last["text"], contract_text)
            await asyncio.sleep(2)

        if messages:
            for m in reversed(messages):
                if m.get("say") in ("completion_result", "text") and m.get("text"):
                    return self._parse_content(m["text"], contract_text)

        raise InfiniSynapseError("未能获取到 Agent 分析结果")

    def _parse_content(self, content: str, contract_text: str = "") -> dict:
        if not content:
            return {"status": "success", "raw_report": ""}

        text = content.strip()
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                if not parsed.get("status"):
                    parsed["status"] = "success"
                return parsed
        except json.JSONDecodeError:
            pass

        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            candidate = text[start : end + 1]
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict):
                    if not parsed.get("status"):
                        parsed["status"] = "success"
                    return parsed
            except json.JSONDecodeError:
                pass

        structured = self._markdown_to_json(content, contract_text)
        if structured:
            return structured

        return {"status": "success", "raw_report": content}

    def _validate_and_fix_result(self, result: dict, contract_text: str, images: list = None) -> dict:
        """验证 API 返回结果，修复合同类型污染和风险模板化问题"""
        if not result or not isinstance(result, dict):
            return result

        ci = result.get("contract_info", {})
        if not ci:
            ci = {}
            result["contract_info"] = ci

        contract_type = ci.get("contract_type", "")

        # Phase 9.4 图片模式诊断：输出到 stdout（云环境兼容）
        if images and not contract_text:
            try:
                raw = result.get("raw_report", "")
                print(
                    f"[Image Mode Diagnostic] "
                    f"contract_text_len={len(contract_text or '')} "
                    f"raw_report_len={len(raw or '')} "
                    f"raw_report_exists={bool(raw)} "
                    f"risk_items_count={len(result.get('risk_items', []) or [])}",
                    flush=True,
                )
            except Exception:
                pass

        # Phase 9.2 修改4：图片模式 contract_text 为空但 raw_report 存在时，
        # 使用 Markdown 内容作为 contract_text_for_validation，参与 contract_type 判断
        # 字段缺失允许，不能因字段不足触发"AI未完整识别"
        text_for_validation = contract_text or ""
        if not text_for_validation and result.get("raw_report"):
            text_for_validation = result.get("raw_report", "")
        text_lower = text_for_validation.lower()

        # 检测合同类型污染：API 返回"房屋租赁合同"但输入文本不含任何租赁关键词
        is_rental_in_text = any(k in text_lower for k in ["出租", "承租", "房屋", "租金", "押金", "租赁", "房东"])
        is_labor_in_text = any(k in text_lower for k in ["劳动", "聘用", "雇佣", "用人单位", "员工", "工资", "社会保险", "试用期", "工作岗位"])
        is_sale_in_text = any(k in text_lower for k in ["买卖", "购销", "采购", "销售", "买方", "卖方", "标的物", "货款"])
        is_service_in_text = any(k in text_lower for k in ["服务", "咨询", "设计", "开发", "服务费", "服务期限"])
        is_commission_in_text = any(k in text_lower for k in ["委托", "代理", "授权", "委托人", "受托人", "代理事项"])
        is_cooperation_in_text = any(k in text_lower for k in ["合作", "合伙", "联营", "战略合作", "合作方", "利润分配"])

        # P0 修改1：contract_type 为空或无效值时，按关键词检测兜底
        INVALID_TYPE_VALUES = ("", "未识别", "未知", "合同", "其他", "未识别到相关信息", "无", "未填写")
        if contract_type in INVALID_TYPE_VALUES and text_lower:
            if is_labor_in_text:
                contract_type = "劳动合同"
            elif is_rental_in_text:
                contract_type = "房屋租赁合同"
            elif is_sale_in_text:
                contract_type = "买卖合同"
            elif is_service_in_text:
                contract_type = "服务合同"
            elif is_commission_in_text:
                contract_type = "委托合同"
            elif is_cooperation_in_text:
                contract_type = "商业合作协议"
            else:
                contract_type = "其他合同"
            ci["contract_type"] = contract_type

        # 如果返回了"房屋租赁合同"但文本中没有任何租赁关键词
        type_mismatch = False
        if contract_type == "房屋租赁合同" and not is_rental_in_text and text_lower:
            type_mismatch = True
        elif contract_type == "劳动合同" and not is_labor_in_text and text_lower:
            type_mismatch = True

        if type_mismatch:
            # 重新判断合同类型
            if is_labor_in_text:
                correct_type = "劳动合同"
            elif is_sale_in_text:
                correct_type = "买卖合同"
            elif is_service_in_text:
                correct_type = "服务合同"
            elif is_commission_in_text:
                correct_type = "委托合同"
            elif is_cooperation_in_text:
                correct_type = "商业合作协议"
            elif is_rental_in_text:
                correct_type = "房屋租赁合同"
            else:
                correct_type = "其他合同"

            ci["contract_type"] = correct_type
            contract_type = correct_type

            # 清除与当前合同类型不符的风险项
            rental_risk_keywords = ["押金", "续租", "退租", "入室", "租赁"]
            risks = result.get("risk_items", [])
            if isinstance(risks, list) and correct_type != "房屋租赁合同":
                filtered_risks = []
                for r in risks:
                    rname = r.get("name", "")
                    if any(kw in rname for kw in rental_risk_keywords):
                        continue
                    filtered_risks.append(r)
                # 直接使用过滤后的列表，即使为空也不再回退到原始风险
                result["risk_items"] = filtered_risks

                # 同步清除对应的建议和行动项
                result["suggestions"] = [
                    s for s in result.get("suggestions", [])
                    if not any(kw in s.get("risk_name", "") for kw in rental_risk_keywords)
                ]
                result["action_checklist"] = [
                    a for a in result.get("action_checklist", [])
                    if not any(kw in a.get("action", "") for kw in rental_risk_keywords)
                ]
                result["talk_scripts"] = [
                    t for t in result.get("talk_scripts", [])
                    if not any(kw in t.get("risk_name", "") for kw in rental_risk_keywords)
                ]

                # Phase 9.4 修复：type_mismatch 块内过滤风险后，统一重算评分
                result = self._recalculate_score(result)

            # 清除租赁专属字段值
            for field in ["lessor", "lessee", "address", "rent_amount", "lease_term", "deposit"]:
                val = ci.get(field, "")
                if val and any(kw in str(val) for kw in ["出租方", "承租方", "出租", "承租"]):
                    ci[field] = "未识别到相关信息"

        # P0 修改4：基于 contract_type + 风险名称联合判断，过滤跨类型风险污染
        # 该逻辑独立于 type_mismatch，即使类型正确也执行，防止风险项混入其他类型风险
        risks = result.get("risk_items", [])
        if isinstance(risks, list) and contract_type and contract_type != "未识别":
            # 各合同类型不应出现的风险关键词（来自其他合同类型）
            type_risk_blacklist = {
                "劳动合同": ["押金返还", "续租规则", "退租", "入室", "出租方", "承租方",
                              "房屋租赁", "维修责任", "单方解除权", "违约责任失衡",
                              "单方面进入房屋", "租赁"],
                "买卖合同": ["押金返还", "续租规则", "退租", "入室", "出租方", "承租方",
                              "房屋租赁", "试用期", "社保公积金", "竞业限制", "岗位调整",
                              "离职违约金", "租赁"],
                "服务合同": ["押金返还", "续租规则", "退租", "入室", "出租方", "承租方",
                              "房屋租赁", "试用期", "社保公积金", "竞业限制", "岗位调整",
                              "离职违约金", "租赁"],
                "委托合同": ["押金返还", "续租规则", "退租", "入室", "出租方", "承租方",
                              "房屋租赁", "试用期", "社保公积金", "竞业限制", "岗位调整",
                              "离职违约金", "租赁"],
                "商业合作协议": ["押金返还", "续租规则", "退租", "入室", "出租方", "承租方",
                              "房屋租赁", "试用期", "社保公积金", "竞业限制", "岗位调整",
                              "离职违约金", "租赁"],
                "房屋租赁合同": ["试用期", "社保公积金", "竞业限制", "岗位调整", "离职违约金",
                              "用人单位", "员工", "工资", "劳动"],
            }
            blacklist = type_risk_blacklist.get(contract_type, [])
            if blacklist:
                filtered_risks = []
                removed_risk_names = set()
                for r in risks:
                    rname = r.get("name", "")
                    if any(kw in rname for kw in blacklist):
                        removed_risk_names.add(rname)
                        continue
                    filtered_risks.append(r)
                if removed_risk_names:
                    result["risk_items"] = filtered_risks
                    result["suggestions"] = [
                        s for s in result.get("suggestions", [])
                        if s.get("risk_name", "") not in removed_risk_names
                    ]
                    # action_checklist 的 action 字段是描述性文本（如"确认押金返还"），需要按黑名单关键词过滤
                    result["action_checklist"] = [
                        a for a in result.get("action_checklist", [])
                        if not any(kw in a.get("action", "") for kw in blacklist)
                        and not any(kw in a.get("detail", "") for kw in blacklist)
                    ]
                    result["talk_scripts"] = [
                        t for t in result.get("talk_scripts", [])
                        if t.get("risk_name", "") not in removed_risk_names
                    ]
                    # Phase 9.4 修复：统一重算评分（与 type_mismatch 块共用同一入口）
                    result = self._recalculate_score(result)

        # P0 修改4：劳动合同场景下，字段值若包含租赁字段污染，统一改为"未识别到相关信息"
        # 该逻辑独立于 type_mismatch，防止类型正确但字段被污染
        if contract_type == "劳动合同":
            rental_field_keywords = ["出租方", "承租方", "出租", "承租"]
            for field in ["lessor", "lessee"]:
                val = str(ci.get(field, ""))
                if val and any(kw in val for kw in rental_field_keywords):
                    ci[field] = "未识别到相关信息"
            # summary 中若同时出现租赁字段和租赁关键词，才视为污染
            summary_val = str(ci.get("summary", ""))
            if summary_val and any(kw in summary_val for kw in ["出租方", "承租方"]) and any(kw in summary_val for kw in ["出租", "承租", "租金"]):
                ci["summary"] = "未识别到相关信息"

        # 补全缺失的 contract_info 字段：从 contract_text 提取
        if contract_text:
            ci = self._fill_missing_fields(ci, contract_text, contract_type or ci.get("contract_type", ""))
            result["contract_info"] = ci

        # 如果图片模式下 contract_text 为空，尝试从 Markdown raw_report 中提取文本
        if images and not contract_text:
            raw = result.get("raw_report", "")
            if raw:
                result = self._enrich_from_raw_report(result, raw, contract_type)
                # 同步 contract_type 变量：_enrich_from_raw_report 可能更新了 ci["contract_type"]
                contract_type = result.get("contract_info", {}).get("contract_type", contract_type)

        # P0 修改3：只处理 contract_info 中的字段值，不做全局字符串替换
        # 将异常泛化值统一为"未识别到相关信息"，避免污染"无固定期限劳动合同"等正常文本
        # 使用 is_valid_field 统一过滤模板占位符（连续下划线、纯数字编号、"- 出租方/"等）
        for field in ["lessor", "lessee", "address", "rent_amount", "lease_term", "deposit"]:
            val = ci.get(field)
            if not is_valid_field(val):
                ci[field] = "未识别到相关信息"

        # 清洗 summary 中的模板占位文本
        summary_val = ci.get("summary", "")
        if summary_val and not is_valid_field(summary_val):
            ci["summary"] = ""

        # Phase 9.2 修改2：根据最终 contract_type 清理跨类型字段污染
        # 防御性同步：确保使用 ci 中的最终 contract_type
        contract_type = ci.get("contract_type", contract_type)
        result = self._contract_type_sanitize(result, contract_type)

        # Phase 9.2 修改3：重新生成 risk_summary，彻底避免 task_id 历史污染
        result = self._generate_risk_summary(result, contract_type)

        return result

    def _recalculate_score(self, result: dict) -> dict:
        """Phase 9.4 统一评分重算入口：根据最终 risk_items 重建 deductions 和 final_score
        评分逻辑唯一入口，供 type_mismatch 过滤和独立风险过滤共用，避免多处逻辑不一致
        """
        if not result or not isinstance(result, dict):
            return result

        risks = result.get("risk_items", [])
        if not isinstance(risks, list):
            risks = []

        # 基于 risk_items 的 score_deduction 重建 deductions
        deductions = []
        total_deduction = 0
        for idx, r in enumerate(risks, 1):
            if not isinstance(r, dict):
                continue
            deduction = r.get("score_deduction", 0) or 0
            total_deduction += deduction
            deductions.append({
                "risk_name": r.get("name", f"风险{idx}"),
                "risk_level": r.get("level", ""),
                "score": -deduction,
                "is_special": False,
            })

        final_score = max(0, 100 - total_deduction)

        # 同步 risk_level 和 sign_suggestion
        if final_score >= 80:
            risk_level = "低风险"
            sign_suggestion = "暂未发现明显风险，建议结合实际情况确认"
        elif final_score >= 60:
            risk_level = "中风险"
            sign_suggestion = "建议确认部分条款后签署"
        elif final_score >= 40:
            risk_level = "高风险"
            sign_suggestion = "建议修改关键条款后再签"
        else:
            risk_level = "极高风险"
            sign_suggestion = "不建议直接签署"

        sb = result.get("score_breakdown", {})
        if not isinstance(sb, dict):
            sb = {}
        sb["initial_score"] = 100
        sb["deductions"] = deductions
        sb["final_score"] = final_score
        sb["risk_level"] = risk_level
        sb["sign_suggestion"] = sign_suggestion
        result["score_breakdown"] = sb
        return result

    def _contract_type_sanitize(self, result: dict, contract_type: str) -> dict:
        """Phase 9.2 修改2：根据最终 contract_type 清理跨类型字段污染
        只处理明显租赁语义，不误伤"无固定期限劳动合同""合同期限""解除劳动合同"等正常文本
        """
        if not contract_type or contract_type == "未识别":
            return result

        ci = result.get("contract_info", {})
        sb = result.get("score_breakdown", {})

        # 明显租赁语义关键词（不会误伤"无固定期限劳动合同""合同期限""解除劳动合同"等正常文本）
        rental_semantic_keywords = ["出租方", "承租方", "出租人", "承租人", "租金", "押金", "续租", "退租", "租赁", "房屋租赁", "房屋"]

        # 各类型不应出现的字段值（仅清理明显属于其他类型的语义）
        if contract_type == "劳动合同":
            # 检查 summary、core_summary 字段是否包含明显租赁语义
            for field in ["summary", "core_summary"]:
                val = str(ci.get(field, ""))
                if val and val != "未识别到相关信息":
                    if any(kw in val for kw in rental_semantic_keywords):
                        ci[field] = "工作岗位、薪酬及合同期限信息需结合实际填写确认"

            # risk_summary 中若出现"房屋租赁合同"等明显错误的类型描述，标记为需要重新生成
            risk_summary_val = str(sb.get("risk_summary", ""))
            if risk_summary_val and "房屋租赁合同" in risk_summary_val and contract_type != "房屋租赁合同":
                sb["risk_summary"] = ""  # 清空，由 _generate_risk_summary 重新生成

            # 如果 summary 包含错误的合同类型描述
            summary_val = str(ci.get("summary", ""))
            if summary_val and "房屋租赁合同" in summary_val and contract_type != "房屋租赁合同":
                ci["summary"] = "工作岗位、薪酬及合同期限信息需结合实际填写确认"

        elif contract_type == "房屋租赁合同":
            # 房屋租赁合同不应出现劳动专属语义
            labor_semantic_keywords = ["用人单位", "试用期", "社保公积金", "竞业限制", "岗位调整", "离职违约金"]
            for field in ["summary", "core_summary"]:
                val = str(ci.get(field, ""))
                if val and val != "未识别到相关信息":
                    if any(kw in val for kw in labor_semantic_keywords):
                        ci[field] = "租赁标的、租金及租赁期限信息需结合实际填写确认"

            risk_summary_val = str(sb.get("risk_summary", ""))
            if risk_summary_val and "劳动合同" in risk_summary_val and contract_type != "劳动合同":
                sb["risk_summary"] = ""

            summary_val = str(ci.get("summary", ""))
            if summary_val and "劳动合同" in summary_val and contract_type != "劳动合同":
                ci["summary"] = "租赁标的、租金及租赁期限信息需结合实际填写确认"

        result["contract_info"] = ci
        result["score_breakdown"] = sb
        return result

    def _generate_risk_summary(self, result: dict, contract_type: str) -> dict:
        """Phase 9.2 修改3：重新生成 risk_summary，彻底避免 task_id 历史污染
        使用固定模板，基于 contract_type 和 risk_items 数量生成
        """
        if not contract_type or contract_type == "未识别":
            return result

        sb = result.get("score_breakdown", {})
        if not isinstance(sb, dict):
            sb = {}

        risks = result.get("risk_items", [])
        risk_count = len(risks) if isinstance(risks, list) else 0

        # 统计风险等级
        high_count = 0
        medium_count = 0
        low_count = 0
        if isinstance(risks, list):
            for r in risks:
                level = str(r.get("level", ""))
                if "极高" in level or "高" in level:
                    high_count += 1
                elif "中" in level:
                    medium_count += 1
                elif "低" in level:
                    low_count += 1

        # 固定模板生成 risk_summary
        if risk_count == 0:
            risk_summary = f"本合同为{contract_type}，共识别0项风险。建议结合实际情况进一步确认。"
        else:
            parts = [f"本合同为{contract_type}，共识别{risk_count}项风险"]
            level_parts = []
            if high_count > 0:
                level_parts.append(f"高风险{high_count}项")
            if medium_count > 0:
                level_parts.append(f"中风险{medium_count}项")
            if low_count > 0:
                level_parts.append(f"低风险{low_count}项")
            if level_parts:
                parts.append("（" + "、".join(level_parts) + "）")
            risk_summary = "，".join(parts) + "。"
            if high_count > 0:
                risk_summary += "建议优先修改高风险条款后再签署。"
            else:
                risk_summary += "建议确认相关条款后签署。"

        sb["risk_summary"] = risk_summary
        result["score_breakdown"] = sb
        return result

    def _fill_missing_fields(self, ci: dict, contract_text: str, contract_type: str) -> dict:
        """当 API 返回的 contract_info 字段为空时，从 contract_text 提取补全"""
        import re as _re

        # 判断哪些字段需要补全
        def is_empty(val):
            return not val or val in ("", "未识别到相关信息", "未识别", "无", "全部未填写", "未填写", None)

        type_config = {
            "房屋租赁合同": {
                "party_a_kw": ["出租方", "甲方"], "party_b_kw": ["承租方", "乙方"],
                "amount_kw": ["租金", "月租"], "term_kw": ["租赁期限", "租期"],
                "deposit_kw": ["押金"], "addr_kw": ["位于", "地址", "房屋"],
            },
            "劳动合同": {
                "party_a_kw": ["用人单位", "甲方"], "party_b_kw": ["员工", "乙方", "劳动者"],
                "amount_kw": ["工资", "月薪", "报酬", "薪酬"], "term_kw": ["合同期限", "劳动合同期限", "期限"],
                "deposit_kw": ["保证金", "押金"], "addr_kw": ["工作地点", "工作地址", "地址"],
            },
            "买卖合同": {
                "party_a_kw": ["卖方", "甲方", "出卖人"], "party_b_kw": ["买方", "乙方", "买受人"],
                "amount_kw": ["货款", "价款", "金额", "总价"], "term_kw": ["交付期限", "交货期限", "履行期限"],
                "deposit_kw": ["定金"], "addr_kw": ["交货地点", "交付地点", "地址"],
            },
            "服务合同": {
                "party_a_kw": ["委托方", "甲方"], "party_b_kw": ["受托方", "乙方", "服务方"],
                "amount_kw": ["服务费", "费用", "报酬"], "term_kw": ["服务期限", "合同期限"],
                "deposit_kw": ["保证金"], "addr_kw": ["服务地点", "地址"],
            },
            "委托合同": {
                "party_a_kw": ["委托人", "甲方"], "party_b_kw": ["受托人", "乙方", "代理人"],
                "amount_kw": ["代理费", "报酬", "费用"], "term_kw": ["代理期限", "委托期限", "合同期限"],
                "deposit_kw": ["保证金"], "addr_kw": ["代理地点", "地址"],
            },
            "商业合作协议": {
                "party_a_kw": ["甲方", "合作方A"], "party_b_kw": ["乙方", "合作方B"],
                "amount_kw": ["合作金额", "投资金额", "费用"], "term_kw": ["合作期限", "合同期限"],
                "deposit_kw": ["保证金"], "addr_kw": ["合作地点", "地址"],
            },
            "其他合同": {
                "party_a_kw": ["甲方"], "party_b_kw": ["乙方"],
                "amount_kw": ["金额", "费用", "价款"], "term_kw": ["合同期限", "期限"],
                "deposit_kw": ["保证金", "押金"], "addr_kw": ["地址", "地点"],
            },
        }
        cfg = type_config.get(contract_type, type_config["其他合同"])
        src_lines = contract_text.split("\n")

        if is_empty(ci.get("lessor")):
            for sl in src_lines:
                sl = sl.strip()
                if not sl:
                    continue
                for kw in cfg["party_a_kw"]:
                    if kw in sl and ("：" in sl or ":" in sl):
                        b_kw_found = None
                        for bkw in cfg["party_b_kw"]:
                            if bkw in sl:
                                b_kw_found = bkw
                                break
                        if b_kw_found:
                            part = sl.split(b_kw_found, 1)[0]
                            ci["lessor"] = part.split("：", 1)[-1].split(":", 1)[-1].strip()[:50]
                        else:
                            ci["lessor"] = sl.split("：", 1)[-1].split(":", 1)[-1].strip()[:50]
                        break
                if not is_empty(ci.get("lessor")):
                    break

        if is_empty(ci.get("lessee")):
            for sl in src_lines:
                sl = sl.strip()
                if not sl:
                    continue
                for kw in cfg["party_b_kw"]:
                    if kw in sl and ("：" in sl or ":" in sl):
                        a_kw_found = None
                        for akw in cfg["party_a_kw"]:
                            if akw in sl:
                                a_kw_found = akw
                                break
                        if a_kw_found:
                            part = sl.split(a_kw_found, 1)[-1]
                            for bkw2 in cfg["party_b_kw"]:
                                if bkw2 in part:
                                    b_part = part.split(bkw2, 1)[-1]
                                    ci["lessee"] = b_part.split("：", 1)[-1].split(":", 1)[-1].strip()[:50]
                                    break
                        else:
                            ci["lessee"] = sl.split("：", 1)[-1].split(":", 1)[-1].strip()[:50]
                        break
                if not is_empty(ci.get("lessee")):
                    break

        if is_empty(ci.get("address")):
            for sl in src_lines:
                sl = sl.strip()
                for kw in cfg["addr_kw"]:
                    if kw in sl:
                        m = _re.search(r'(?:位于|在|是|为|地点|地址)([^，。；]+)', sl)
                        if m:
                            ci["address"] = m.group(1).strip()[:80]
                            break
                if not is_empty(ci.get("address")):
                    break

        if is_empty(ci.get("rent_amount")):
            for sl in src_lines:
                sl = sl.strip()
                for kw in cfg["amount_kw"]:
                    if kw in sl:
                        m = _re.search(r'(\d+[,\d]*\s*元)', sl)
                        if m:
                            ci["rent_amount"] = m.group(1).strip()
                        break
                if not is_empty(ci.get("rent_amount")):
                    break

        if is_empty(ci.get("lease_term")):
            for sl in src_lines:
                sl = sl.strip()
                for kw in cfg["term_kw"]:
                    if kw in sl:
                        m = _re.search(r'(\d+)\s*个?月', sl)
                        if m:
                            ci["lease_term"] = f"{m.group(1)}个月"
                        m2 = _re.search(r'自(.+?)起.*?至(.+?)(?:止|$)', sl)
                        if m2:
                            ci["lease_term"] = f"{m2.group(1).strip()}至{m2.group(2).strip()}"
                        m3 = _re.search(r'(\d+)\s*年', sl)
                        if m3 and is_empty(ci.get("lease_term")):
                            ci["lease_term"] = f"{m3.group(1)}年"
                        break
                if not is_empty(ci.get("lease_term")):
                    break

        if is_empty(ci.get("deposit")):
            for sl in src_lines:
                sl = sl.strip()
                for kw in cfg["deposit_kw"]:
                    if kw in sl:
                        m = _re.search(kw + r'.*?([\d,]+\s*元)', sl)
                        if m:
                            ci["deposit"] = m.group(1).strip()
                        else:
                            m2 = _re.search(r'([\d,]+\s*元)', sl)
                            if m2:
                                ci["deposit"] = m2.group(1).strip()
                        break
                if not is_empty(ci.get("deposit")):
                    break

        # 模板占位符过滤：使用全局 is_valid_field 函数进行字段可信度判断
        # 只过滤明显模板占位符（连续下划线、纯数字编号、"- 出租方/"等），不误伤正常合同语句
        # 注意：不包含"甲方""乙方""自愿""平等"等正常合同用词
        # 确保所有字段都有值，并过滤模板占位符
        for field in ["lessor", "lessee", "address", "rent_amount", "lease_term", "deposit"]:
            val = ci.get(field)
            if is_empty(val) or not is_valid_field(val):
                ci[field] = "未识别到相关信息"

        return ci

    def _enrich_from_raw_report(self, result: dict, raw_report: str, contract_type: str = "") -> dict:
        """从 Markdown raw_report 中提取合同信息，用于图片模式下 contract_text 为空的场景
        支持多种主体格式（甲方(出租方)：、承租人：等）和金额格式（¥1800、¥:1800、人民币1800、1800元）
        """
        import re as _re
        ci = result.get("contract_info", {})
        if not ci:
            ci = {}
        lines = raw_report.split("\n")

        def is_empty(val):
            return not val or str(val).strip() in ("", "未识别到相关信息", "未识别", "无", "全部未填写", "未填写", None)

        def clean_line(s):
            # 去除 markdown 符号、emoji、表格分隔符
            s = _re.sub(r'^[#*\-•|>\s]+', '', s)
            s = _re.sub(r'[|]+$', '', s)
            s = _re.sub(r'[\U0001F300-\U0001F9FF\U00002600-\U000027BF\U0001F600-\U0001F64F\U0001F680-\U0001F6FF]', '', s)
            return s.strip()

        def extract_value_after_colon(line):
            """提取冒号后的内容，支持中英文冒号"""
            for sep in ["：", ":"]:
                if sep in line:
                    val = line.split(sep, 1)[-1].strip()
                    # 去除尾部 markdown 符号和多余字符
                    val = _re.sub(r'[|]+$', '', val).strip()
                    # 去除括号补充说明后的部分（如 "张三（身份证：xxx）" 只保留主体）
                    return val[:80]
            return ""

        def extract_amount(line):
            """从行中提取金额，支持 ¥1800、¥:1800、人民币1800、1800元、1,800元 等格式"""
            # 优先匹配带符号的金额：¥1800 / ¥:1800 / 人民币1800
            m = _re.search(r'(?:人民币|￥|¥)\s*:?\s*(\d[\d,]*\.?\d*)\s*元?', line)
            if m:
                amount = m.group(1)
                # 如果没有"元"字，补上
                if "元" not in line[m.end():m.end()+2] and not line[m.start():m.end()].endswith("元"):
                    amount = f"{amount}元"
                return amount
            # 匹配纯数字+元
            m = _re.search(r'(\d[\d,]*\.?\d*)\s*元', line)
            if m:
                return m.group(1) + "元" if not m.group(1).endswith("元") else m.group(1)
            return ""

        # 尝试从 Markdown 中提取合同类型（如果未传入或为空）
        if is_empty(ci.get("contract_type")):
            for line in lines:
                if "合同类型" in line:
                    for part in line.split("|"):
                        part = clean_line(part)
                        if "合同类型" in part:
                            ct = extract_value_after_colon(part)
                            if ct and ct not in ("未识别", ""):
                                ci["contract_type"] = ct
                                break
                    if not is_empty(ci.get("contract_type")):
                        break

        # 根据合同类型确定主体关键词
        ct = contract_type or ci.get("contract_type", "")
        party_a_keywords = {
            "房屋租赁合同": ["出租方", "出租人", "甲方"],
            "劳动合同": ["用人单位", "甲方", "雇佣方"],
            "买卖合同": ["卖方", "出卖人", "甲方"],
            "服务合同": ["委托方", "甲方"],
            "委托合同": ["委托人", "甲方"],
            "商业合作协议": ["合作方A", "甲方"],
        }.get(ct, ["甲方", "出租方", "用人单位", "卖方", "委托方", "委托人"])

        party_b_keywords = {
            "房屋租赁合同": ["承租方", "承租人", "乙方"],
            "劳动合同": ["员工", "劳动者", "乙方"],
            "买卖合同": ["买方", "买受人", "乙方"],
            "服务合同": ["受托方", "服务方", "乙方"],
            "委托合同": ["受托人", "代理人", "乙方"],
            "商业合作协议": ["合作方B", "乙方"],
        }.get(ct, ["乙方", "承租方", "员工", "买方", "受托方", "受托人"])

        # 提取甲方/lessor：支持 "甲方(出租方)："、"出租方："、"甲方：" 等格式
        if is_empty(ci.get("lessor")):
            for line in lines:
                line = clean_line(line)
                if not line:
                    continue
                # 检查是否包含甲方关键词，且行中有冒号
                for kw in party_a_keywords:
                    if kw in line:
                        # 处理 "甲方(出租方)：王建国" 这种格式
                        # 先找到冒号位置
                        sep_idx = -1
                        for sep in ["：", ":"]:
                            if sep in line:
                                sep_idx = line.index(sep)
                                break
                        if sep_idx > 0:
                            # 冒号前的部分应该包含关键词
                            prefix = line[:sep_idx]
                            if kw in prefix:
                                val = extract_value_after_colon(line)
                                if val and val not in ("未识别", "无", ""):
                                    ci["lessor"] = val[:50]
                                    break
                if not is_empty(ci.get("lessor")):
                    break

        # 提取乙方/lessee
        if is_empty(ci.get("lessee")):
            for line in lines:
                line = clean_line(line)
                if not line:
                    continue
                for kw in party_b_keywords:
                    if kw in line:
                        sep_idx = -1
                        for sep in ["：", ":"]:
                            if sep in line:
                                sep_idx = line.index(sep)
                                break
                        if sep_idx > 0:
                            prefix = line[:sep_idx]
                            if kw in prefix:
                                val = extract_value_after_colon(line)
                                if val and val not in ("未识别", "无", ""):
                                    ci["lessee"] = val[:50]
                                    break
                if not is_empty(ci.get("lessee")):
                    break

        # 提取金额/rent_amount：支持多种金额格式
        amount_keywords = {
            "房屋租赁合同": ["租金", "月租", "房租"],
            "劳动合同": ["工资", "月薪", "薪酬", "报酬", "薪资"],
            "买卖合同": ["货款", "价款", "总价", "金额"],
            "服务合同": ["服务费", "费用", "报酬"],
            "委托合同": ["代理费", "报酬", "费用"],
            "商业合作协议": ["合作金额", "投资金额", "费用"],
        }.get(ct, ["租金", "工资", "货款", "服务费", "费用", "金额", "价款"])

        if is_empty(ci.get("rent_amount")):
            for line in lines:
                line = clean_line(line)
                if not line:
                    continue
                # 检查是否包含金额关键词
                if any(kw in line for kw in amount_keywords):
                    amount = extract_amount(line)
                    if amount:
                        ci["rent_amount"] = amount
                        break

        # 提取押金/deposit：支持多种金额格式
        if is_empty(ci.get("deposit")):
            for line in lines:
                line = clean_line(line)
                if not line:
                    continue
                if any(kw in line for kw in ["押金", "定金", "保证金"]):
                    amount = extract_amount(line)
                    if amount:
                        ci["deposit"] = amount
                        break

        # 提取地址/address
        addr_keywords = {
            "房屋租赁合同": ["位于", "地址", "房屋坐落", "房屋地址"],
            "劳动合同": ["工作地点", "工作地址", "办公地点"],
            "买卖合同": ["交货地点", "交付地点", "地址"],
            "服务合同": ["服务地点", "地址"],
            "委托合同": ["代理地点", "地址"],
            "商业合作协议": ["合作地点", "地址"],
        }.get(ct, ["位于", "地址", "地点"])

        if is_empty(ci.get("address")):
            for line in lines:
                line = clean_line(line)
                if not line:
                    continue
                # 检查是否包含地址关键词
                for kw in addr_keywords:
                    if kw in line:
                        # 优先提取冒号后的内容
                        val = extract_value_after_colon(line)
                        if not val or kw not in line.split("：", 1)[0].split(":", 1)[0] if ("：" in line or ":" in line) else True:
                            # 如果冒号前没有关键词，尝试正则提取
                            m = _re.search(r'(?:位于|在|地址|地点)[：:]?\s*([^，。；|]+)', line)
                            if m:
                                val = m.group(1).strip()
                        if val and val not in ("未识别", "无", ""):
                            ci["address"] = val[:80]
                            break
                if not is_empty(ci.get("address")):
                    break

        # 提取期限/lease_term
        term_keywords = {
            "房屋租赁合同": ["租赁期限", "租期"],
            "劳动合同": ["合同期限", "劳动合同期限", "期限"],
            "买卖合同": ["交付期限", "交货期限", "履行期限"],
            "服务合同": ["服务期限", "合同期限"],
            "委托合同": ["代理期限", "委托期限", "合同期限"],
            "商业合作协议": ["合作期限", "合同期限"],
        }.get(ct, ["期限", "租期", "合同期限"])

        if is_empty(ci.get("lease_term")):
            for line in lines:
                line = clean_line(line)
                if not line:
                    continue
                for kw in term_keywords:
                    if kw in line:
                        # 优先提取冒号后的内容
                        if "：" in line or ":" in line:
                            val = extract_value_after_colon(line)
                            if val and val not in ("未识别", "无", ""):
                                ci["lease_term"] = val[:80]
                                break
                        # 尝试正则提取"X个月"、"X年"、"自...起至...止"
                        m = _re.search(r'(\d+)\s*个?月', line)
                        if m:
                            ci["lease_term"] = f"{m.group(1)}个月"
                            break
                        m = _re.search(r'(\d+)\s*年', line)
                        if m:
                            ci["lease_term"] = f"{m.group(1)}年"
                            break
                        m = _re.search(r'自\s*(.+?)\s*起.*?至\s*(.+?)(?:止|$|，|。)', line)
                        if m:
                            ci["lease_term"] = f"{m.group(1).strip()}至{m.group(2).strip()}"
                            break
                if not is_empty(ci.get("lease_term")):
                    break

        result["contract_info"] = ci
        return result

    @staticmethod
    def _extract_clause_text(lines, start_idx):
        for j in range(start_idx + 1, min(start_idx + 8, len(lines))):
            l = lines[j].strip()
            if l.startswith("|"):
                continue
            if "条款原文" in l or "原文" in l:
                text = l.split("：", 1)[-1].split(":", 1)[-1].strip()
                if text and not text.startswith("|"):
                    return text[:200]
        result = lines[start_idx].strip()
        if result.startswith("|"):
            parts = [p.strip() for p in result.split("|") if p.strip()]
            if len(parts) >= 3:
                return parts[-1][:200]
        return result[:200]

    _EMOJI_PATTERN = None

    @classmethod
    def _normalize_risk_name(cls, raw_name: str) -> str:
        """标准化风险名称：去除 emoji、风险等级标记、markdown 符号"""
        import re as _re
        if not raw_name:
            return ""
        name = raw_name.strip()
        # 去除 emoji
        name = _re.sub(r'[\U0001F300-\U0001F9FF\U00002600-\U000027BF\U0001F600-\U0001F64F\U0001F680-\U0001F6FF]', '', name)
        # 去除风险等级标记
        name = _re.sub(r'[（(]\s*(极高风险|高风险|中风险|低风险)\s*[）)]', '', name)
        # 去除 markdown 符号
        name = _re.sub(r'^[#*\-•|]+', '', name)
        name = _re.sub(r'[|]+$', '', name)
        # 去除前后标点
        name = name.strip('：:： \t\n-|*')
        # 去除"风险"后缀以外的"各-3"等内部标记
        name = _re.sub(r'各\s*-\s*\d+', '', name)
        name = name.strip()
        return name

    @staticmethod
    def _is_invalid_risk_name(name: str) -> bool:
        """检查风险名称是否无效：包含内部标记、过短、纯符号"""
        import re as _re
        if not name or len(name) < 2:
            return True
        # 纯 emoji 或纯符号
        cleaned = _re.sub(r'[\U0001F300-\U0001F9FF\U00002600-\U000027BF\U0001F600-\U0001F64F\U0001F680-\U0001F6FF\s\d\W]', '', name)
        if not cleaned:
            return True
        # 包含内部规则泄露关键词
        internal_keywords = [
            "升级条件", "最易产生纠纷", "各-3", "编号跳号", "信息空白",
            "模板", "评分规则", "fallback", "parser", "扣分", "评分",
            "综合风险", "风险名称", "风险等级", "初始分", "基础分",
        ]
        for kw in internal_keywords:
            if kw in name:
                return True
        return False

    def _markdown_to_json(self, md: str, contract_text: str = "") -> dict:
        from datetime import datetime, timezone, timedelta
        import re as _re

        now = datetime.now(timezone(timedelta(hours=8))).isoformat()

        # P2 修改：图片模式下 contract_text 为空时，使用 Markdown 报告文本作为风险分析源
        # 合并 contract_text 和 md 作为分析文本，保证风险提取不因 contract_text 空而失效
        analysis_text = (contract_text or "").strip()
        if not analysis_text and md:
            analysis_text = md
        text_lower = analysis_text.lower()

        # 判断合同类型
        def detect_contract_type():
            if any(k in text_lower for k in ["劳动", "聘用", "雇佣", "用人单位", "员工", "工资", "社会保险", "试用期", "工作岗位"]):
                return "劳动合同"
            if any(k in text_lower for k in ["出租", "承租", "房屋", "租金", "押金", "租赁", "房东"]):
                return "房屋租赁合同"
            if any(k in text_lower for k in ["买卖", "购销", "采购", "销售", "买方", "卖方", "标的物", "货款"]):
                return "买卖合同"
            if any(k in text_lower for k in ["服务", "咨询", "设计", "开发", "服务费", "服务期限"]):
                return "服务合同"
            if any(k in text_lower for k in ["委托", "代理", "授权", "委托人", "受托人", "代理事项"]):
                return "委托合同"
            if any(k in text_lower for k in ["合作", "合伙", "联营", "战略合作", "合作方", "利润分配"]):
                return "商业合作协议"
            return "其他合同"

        contract_type = detect_contract_type()

        # 根据合同类型确定字段提取规则
        type_config = {
            "房屋租赁合同": {
                "party_a_kw": ["出租方", "甲方"],
                "party_b_kw": ["承租方", "乙方"],
                "amount_kw": ["租金", "月租"],
                "term_kw": ["租赁期限", "租期"],
                "deposit_kw": ["押金"],
                "addr_kw": ["位于", "地址", "房屋"],
            },
            "劳动合同": {
                "party_a_kw": ["用人单位", "甲方"],
                "party_b_kw": ["员工", "乙方", "劳动者"],
                "amount_kw": ["工资", "月薪", "报酬", "薪酬"],
                "term_kw": ["合同期限", "劳动合同期限", "期限"],
                "deposit_kw": ["保证金", "押金"],
                "addr_kw": ["工作地点", "工作地址", "地址"],
            },
            "买卖合同": {
                "party_a_kw": ["卖方", "甲方", "出卖人"],
                "party_b_kw": ["买方", "乙方", "买受人"],
                "amount_kw": ["货款", "价款", "金额", "总价"],
                "term_kw": ["交付期限", "交货期限", "履行期限"],
                "deposit_kw": ["定金"],
                "addr_kw": ["交货地点", "交付地点", "地址"],
            },
            "服务合同": {
                "party_a_kw": ["委托方", "甲方"],
                "party_b_kw": ["受托方", "乙方", "服务方"],
                "amount_kw": ["服务费", "费用", "报酬"],
                "term_kw": ["服务期限", "合同期限"],
                "deposit_kw": ["保证金"],
                "addr_kw": ["服务地点", "地址"],
            },
            "委托合同": {
                "party_a_kw": ["委托人", "甲方"],
                "party_b_kw": ["受托人", "乙方", "代理人"],
                "amount_kw": ["代理费", "报酬", "费用"],
                "term_kw": ["代理期限", "委托期限", "合同期限"],
                "deposit_kw": ["保证金"],
                "addr_kw": ["代理地点", "地址"],
            },
            "商业合作协议": {
                "party_a_kw": ["甲方", "合作方A"],
                "party_b_kw": ["乙方", "合作方B"],
                "amount_kw": ["合作金额", "投资金额", "费用"],
                "term_kw": ["合作期限", "合同期限"],
                "deposit_kw": ["保证金"],
                "addr_kw": ["合作地点", "地址"],
            },
            "其他合同": {
                "party_a_kw": ["甲方"],
                "party_b_kw": ["乙方"],
                "amount_kw": ["金额", "费用", "价款"],
                "term_kw": ["合同期限", "期限"],
                "deposit_kw": ["保证金", "押金"],
                "addr_kw": ["地址", "地点"],
            },
        }
        cfg = type_config.get(contract_type, type_config["其他合同"])

        lessor = ""
        lessee = ""
        address = ""
        rent_amount = ""
        lease_term = ""
        deposit = ""

        # P2 修改：字段提取也使用 analysis_text（图片模式下从 md 提取）
        src_lines = analysis_text.split("\n")
        for sl in src_lines:
            sl = sl.strip()
            if not sl:
                continue
            if not lessor:
                for kw in cfg["party_a_kw"]:
                    if kw in sl and ("：" in sl or ":" in sl):
                        # 如果同一行包含乙方，先按乙方分割，避免污染
                        b_kw_found = None
                        for bkw in cfg["party_b_kw"]:
                            if bkw in sl:
                                b_kw_found = bkw
                                break
                        if b_kw_found:
                            part = sl.split(b_kw_found, 1)[0]
                            lessor = part.split("：", 1)[-1].split(":", 1)[-1].strip()[:50]
                        else:
                            lessor = sl.split("：", 1)[-1].split(":", 1)[-1].strip()[:50]
                        break
            if not lessee:
                for kw in cfg["party_b_kw"]:
                    if kw in sl and ("：" in sl or ":" in sl):
                        # 如果同一行也包含甲方，先按甲方分割，再从剩余部分提取乙方
                        a_kw_found = None
                        for akw in cfg["party_a_kw"]:
                            if akw in sl:
                                a_kw_found = akw
                                break
                        if a_kw_found:
                            part = sl.split(a_kw_found, 1)[-1]
                            # 从甲方之后的部分找乙方，精确提取乙方后面的值
                            for bkw2 in cfg["party_b_kw"]:
                                if bkw2 in part:
                                    b_part = part.split(bkw2, 1)[-1]
                                    lessee = b_part.split("：", 1)[-1].split(":", 1)[-1].strip()[:50]
                                    break
                            if not lessee:
                                lessee = sl.split("：", 1)[-1].split(":", 1)[-1].strip()[:50]
                        else:
                            lessee = sl.split("：", 1)[-1].split(":", 1)[-1].strip()[:50]
                        break
            if not address:
                for kw in cfg["addr_kw"]:
                    if kw in sl:
                        m = _re.search(r'(?:位于|在|是|为|地点|地址)([^，。；]+)', sl)
                        if m:
                            address = m.group(1).strip()[:80]
                        break
            if not rent_amount:
                for kw in cfg["amount_kw"]:
                    if kw in sl:
                        m = _re.search(r'(\d+[,\d]*\s*元)', sl)
                        if m:
                            rent_amount = f"{m.group(1).strip()}"
                        break
            if not lease_term:
                for kw in cfg["term_kw"]:
                    if kw in sl:
                        m = _re.search(r'(\d+)\s*个?月', sl)
                        if m:
                            lease_term = f"{m.group(1)}个月"
                        m2 = _re.search(r'自(.+?)起.*?至(.+?)(?:止|$)', sl)
                        if m2:
                            lease_term = f"{m2.group(1).strip()}至{m2.group(2).strip()}"
                        m3 = _re.search(r'(\d+)\s*年', sl)
                        if m3 and not lease_term:
                            lease_term = f"{m3.group(1)}年"
                        break
            if not deposit:
                for kw in cfg["deposit_kw"]:
                    if kw in sl:
                        # 优先匹配押金关键词后面的金额
                        m = _re.search(kw + r'.*?([\d,]+\s*元)', sl)
                        if m:
                            deposit = m.group(1).strip()
                        else:
                            # fallback：匹配行中的第一个金额
                            m2 = _re.search(r'([\d,]+\s*元)', sl)
                            if m2:
                                deposit = m2.group(1).strip()
                        break

        parties = ""
        if lessor and lessee:
            parties = f"{cfg['party_a_kw'][0]}：{lessor}；{cfg['party_b_kw'][0]}：{lessee}"
        elif lessor or lessee:
            parties = f"{lessor or lessee}"

        lines = md.split("\n")
        risk_level = "未评估"
        sign_suggestion = "未评估"

        deductions = []
        risks = []
        suggestions = []
        actions = []
        _risk_seen = set()

        # 通用风险提取：从 Markdown 中扫描风险名称和等级
        i = 0
        while i < len(lines):
            line = lines[i].strip()

            if "合同类型" in line:
                for part in line.split("|"):
                    part = part.strip()
                    if part.startswith("- 合同类型") or "合同类型" in part:
                        ct = part.split("：", 1)[-1].split(":", 1)[-1].strip()
                        if ct and ct != "未识别":
                            contract_type = ct.replace("🏠", "").replace("💼", "").strip()

            if "综合风险评分" in line and ("分" in line or line.startswith("#")):
                for tag in ["极高风险", "高风险", "中风险", "低风险"]:
                    if tag in line and risk_level == "未评估":
                        risk_level = tag
                        break

            # 从 Markdown 表格或列表中提取风险项
            if ("风险" in line or "🔴" in line or "🟡" in line or "🟢" in line) and len(line) < 200:
                # 跳过评分行和表头行
                if "综合风险评分" in line or "风险等级" in line or "风险名称" in line or "评分" in line:
                    i += 1
                    continue

                lv = None
                if "极高风险" in line or "🔴" in line:
                    lv = "高风险"
                elif "高风险" in line:
                    lv = "高风险"
                elif "中风险" in line or "🟡" in line:
                    lv = "中风险"
                elif "低风险" in line or "🟢" in line:
                    lv = "低风险"

                if lv:
                    # 尝试提取风险名称
                    raw_name = ""
                    # 匹配 | 名称 | 等级 | ... 格式
                    if "|" in line:
                        parts = [p.strip() for p in line.split("|") if p.strip()]
                        for p in parts:
                            if p in ("风险名称", "风险等级", "等级", "扣分", "", "-") or p.startswith("-") or _re.match(r'^\d+$', p) or "评分" in p:
                                continue
                            if "风险" in p or "押金" in p or "违约" in p or "解除" in p or "维修" in p or "退租" in p or "续租" in p or "试用期" in p or "社保" in p or "岗位" in p or "违约金" in p or "调岗" in p or "仲裁" in p:
                                raw_name = p
                                break
                    if not raw_name:
                        # 尝试匹配列表项
                        m = _re.search(r'[-*•]\s*([^：:]+?)(?:[：:]|\s)', line)
                        if m:
                            raw_name = m.group(1).strip()

                    # 标准化风险名称
                    name = self._normalize_risk_name(raw_name) if raw_name else ""

                    # 相似名称去重：如果已存在以当前名称开头的风险，跳过
                    is_duplicate = False
                    if name:
                        for seen in _risk_seen:
                            if name in seen or seen in name:
                                is_duplicate = True
                                break

                    # 过滤无效名称和去重
                    if name and not self._is_invalid_risk_name(name) and not is_duplicate and name not in _risk_seen and len(name) < 50:
                        _risk_seen.add(name)
                        score = -15 if lv == "高风险" else (-8 if lv == "中风险" else -3)
                        clause = self._extract_clause_text(lines, i)
                        deductions.append({"risk_name": name, "risk_level": lv, "score": score, "is_special": False})
                        risks.append({
                            "id": len(risks) + 1,
                            "name": name,
                            "level": lv,
                            "clause_text": clause or "详见原始合同文本",
                            "analysis": f"{name}需要关注，建议核对合同原文并评估影响。",
                            "score_deduction": abs(score),
                        })
                        suggestions.append({
                            "risk_name": name,
                            "original_text": clause or "详见原始合同文本",
                            "suggested_text": f"建议明确{name}的具体条件和标准，确保双方权责对等。",
                        })
                        actions.append({"priority": len(actions) + 1, "action": f"确认{name}", "detail": f"核对{name}条款，要求明确具体标准和条件"})

            i += 1

        # 如果从 Markdown 中未提取到任何风险，尝试从合同文本中识别常见风险
        if not risks:
            if contract_type == "房屋租赁合同":
                # 维修责任：一切/全部/所有 + 维修/损坏/维护
                if ("一切" in text_lower or "全部" in text_lower or "所有" in text_lower) and ("维修" in text_lower or "损坏" in text_lower or "维护" in text_lower):
                    key = "维修责任风险"
                    _risk_seen.add(key)
                    deductions.append({"risk_name": key, "risk_level": "高风险", "score": -15, "is_special": False})
                    risks.append({"id": 1, "name": key, "level": "高风险", "clause_text": "房屋内一切设施设备的维修维护费用均由乙方承担", "analysis": "将全部维修责任转嫁给承租方，包括自然老化和房屋质量问题，不合理。", "score_deduction": 15})
                    suggestions.append({"risk_name": key, "original_text": "房屋内一切设施设备的维修维护费用均由乙方承担", "suggested_text": "因承租方使用不当造成的损坏由承租方承担；自然损耗、设备老化及房屋质量问题由出租方负责。"})
                    actions.append({"priority": 1, "action": "修改维修责任条款", "detail": "明确区分自然损耗与人为损坏的责任主体"})
                # 提前退租违约金：剩余全部/支付全部 + 租金/违约金
                if ("剩余全部" in text_lower or "支付全部" in text_lower or "全部租金" in text_lower) and ("租金" in text_lower or "违约金" in text_lower):
                    key = "提前退租风险"
                    _risk_seen.add(key)
                    deductions.append({"risk_name": key, "risk_level": "高风险", "score": -15, "is_special": False})
                    risks.append({"id": len(risks)+1, "name": key, "level": "高风险", "clause_text": "提前退租需支付剩余全部租金作为违约金", "analysis": "该违约金标准过高，且未提供任何合法提前解约途径，不合理地限制了退租自由。", "score_deduction": 15})
                    suggestions.append({"risk_name": key, "original_text": "提前退租需支付剩余全部租金作为违约金", "suggested_text": "提前30日书面通知可协商解约，违约金不超过1个月租金。找到下任租客可免除违约金。"})
                    actions.append({"priority": len(actions)+1, "action": "协商提前退租违约金", "detail": "要求调整为不超过1个月租金"})
                # 单方解除权：随时/单方/自行 + 解除/进入
                if ("随时" in text_lower or "单方" in text_lower or "自行" in text_lower) and ("解除" in text_lower or "进入" in text_lower or "收回" in text_lower):
                    key = "单方解除权风险"
                    _risk_seen.add(key)
                    deductions.append({"risk_name": key, "risk_level": "高风险", "score": -15, "is_special": False})
                    risks.append({"id": len(risks)+1, "name": key, "level": "高风险", "clause_text": "甲方有权随时解除合同或进入房屋", "analysis": "出租方享有随时单方解除合同或进入房屋的权利，无需提前通知或承担违约责任，严重破坏双方权责平衡。", "score_deduction": 15})
                    suggestions.append({"risk_name": key, "original_text": "甲方有权随时解除合同或进入房屋", "suggested_text": "任何一方如需解除合同，应提前30日书面通知对方。出租方进入房屋需提前24小时通知。"})
                    actions.append({"priority": len(actions)+1, "action": "删除单方解除条款", "detail": "要求删除出租方随时解除合同的条款"})
                # 押金返还：押金 + 未明确返还条件
                if "押金" in text_lower:
                    has_return_clause = any(k in text_lower for k in ["返还", "退还", "无息", "个工作日"])
                    if not has_return_clause:
                        key = "押金返还风险"
                        _risk_seen.add(key)
                        deductions.append({"risk_name": key, "risk_level": "中风险", "score": -8, "is_special": False})
                        risks.append({"id": len(risks)+1, "name": key, "level": "中风险", "clause_text": "押金条款", "analysis": "押金条款可能存在返还时间、标准或判断主体不明确的问题，退租时容易产生争议。", "score_deduction": 8})
                        suggestions.append({"risk_name": key, "original_text": "押金条款", "suggested_text": "出租方应在退租验收完成后7个工作日内，将剩余押金全额无息退还承租方。"})
                        actions.append({"priority": len(actions)+1, "action": "明确押金返还条件", "detail": "约定返还时间和扣除标准"})
                # 续租规则：未约定优先续租权
                if "续租" in text_lower or ("期满" in text_lower and "续" in text_lower):
                    has_priority = "优先" in text_lower and "续租" in text_lower
                    if not has_priority:
                        key = "续租规则风险"
                        _risk_seen.add(key)
                        deductions.append({"risk_name": key, "risk_level": "中风险", "score": -8, "is_special": False})
                        risks.append({"id": len(risks)+1, "name": key, "level": "中风险", "clause_text": "续租条款", "analysis": "未约定承租方优先续租权，出租方可任意拒绝续租或大幅涨租。", "score_deduction": 8})
                        suggestions.append({"risk_name": key, "original_text": "续租条款", "suggested_text": "租赁期满，承租方在同等条件下享有优先承租权。若出租方不再出租，应提前30日通知。"})
                        actions.append({"priority": len(actions)+1, "action": "补充优先续租条款", "detail": "要求添加同等条件下优先承租权"})
                # 违约责任不对等
                if "违约" in text_lower and ("承租方" in text_lower or "乙方" in text_lower):
                    has_mismatch = any(k in text_lower for k in ["全部剩余", "支付全部", "30%", "20%", "双倍"])
                    if has_mismatch:
                        key = "违约责任失衡风险"
                        _risk_seen.add(key)
                        deductions.append({"risk_name": key, "risk_level": "高风险", "score": -15, "is_special": False})
                        risks.append({"id": len(risks)+1, "name": key, "level": "高风险", "clause_text": "承租方违约需承担过重责任", "analysis": "承租方违约需承担过重责任，而出租方违约责任缺失或极轻，双方权责严重不对等。", "score_deduction": 15})
                        suggestions.append({"risk_name": key, "original_text": "承租方违约需承担过重责任", "suggested_text": "双方违约责任对等，违约金不超过1个月租金。"})
                        actions.append({"priority": len(actions)+1, "action": "平衡违约责任", "detail": "要求双方违约金对等"})

            elif contract_type == "劳动合同":
                if "试用期" in text_lower and ("6" in contract_text or "六" in contract_text):
                    key = "试用期超长风险"
                    _risk_seen.add(key)
                    deductions.append({"risk_name": key, "risk_level": "高风险", "score": -20, "is_special": False})
                    risks.append({"id": 1, "name": key, "level": "高风险", "clause_text": "试用期为6个月", "analysis": "3年期合同试用期最长6个月，但试用期内必须缴纳社保。如不缴社保属于违法。", "score_deduction": 20})
                    suggestions.append({"risk_name": key, "original_text": "试用期为6个月", "suggested_text": "试用期为6个月，自入职之日起公司依法为员工缴纳社会保险和住房公积金。"})
                    actions.append({"priority": 1, "action": "补充试用期社保条款", "detail": "要求明确试用期内依法缴纳社保和公积金"})
                if "违约金" in text_lower and ("离职" in text_lower or "辞职" in text_lower):
                    key = "违约金风险"
                    _risk_seen.add(key)
                    deductions.append({"risk_name": key, "risk_level": "高风险", "score": -18, "is_special": False})
                    risks.append({"id": len(risks)+1, "name": key, "level": "高风险", "clause_text": "员工在合同期内提出离职，需向公司支付剩余合同期工资总额30%的违约金", "analysis": "《劳动合同法》明确规定，除专项培训和竞业限制外，用人单位不得与劳动者约定由劳动者承担违约金。", "score_deduction": 18})
                    suggestions.append({"risk_name": key, "original_text": "员工在合同期内提出离职，需向公司支付剩余合同期工资总额30%的违约金", "suggested_text": "员工提前30日书面通知公司，可以解除劳动合同。双方不另行约定违约金条款。"})
                    actions.append({"priority": len(actions)+1, "action": "删除违法违约金条款", "detail": "员工离职违约金条款违反《劳动合同法》，必须删除"})
                if "岗位" in text_lower and ("调整" in text_lower or "调动" in text_lower):
                    key = "岗位调整风险"
                    _risk_seen.add(key)
                    deductions.append({"risk_name": key, "risk_level": "中风险", "score": -10, "is_special": False})
                    risks.append({"id": len(risks)+1, "name": key, "level": "中风险", "clause_text": "公司有权根据经营需要调整员工的工作岗位和工作地点", "analysis": "该条款赋予公司单方面无条件调岗的权利，未约定调岗的合理范围和协商程序。", "score_deduction": 10})
                    suggestions.append({"risk_name": key, "original_text": "公司有权根据经营需要调整员工的工作岗位和工作地点", "suggested_text": "公司因经营需要调整员工岗位的，应与员工协商一致，并以书面形式确认。调岗不得降低员工薪酬待遇。"})
                    actions.append({"priority": len(actions)+1, "action": "限制单方面调岗权", "detail": "要求调岗需协商一致，不得降薪或跨城市调动"})
                if "社保" in text_lower and ("转正" in text_lower or "试用" in text_lower):
                    key = "社保公积金风险"
                    _risk_seen.add(key)
                    deductions.append({"risk_name": key, "risk_level": "高风险", "score": -15, "is_special": False})
                    risks.append({"id": len(risks)+1, "name": key, "level": "高风险", "clause_text": "甲方自乙方转正之日起为乙方缴纳社会保险和住房公积金", "analysis": "用人单位应当自用工之日起30日内为职工办理社保登记，试用期也必须缴纳社保公积金。", "score_deduction": 15})
                    suggestions.append({"risk_name": key, "original_text": "甲方自乙方转正之日起为乙方缴纳社会保险和住房公积金", "suggested_text": "甲方自乙方入职之日起依法为乙方缴纳社会保险和住房公积金。"})
                    actions.append({"priority": len(actions)+1, "action": "要求入职即缴社保", "detail": "试用期也必须缴纳社保和公积金"})

        # 评分计算：永远按风险扣分动态计算，禁止使用固定分数
        score_sum = sum(d.get("score", 0) for d in deductions)
        final_score = max(0, 100 + score_sum)

        if final_score >= 80:
            risk_level = risk_level if risk_level != "未评估" else "低风险"
            sign_suggestion = "暂未发现明显风险，建议结合实际情况确认"
        elif final_score >= 60:
            risk_level = risk_level if risk_level != "未评估" else "中风险"
            sign_suggestion = "建议确认部分条款后签署"
        elif final_score >= 40:
            risk_level = risk_level if risk_level != "未评估" else "高风险"
            sign_suggestion = "建议修改关键条款后再签"
        else:
            risk_level = risk_level if risk_level != "未评估" else "极高风险"
            sign_suggestion = "不建议直接签署"

        # 生成 summary
        summary = ""
        summary_parts = []
        if contract_type == "房屋租赁合同":
            summary_parts = [f"{address or '未识别地址'}，{rent_amount or '租金未识别'}，{lease_term or '租期未识别'}"]
        elif contract_type == "劳动合同":
            summary_parts = [f"{lessor or '用人单位未识别'}聘用{lessee or '员工未识别'}，{rent_amount or '薪酬未识别'}，{lease_term or '合同期限未识别'}"]
        elif contract_type == "买卖合同":
            summary_parts = [f"{lessor or '卖方未识别'}向{lessee or '买方未识别'}出售标的，{rent_amount or '货款未识别'}"]
        elif contract_type == "商业合作协议":
            summary_parts = [f"{lessor or '甲方未识别'}与{lessee or '乙方未识别'}合作，{rent_amount or '金额未识别'}"]
        else:
            summary_parts = [f"{contract_type}，{lessor or '甲方未识别'}与{lessee or '乙方未识别'}"]
        summary = "；".join(summary_parts)[:100]

        # 生成 talk_scripts（仅对有效风险名称生成）
        talk_scripts = []
        for risk in risks:
            rname = risk["name"]
            if risk["level"] in ("高风险", "中风险") and rname and not self._is_invalid_risk_name(rname):
                talk_scripts.append({
                    "scenario": f"协商{rname}条款",
                    "risk_name": rname,
                    "mild_version": f"关于{rname}这块，我想和您确认一下。按照市场通行做法，我们希望能够调整得更公平一些，这样双方也都放心，避免后续出现不必要的纠纷。",
                    "firm_version": f"{rname}的条款需要修改，这是基本的公平原则和法律要求。我建议按照规范文本进行调整，这样对双方都有保障，也是行业通行做法。",
                })
        if not talk_scripts:
            if risks:
                talk_scripts = [{
                    "scenario": "AI未能完整识别该风险条款",
                    "risk_name": "识别异常",
                    "mild_version": "AI未能完整识别该风险条款，请重新上传清晰合同。",
                    "firm_version": "AI未能完整识别该风险条款，请重新上传清晰合同。",
                }]
            else:
                talk_scripts = [{
                    "scenario": "通用条款沟通",
                    "risk_name": "合同协商",
                    "mild_version": "这份合同我已经仔细看过了，整体思路没问题，但有几个小地方我想和您再确认一下，都是常规条款。",
                    "firm_version": "合同中的一些关键条款需要进一步明确，建议按照公平原则进行调整，以保障双方的合法权益。",
                }]

        if not actions:
            actions = [
                {"priority": 1, "action": "阅读完整报告", "detail": "请查看 raw_report 获取详细分析"},
                {"priority": 2, "action": "确认关键条款", "detail": "重点关注金额、期限、违约责任等条款"},
                {"priority": 3, "action": "签署前复核", "detail": "修改高风险条款后再签署"},
            ]

        return {
            "status": "success",
            "contract_info": {
                "contract_type": contract_type,
                "parties": parties or "未识别到相关信息",
                "lessor": lessor or "未识别到相关信息",
                "lessee": lessee or "未识别到相关信息",
                "address": address or "未识别到相关信息",
                "rent_amount": rent_amount or "未识别到相关信息",
                "lease_term": lease_term or "未识别到相关信息",
                "deposit": deposit or "未识别到相关信息",
                "summary": summary or "详见原始合同文本",
                "analysis_time": now,
            },
            "score_breakdown": {
                "initial_score": 100,
                "deductions": deductions,
                "final_score": final_score,
                "risk_level": risk_level,
                "sign_suggestion": sign_suggestion,
                "risk_summary": f"本合同为{contract_type}，共识别{len(risks)}项风险。" + ("建议优先修改高风险条款后再签署。" if any(r["level"]=="高风险" for r in risks) else "建议结合实际情况进一步确认。"),
            },
            "risk_items": risks,
            "suggestions": suggestions,
            "action_checklist": actions,
            "talk_scripts": talk_scripts,
            "meta": {
                "model": "infinisynapse-agent",
                "version": "1.0.0",
                "processing_time_ms": 0,
                "from_markdown": True,
            },
            "raw_report": md,
        }

    def _mock_invoke(self, contract_text: str) -> dict:
        time.sleep(1.5)
        now = datetime.now(timezone(timedelta(hours=8))).isoformat()

        # 根据输入文本关键词判断 mock 合同类型
        text_lower = (contract_text or "").lower()
        is_labor = any(k in text_lower for k in ["劳动", "聘用", "雇佣", "用人单位", "员工", "工资", "社会保险", "试用期", "工作岗位"])
        is_rental = any(k in text_lower for k in ["出租", "承租", "房屋", "租金", "押金", "租赁", "房东"])

        if is_labor:
            return self._mock_labor_contract(now)
        return self._mock_rental_contract(now)

    def _mock_rental_contract(self, now: str) -> dict:
        return {
            "status": "success",
            "contract_info": {
                "contract_type": "房屋租赁合同",
                "parties": "出租方：张三；承租方：李四",
                "lessor": "张三",
                "lessee": "李四",
                "address": "北京市朝阳区XX路XX号",
                "rent_amount": "月租金5000元，按季度支付",
                "lease_term": "12个月（2026.08.01 - 2027.07.31）",
                "deposit": "10000元",
                "summary": "北京市朝阳区XX路XX号，月租金5000元，押金10000元，租期12个月（2026.08.01 - 2027.07.31）",
                "analysis_time": now,
            },
            "score_breakdown": {
                "initial_score": 100,
                "deductions": [
                    {"risk_name": "维修责任风险", "risk_level": "高风险", "score": -15, "is_special": False},
                    {"risk_name": "押金返还风险", "risk_level": "中风险", "score": -8, "is_special": False},
                    {"risk_name": "提前退租风险", "risk_level": "中风险", "score": -8, "is_special": False},
                ],
                "final_score": 69,
                "risk_level": "中风险",
                "sign_suggestion": "建议确认部分条款后签署",
                "risk_summary": "本合同主要风险集中在维修责任全部由承租方承担，存在明显权责失衡。押金返还条件和提前退租违约金也偏袒出租方。建议优先修改相关条款后再签署。",
            },
            "risk_items": [
                {
                    "id": 1,
                    "name": "维修责任风险",
                    "level": "高风险",
                    "clause_text": "房屋内一切设施损坏由承租方负责维修",
                    "analysis": "该条款将全部维修责任转嫁给承租方，包括因房屋自然老化、设备正常损耗产生的维修。这将导致您承担不应由租客承担的维修费用，如水管老化漏水、空调超出使用寿命更换等。",
                    "score_deduction": 15,
                },
                {
                    "id": 2,
                    "name": "押金返还风险",
                    "level": "中风险",
                    "clause_text": "退租时检查无误后返还押金10000元",
                    "analysis": "「检查无误」表述模糊，完全依赖出租方主观判断，未约定具体返还时间和扣除标准。可能导致退租时出租方以各种理由拖延或克扣押金。",
                    "score_deduction": 8,
                },
                {
                    "id": 3,
                    "name": "提前退租风险",
                    "level": "中风险",
                    "clause_text": "提前退租需支付剩余全部租金作为违约金",
                    "analysis": "该违约金标准过高，假设剩余6个月租期，违约金将高达30000元，且未提供任何合法提前解约途径。这不合理地限制了您的退租自由。",
                    "score_deduction": 8,
                },
            ],
            "suggestions": [
                {
                    "risk_name": "维修责任风险",
                    "original_text": "房屋内一切设施损坏由承租方负责维修",
                    "suggested_text": "因承租方使用不当造成的损坏，由承租方承担责任；因自然损耗、设备老化或房屋质量问题产生的维修，由出租方负责。",
                },
                {
                    "risk_name": "押金返还风险",
                    "original_text": "退租时检查无误后返还押金10000元",
                    "suggested_text": "出租方应在退租验收完成后7个工作日内，将剩余押金全额无息退还承租方。因承租方原因造成房屋或设施损坏的，维修费用可从押金中合理扣除，并提供相关凭证。",
                },
                {
                    "risk_name": "提前退租风险",
                    "original_text": "提前退租需支付剩余全部租金作为违约金",
                    "suggested_text": "承租方提前30日通知出租方，可以协商解除合同，违约金不超过1个月租金。如承租方能找到合适的下一任租客继续履行合同，可免除违约金。",
                },
            ],
            "action_checklist": [
                {"priority": 1, "action": "修改维修责任条款", "detail": "与房东明确区分自然损耗和人为损坏的维修责任，要求将自然损耗、设备老化的维修责任归于出租方"},
                {"priority": 2, "action": "明确押金返还条件", "detail": "要求补充押金返还的具体时间（建议7个工作日）和扣除标准，并要求提供扣款凭证"},
                {"priority": 3, "action": "协商提前退租违约金", "detail": "要求将违约金调整为不超过1个月租金，并增加找到下任租客可减免违约金的条款"},
            ],
            "talk_scripts": [
                {
                    "scenario": "维修责任全部由承租方承担",
                    "risk_name": "维修责任风险",
                    "mild_version": "关于维修责任这块，我建议分一下情况：正常使用造成的房屋老化、家电自然损坏，由出租方负责；如果是我们使用不当造成的，由我们负责。这样划分比较公平，也是很多合同的标准写法。",
                    "firm_version": "房屋的自然损耗（比如水管老化、电器超出使用寿命）是出租方的责任，这部分不应该由承租方承担。我建议在合同里明确区分「自然损耗」和「人为损坏」，这是法律规定的出租方基本义务。",
                },
                {
                    "scenario": "押金返还时间不明确",
                    "risk_name": "押金返还风险",
                    "mild_version": "为了避免退租时产生不必要的误会，建议在合同里补充一个押金返还的具体时间。比如「退租验收完成后7个工作日内返还」，这样咱们双方都清楚，也省得后续再为这事来回沟通。",
                    "firm_version": "押金返还时间是租赁合同的必备条款。我建议明确约定「退租验收完成后7个工作日内返还剩余押金」，这也是租房市场的通行做法。明确时间对双方都有保障，避免后续争议。",
                },
                {
                    "scenario": "提前退租违约金过高",
                    "risk_name": "提前退租风险",
                    "mild_version": "提前退租的条款我想确认一下。我们希望能够提前沟通解决，如果需要提前搬走，按市场惯例支付1个月租金作为违约金是比较常见的。如果到时候能找到合适的下一任租客，也希望可以减免违约金。",
                    "firm_version": "提前退租的违约金标准需要调整。要求支付剩余全部租金相当于完全没有退租途径，这不合理。我建议按1个月租金作为违约金，并约定如果我们能找到下任租客，可以免除违约金。这样对双方都更灵活。",
                },
            ],
            "meta": {
                "model": "mock-mode",
                "version": "1.0.0",
                "processing_time_ms": 1500,
                "mock": True,
            },
        }

    def _mock_labor_contract(self, now: str) -> dict:
        return {
            "status": "success",
            "contract_info": {
                "contract_type": "劳动合同",
                "parties": "用人单位：北京科技有限公司；员工：王五",
                "lessor": "北京科技有限公司",
                "lessee": "王五",
                "address": "北京市海淀区中关村大街1号",
                "rent_amount": "月薪15000元，每月15日发放",
                "lease_term": "3年（2026.08.01 - 2029.07.31），试用期6个月",
                "deposit": "未识别到相关信息",
                "summary": "北京科技有限公司聘用王五担任软件工程师，工作地点北京市海淀区中关村大街1号，月薪15000元，合同期3年，试用期6个月。",
                "analysis_time": now,
            },
            "score_breakdown": {
                "initial_score": 100,
                "deductions": [
                    {"risk_name": "试用期超长风险", "risk_level": "高风险", "score": -20, "is_special": False},
                    {"risk_name": "违约金风险", "risk_level": "高风险", "score": -18, "is_special": False},
                    {"risk_name": "岗位调整风险", "risk_level": "中风险", "score": -10, "is_special": False},
                ],
                "final_score": 52,
                "risk_level": "高风险",
                "sign_suggestion": "建议修改关键条款后再签",
                "risk_summary": "本合同试用期长达6个月且未约定社保缴纳时间，存在明显违法风险。员工离职违约金条款和单方面调岗条款也严重偏袒用人单位。建议修改后再签署。",
            },
            "risk_items": [
                {
                    "id": 1,
                    "name": "试用期超长风险",
                    "level": "高风险",
                    "clause_text": "试用期为6个月，试用期内不缴纳社会保险",
                    "analysis": "根据《劳动合同法》，3年期合同试用期最长不得超过6个月，但试用期内必须缴纳社保。该条款试用期不缴社保属于违法行为。",
                    "score_deduction": 20,
                },
                {
                    "id": 2,
                    "name": "违约金风险",
                    "level": "高风险",
                    "clause_text": "员工在合同期内提出离职，需向公司支付剩余合同期工资总额30%的违约金",
                    "analysis": "《劳动合同法》明确规定，除专项培训和竞业限制外，用人单位不得与劳动者约定由劳动者承担违约金。该条款违反法律规定，属于无效条款。",
                    "score_deduction": 18,
                },
                {
                    "id": 3,
                    "name": "岗位调整风险",
                    "level": "中风险",
                    "clause_text": "公司有权根据经营需要调整员工的工作岗位和工作地点，员工应当服从安排",
                    "analysis": "该条款赋予公司单方面无条件调岗的权利，未约定调岗的合理范围和协商程序。可能导致员工被随意调岗、降薪或安排到偏远地区工作。",
                    "score_deduction": 10,
                },
            ],
            "suggestions": [
                {
                    "risk_name": "试用期超长风险",
                    "original_text": "试用期为6个月，试用期内不缴纳社会保险",
                    "suggested_text": "试用期为6个月，自入职之日起公司依法为员工缴纳社会保险和住房公积金。",
                },
                {
                    "risk_name": "违约金风险",
                    "original_text": "员工在合同期内提出离职，需向公司支付剩余合同期工资总额30%的违约金",
                    "suggested_text": "员工提前30日书面通知公司，可以解除劳动合同。双方不另行约定违约金条款。",
                },
                {
                    "risk_name": "岗位调整风险",
                    "original_text": "公司有权根据经营需要调整员工的工作岗位和工作地点，员工应当服从安排",
                    "suggested_text": "公司因经营需要调整员工岗位的，应与员工协商一致，并以书面形式确认。调岗不得降低员工薪酬待遇，且不得安排到合同约定工作地点以外的城市。",
                },
            ],
            "action_checklist": [
                {"priority": 1, "action": "删除违法违约金条款", "detail": "员工离职违约金条款违反《劳动合同法》，必须删除"},
                {"priority": 2, "action": "补充试用期社保条款", "detail": "要求明确试用期内依法缴纳社保和公积金"},
                {"priority": 3, "action": "限制单方面调岗权", "detail": "要求调岗需协商一致，不得降薪或跨城市调动"},
            ],
            "talk_scripts": [
                {
                    "scenario": "试用期不缴纳社保",
                    "risk_name": "试用期超长风险",
                    "mild_version": "关于试用期这块，我想确认一下社保的问题。入职后公司应该会正常缴纳社保吧？毕竟这是法律规定的基本保障，试用期也应该有的。",
                    "firm_version": "试用期内必须缴纳社保和公积金，这是法律明确规定的，不是可选项。请在合同里补充「试用期内依法缴纳社保和公积金」的条款，这是对双方的基本保障。",
                },
                {
                    "scenario": "员工离职违约金过高",
                    "risk_name": "违约金风险",
                    "mild_version": "关于离职这块，合同里写的违约金条款我不是很理解。正常情况下提前一个月通知就可以离职了吧？这个30%的违约金是不是可以调整一下？",
                    "firm_version": "员工离职违约金条款违反了《劳动合同法》的规定，除了专项培训和竞业限制外，用人单位不得约定劳动者承担违约金。这个条款是无效的，建议直接删除，或者改为「提前30日书面通知即可离职」。",
                },
                {
                    "scenario": "公司可单方面调岗",
                    "risk_name": "岗位调整风险",
                    "mild_version": "关于岗位调整这块，我想确认一下。如果公司需要调整岗位，会提前沟通协商对吧？毕竟岗位和地点涉及到通勤和薪酬，希望能够双方达成一致。",
                    "firm_version": "单方面调岗条款范围过宽，建议明确调岗需双方协商一致，且不得降低薪酬待遇。如果涉及跨城市调动，应给予合理的过渡期和经济补偿。",
                },
            ],
            "meta": {
                "model": "mock-mode",
                "version": "1.0.0",
                "processing_time_ms": 1500,
                "mock": True,
            },
        }
