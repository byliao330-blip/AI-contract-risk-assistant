const uploadArea = document.getElementById('uploadArea');
const fileInput = document.getElementById('fileInput');
const selectedFile = document.getElementById('selectedFile');
const fileName = document.getElementById('fileName');
const fileSize = document.getElementById('fileSize');
const removeFile = document.getElementById('removeFile');
const analyzeBtn = document.getElementById('analyzeBtn');
const toggleText = document.getElementById('toggleText');
const toggleImage = document.getElementById('toggleImage');
const textInputWrapper = document.getElementById('textInputWrapper');
const imageInputWrapper = document.getElementById('imageInputWrapper');
const textInput = document.getElementById('textInput');
const imageUploadArea = document.getElementById('imageUploadArea');
const imageInput = document.getElementById('imageInput');
const imagePreviewList = document.getElementById('imagePreviewList');
const demoBtn = document.getElementById('demoBtn');

const uploadSection = document.getElementById('upload-section');
const loadingSection = document.getElementById('loading-section');
const errorSection = document.getElementById('error-section');
const resultSection = document.getElementById('result-section');
const loadingText = document.getElementById('loadingText');
const errorTitle = document.getElementById('errorTitle');
const errorMessage = document.getElementById('errorMessage');
const retryBtn = document.getElementById('retryBtn');
const resetBtn = document.getElementById('resetBtn');
const scoreDetailHeader = document.getElementById('scoreDetailHeader');

let currentFile = null;
let currentImages = [];
let currentScriptMode = 'mild';

const DEMO_CONTRACT = `房屋租赁合同

出租方（甲方）：王建国
承租方（乙方）：李明

一、房屋基本情况
甲方将位于北京市朝阳区建国路88号2号楼1503室的房屋出租给乙方使用。房屋建筑面积约65平方米，精装修。

二、租赁期限
租赁期限为12个月，自2026年8月1日起至2027年7月31日止。

三、租金及支付方式
月租金为人民币5500元，按季度支付。乙方应于每季度首月5日前支付当季度租金。
押金为人民币11000元，退租时经甲方检查房屋无误后返还。

四、维修责任
租赁期间，房屋内一切设施设备的维修维护费用均由乙方承担，包括但不限于水电、门窗、家电等。

五、提前退租
乙方如需提前退租，须提前30日书面通知甲方，并支付剩余全部租期的租金作为违约金。

六、甲方权利
甲方在租赁期间有权随时进入房屋进行检查，如发现乙方违约，甲方可自行处理乙方物品。
甲方有权随时解除合同，无需提前通知。

七、续租
合同期满后是否续租由甲方决定，甲方有权调整租金。

八、争议解决
本合同争议提交北京仲裁委员会仲裁，同时乙方同意亦可向人民法院起诉。

九、其他
乙方不得转租、转借房屋。乙方不得对房屋进行任何装修或改造。`;

uploadArea.addEventListener('click', () => fileInput.click());

uploadArea.addEventListener('dragover', (e) => {
    e.preventDefault();
    uploadArea.classList.add('dragover');
});

uploadArea.addEventListener('dragleave', () => {
    uploadArea.classList.remove('dragover');
});

uploadArea.addEventListener('drop', (e) => {
    e.preventDefault();
    uploadArea.classList.remove('dragover');
    if (e.dataTransfer.files.length > 0) {
        handleFile(e.dataTransfer.files[0]);
    }
});

fileInput.addEventListener('change', (e) => {
    if (e.target.files.length > 0) {
        handleFile(e.target.files[0]);
    }
});

removeFile.addEventListener('click', (e) => {
    e.stopPropagation();
    currentFile = null;
    fileInput.value = '';
    selectedFile.style.display = 'none';
    checkAnalyzeEnabled();
});

function handleFile(file) {
    const validTypes = ['.pdf', '.docx', '.txt'];
    const ext = '.' + file.name.split('.').pop().toLowerCase();
    if (!validTypes.includes(ext)) {
        showError('文件格式不支持', '请上传 PDF / Word / TXT 格式的合同文件。');
        return;
    }
    if (file.size > 10 * 1024 * 1024) {
        showError('文件过大', '文件大小不能超过 10MB。');
        return;
    }
    // 清空上一轮分析结果
    window.__currentReportData = null;
    window.__currentScripts = null;
    currentFile = file;
    fileName.textContent = file.name;
    fileSize.textContent = formatFileSize(file.size);
    selectedFile.style.display = 'flex';
    checkAnalyzeEnabled();
}

function formatFileSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
}

toggleText.addEventListener('click', () => {
    if (textInputWrapper.style.display === 'none') {
        textInputWrapper.style.display = 'block';
        toggleText.classList.add('active');
    } else {
        textInputWrapper.style.display = 'none';
        toggleText.classList.remove('active');
    }
    checkAnalyzeEnabled();
});

toggleImage.addEventListener('click', () => {
    if (imageInputWrapper.style.display === 'none') {
        imageInputWrapper.style.display = 'block';
        toggleImage.classList.add('active');
    } else {
        imageInputWrapper.style.display = 'none';
        toggleImage.classList.remove('active');
    }
    checkAnalyzeEnabled();
});

imageUploadArea.addEventListener('click', () => imageInput.click());

imageUploadArea.addEventListener('dragover', (e) => {
    e.preventDefault();
    imageUploadArea.classList.add('dragover');
});

imageUploadArea.addEventListener('dragleave', () => {
    imageUploadArea.classList.remove('dragover');
});

imageUploadArea.addEventListener('drop', (e) => {
    e.preventDefault();
    imageUploadArea.classList.remove('dragover');
    if (e.dataTransfer.files.length > 0) {
        handleImages(e.dataTransfer.files);
    }
});

imageInput.addEventListener('change', (e) => {
    if (e.target.files.length > 0) {
        handleImages(e.target.files);
    }
});

function handleImages(files) {
    // 清空上一轮分析结果
    window.__currentReportData = null;
    window.__currentScripts = null;
    for (let file of files) {
        if (!file.type.startsWith('image/')) continue;
        if (file.size > 10 * 1024 * 1024) {
            showError('图片过大', '单张图片不能超过 10MB。');
            return;
        }
        currentImages.push(file);
        renderImagePreviews();
    }
    checkAnalyzeEnabled();
}

function renderImagePreviews() {
    imagePreviewList.innerHTML = currentImages.map((img, idx) => `
        <div class="image-preview-item">
            <img src="${URL.createObjectURL(img)}" alt="合同图片${idx + 1}">
            <button class="remove-img" onclick="removeImage(${idx})">×</button>
        </div>
    `).join('');
}

window.removeImage = function(idx) {
    currentImages.splice(idx, 1);
    renderImagePreviews();
    checkAnalyzeEnabled();
};

textInput.addEventListener('input', checkAnalyzeEnabled);

function checkAnalyzeEnabled() {
    const hasFile = currentFile !== null;
    const hasText = textInput.value.trim().length >= 10;
    const hasImages = currentImages.length > 0;
    analyzeBtn.disabled = !(hasFile || hasText || hasImages);
}

demoBtn.addEventListener('click', () => {
    textInput.value = DEMO_CONTRACT;
    textInputWrapper.style.display = 'block';
    toggleText.classList.add('active');
    currentFile = null;
    selectedFile.style.display = 'none';
    currentImages = [];
    renderImagePreviews();
    imageInputWrapper.style.display = 'none';
    toggleImage.classList.remove('active');
    checkAnalyzeEnabled();
    textInput.scrollIntoView({ behavior: 'smooth', block: 'center' });
});

analyzeBtn.addEventListener('click', startAnalysis);
retryBtn.addEventListener('click', resetToUpload);
resetBtn.addEventListener('click', resetToUpload);

scoreDetailHeader.addEventListener('click', () => {
    document.getElementById('scoreDetailCard').classList.toggle('active');
    const icon = scoreDetailHeader.querySelector('.toggle-icon');
    icon.textContent = document.getElementById('scoreDetailCard').classList.contains('active') ? '▾' : '▸';
});

async function startAnalysis() {
    uploadSection.style.display = 'none';
    errorSection.style.display = 'none';
    resultSection.style.display = 'none';
    loadingSection.style.display = 'block';

    // 清空上一轮分析结果状态
    window.__currentReportData = null;
    window.__currentScripts = null;
    currentScriptMode = 'mild';

    const steps = [
        '正在读取合同内容...',
        '正在识别关键条款...',
        '正在评估合同风险...',
        '正在生成风险报告与修改建议...'
    ];
    let stepIndex = 0;
    loadingText.textContent = steps[0];
    const stepInterval = setInterval(() => {
        stepIndex++;
        if (stepIndex < steps.length) {
            loadingText.textContent = steps[stepIndex];
        }
    }, 4000);

    try {
        const formData = new FormData();
        if (currentFile) {
            formData.append('file', currentFile);
        } else if (currentImages.length > 0) {
            for (let img of currentImages) {
                formData.append('images', img);
            }
        } else {
            formData.append('text', textInput.value.trim());
        }

        const response = await fetch('/api/analyze', {
            method: 'POST',
            body: formData,
        });

        clearInterval(stepInterval);

        if (!response.ok) {
            const errData = await response.json().catch(() => ({}));
            const msg = errData.detail?.error || errData.detail || '未知错误';
            throw new Error(msg);
        }

        const data = await response.json();
        showResult(data);
    } catch (err) {
        clearInterval(stepInterval);
        showError('分析失败', err.message || '请稍后重试。');
    }
}

function showError(title, message) {
    loadingSection.style.display = 'none';
    resultSection.style.display = 'none';
    uploadSection.style.display = 'none';
    errorSection.style.display = 'block';
    errorTitle.textContent = title;
    errorMessage.textContent = message;
}

function resetToUpload() {
    loadingSection.style.display = 'none';
    errorSection.style.display = 'none';
    resultSection.style.display = 'none';
    uploadSection.style.display = 'block';

    // 清空所有输入和分析状态
    currentFile = null;
    currentImages = [];
    currentScriptMode = 'mild';
    textInput.value = '';
    fileName.textContent = '';
    fileSize.textContent = '';
    selectedFile.style.display = 'none';
    imagePreviewList.innerHTML = '';
    window.__currentReportData = null;
    window.__currentScripts = null;
    checkAnalyzeEnabled();
}

const INVALID_FIELD_VALUES = new Set(['', '未识别到相关信息', '未识别', '无', '全部未填写', '未填写', '-', '/', '—', '暂未识别']);
const INVALID_FIELD_SUBSTRINGS = ['⚠️', '全部未填写', '未识别', '- 出租方', '- 承租方', '/租金/期限', '身份证：', '身份证:', '(以下简称'];
const INVALID_FIELD_PATTERNS = [
    /^[\s\-/：:、|]+$/,
    /^\d+[\.、]?\s*$/,
    /^[_\s]{2,}$/,
    /_{3,}/,
];
function isValidField(v) {
    if (v === null || v === undefined) return false;
    const val = String(v).trim();
    if (INVALID_FIELD_VALUES.has(val)) return false;
    if (val.length < 2) return false;
    for (const sub of INVALID_FIELD_SUBSTRINGS) {
        if (val.includes(sub)) return false;
    }
    for (const pattern of INVALID_FIELD_PATTERNS) {
        if (pattern.test(val)) return false;
    }
    return true;
}
function escapeHtml(s) {
    return String(s)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}
const UNRECOGNIZED_TEXT = '暂未识别';
const ALL_INVALID_TEXT = '暂未识别到有效信息';
const IMAGE_HINT_TEXT = '图片合同信息提取受图片质量影响，建议上传更清晰图片或使用文本输入。';

const CONTRACT_TYPE_LABELS = {
    '房屋租赁合同': { partyLabels: ['出租方', '承租方'], subjectLabels: ['房屋地址', '租金', '租赁期限', '押金'] },
    '劳动合同': { partyLabels: ['用人单位', '员工'], subjectLabels: ['工作地点', '薪酬', '合同期限', '社保公积金'] },
    '买卖合同': { partyLabels: ['卖方', '买方'], subjectLabels: ['标的物地址', '货款', '交付期限', '定金'] },
    '服务合同': { partyLabels: ['委托方', '受托方'], subjectLabels: ['服务地点', '服务费', '服务期限', '保证金'] },
    '委托合同': { partyLabels: ['委托人', '受托人'], subjectLabels: ['代理地点', '代理费', '代理期限', '保证金'] },
    '商业合作协议': { partyLabels: ['合作方A', '合作方B'], subjectLabels: ['合作地点', '合作金额', '合作期限', '保证金'] },
    '其他合同': { partyLabels: ['甲方', '乙方'], subjectLabels: ['合同地址', '金额', '合同期限', '保证金'] },
};

function isInvalidResult(data) {
    // Phase 9.2：只在3种真正异常时判失败，不再因字段缺失判异常
    // OCR 合同天然可能存在部分字段缺失，字段缺失不是分析失败

    // 异常1：result 为空
    if (!data || typeof data !== 'object') {
        return true;
    }

    const ci = data.contract_info || {};
    const sb = data.score_breakdown || {};
    const risks = data.risk_items;
    const summary = ci.summary || '';
    const riskSummary = sb.risk_summary || sb.riskSummary || '';

    // 异常2：没有 contract_type（完全不识别）
    if (!ci.contract_type || ci.contract_type === '未识别到相关信息' || ci.contract_type === '未识别') {
        return true;
    }

    // 异常3：没有风险分析，同时没有 summary（完全无内容）
    if ((!risks || !Array.isArray(risks) || risks.length === 0) && !summary && !riskSummary) {
        return true;
    }

    // risk_items 不是数组（结构异常）
    if (risks !== undefined && !Array.isArray(risks)) {
        return true;
    }

    // 检测模板化结果：风险名称包含内部标记关键词
    // 注意：不再用 \W 正则判断，因为 \W 会匹配中文字符导致"押金返还"等正常中文名被误判
    if (Array.isArray(risks) && risks.length > 0) {
        const internalKws = ['升级条件', '最易产生纠纷', '各-3', '编号跳号', '信息空白', '模板', '评分规则', 'fallback', 'parser', '综合风险', '风险名称', '风险等级'];
        for (const r of risks) {
            const name = r.name || '';
            // 风险名称为空或过短
            if (!name || name.trim().length < 2) {
                return true;
            }
            // 去除 emoji 后检查是否还有内容（只去 emoji，不去中文）
            const emojiRemoved = name.replace(/[\u{1F300}-\u{1F9FF}\u{2600}-\u{27BF}\u{1F600}-\u{1F64F}\u{1F680}-\u{1F6FF}]/gu, '').trim();
            if (!emojiRemoved) {
                return true;
            }
            // 包含内部规则泄露关键词
            for (const kw of internalKws) {
                if (name.includes(kw)) {
                    return true;
                }
            }
        }
    }

    return false;
}

function showResult(data) {
    loadingSection.style.display = 'none';
    errorSection.style.display = 'none';
    resultSection.style.display = 'block';

    if (data.status === 'error') {
        showError('分析失败', data.error?.message || '无法分析该合同。');
        return;
    }

    // 异常保护：检查结果是否完整有效
    if (isInvalidResult(data)) {
        showError('识别异常', 'AI未完整识别该合同，请重新上传清晰文件。');
        return;
    }

    const ci = data.contract_info || {};
    const sb = data.score_breakdown || {};

    document.getElementById('contractType').textContent = ci.contract_type || '未识别到相关信息';

    const score = sb.final_score ?? sb.finalScore ?? 0;
    document.getElementById('finalScore').textContent = score;
    animateScoreRing(score);

    const riskLevel = sb.risk_level || sb.riskLevel || '-';
    const riskLevelEl = document.getElementById('riskLevel');
    riskLevelEl.textContent = riskLevel;
    riskLevelEl.className = 'value risk-badge ' + getRiskClass(riskLevel);

    document.getElementById('signSuggestion').textContent = sb.sign_suggestion || sb.signSuggestion || '-';

    const riskSummary = sb.risk_summary || sb.riskSummary || '';
    const riskSummaryCard = document.getElementById('riskSummaryCard');
    if (riskSummary) {
        document.getElementById('riskSummaryText').textContent = riskSummary;
        riskSummaryCard.style.display = 'block';
    } else {
        riskSummaryCard.style.display = 'none';
    }

    const riskItems = data.risk_items || [];
    renderRiskStats(riskItems);

    renderScoreDetail(sb);
    renderContractInfo(ci);
    renderRiskItems(riskItems);
    renderSuggestions(data.suggestions || []);
    renderChecklist(data.action_checklist || []);
    renderScripts(data.talk_scripts || []);

    window.__currentReportData = data;

    window.scrollTo({ top: 0, behavior: 'smooth' });
}

function animateScoreRing(score) {
    const ring = document.getElementById('scoreRingFill');
    const circumference = 327;
    const offset = circumference - (score / 100) * circumference;
    let color = '#4f7cff';
    if (score < 40) color = '#b71c1c';
    else if (score < 60) color = '#e5484d';
    else if (score < 80) color = '#f0ad4e';
    else color = '#3cb371';
    ring.style.stroke = color;
    requestAnimationFrame(() => {
        ring.style.strokeDashoffset = offset;
    });
}

function getRiskSeverity(level) {
    if (!level) return 'medium';
    if (level.includes('极高')) return 'critical';
    if (level.includes('高')) return 'high';
    if (level.includes('中')) return 'medium';
    if (level.includes('低')) return 'low';
    return 'medium';
}

function renderContractInfo(ci) {
    const isEmptyVal = (v) => !v || v === '合同未约定' || !isValidField(v);

    // 过滤 summary 中的模型内部解释标记
    function cleanSummary(text) {
        if (!text) return '';
        // 移除 emoji 标记、内部标记、评分相关文字
        return text
            .replace(/[🔴🟡🟢✅⚠️⭐]/g, '')
            .replace(/\*\*[^*]+\*\*/g, '')
            .replace(/升级条件|最易产生纠纷|全部未填写|本轮分析|按规则库|修正为|核心纠正/g, '')
            .replace(/\|\s*$/gm, '')
            .replace(/\n+/g, ' ')
            .trim()
            .substring(0, 100);
    }

    // 获取合同类型对应的标签
    const contractType = ci.contract_type || '其他合同';
    const labels = CONTRACT_TYPE_LABELS[contractType] || CONTRACT_TYPE_LABELS['其他合同'];

    const partyGrid = document.getElementById('partyGrid');
    const partyFields = [
        { label: labels.partyLabels[0], value: ci.lessor },
        { label: labels.partyLabels[1], value: ci.lessee },
    ];
    const partyAllInvalid = partyFields.every(f => !isValidField(f.value));
    if (partyAllInvalid) {
        partyGrid.innerHTML = `<div class="info-field info-field-all-invalid">
            <span class="info-value info-empty">${ALL_INVALID_TEXT}</span>
        </div>`;
    } else {
        partyGrid.innerHTML = partyFields.map(f => {
            const valid = isValidField(f.value);
            return `<div class="info-field">
                <span class="info-label">${f.label}</span>
                <span class="info-value ${!valid ? 'info-empty' : ''}">${!valid ? UNRECOGNIZED_TEXT : escapeHtml(String(f.value))}</span>
            </div>`;
        }).join('');
    }

    const subjectGrid = document.getElementById('subjectGrid');
    const subjectFields = [
        { label: labels.subjectLabels[0], value: ci.address },
        { label: labels.subjectLabels[1], value: ci.rent_amount },
        { label: labels.subjectLabels[2], value: ci.lease_term },
        { label: labels.subjectLabels[3], value: ci.deposit },
    ];
    const subjectAllInvalid = subjectFields.every(f => !isValidField(f.value));
    if (subjectAllInvalid) {
        subjectGrid.innerHTML = `<div class="info-field info-field-all-invalid">
            <span class="info-value info-empty">${ALL_INVALID_TEXT}</span>
        </div>`;
    } else {
        subjectGrid.innerHTML = subjectFields.map(f => {
            const valid = isValidField(f.value);
            return `<div class="info-field">
                <span class="info-label">${f.label}</span>
                <span class="info-value ${!valid ? 'info-empty' : ''}">${!valid ? UNRECOGNIZED_TEXT : escapeHtml(String(f.value))}</span>
            </div>`;
        }).join('');
    }

    const imageHintGroup = document.getElementById('imageHintGroup');
    if (imageHintGroup) {
        const isImageMode = (!currentFile && currentImages.length > 0);
        const shouldShowHint = isImageMode && (partyAllInvalid || subjectAllInvalid);
        imageHintGroup.style.display = shouldShowHint ? 'block' : 'none';
    } else if ((!currentFile && currentImages.length > 0) && (partyAllInvalid || subjectAllInvalid)) {
        const contractInfoCard = document.getElementById('contractInfo');
        if (contractInfoCard) {
            const hint = document.createElement('div');
            hint.id = 'imageHintGroup';
            hint.className = 'info-group image-hint';
            hint.innerHTML = `<p class="info-summary-text" style="color:#b8860b;">${IMAGE_HINT_TEXT}</p>`;
            contractInfoCard.appendChild(hint);
        }
    }

    const summaryGroup = document.getElementById('summaryGroup');
    const cleanedSummary = cleanSummary(ci.summary);
    if (cleanedSummary && !isEmptyVal(cleanedSummary)) {
        document.getElementById('infoSummary').textContent = cleanedSummary;
        summaryGroup.style.display = 'block';
    } else {
        summaryGroup.style.display = 'none';
    }

    const analysisTimeGroup = document.getElementById('analysisTimeGroup');
    if (ci.analysis_time) {
        document.getElementById('analysisTime').textContent = new Date(ci.analysis_time).toLocaleString('zh-CN');
        analysisTimeGroup.style.display = 'block';
    } else {
        analysisTimeGroup.style.display = 'none';
    }
}

function renderRiskStats(items) {
    const statsEl = document.getElementById('riskStats');
    if (!items.length) {
        statsEl.style.display = 'none';
        return;
    }
    let high = 0, medium = 0, low = 0;
    items.forEach(item => {
        const level = item.level || '';
        if (level.includes('极高') || level.includes('高')) high++;
        else if (level.includes('中')) medium++;
        else if (level.includes('低')) low++;
    });
    statsEl.style.display = 'flex';
    statsEl.innerHTML = `
        <div class="risk-stat-item risk-stat-high">
            <span class="risk-stat-dot">🔴</span>
            <span class="risk-stat-label">高风险</span>
            <span class="risk-stat-num">${high}</span>
            <span class="risk-stat-unit">项</span>
        </div>
        <div class="risk-stat-item risk-stat-medium">
            <span class="risk-stat-dot">🟡</span>
            <span class="risk-stat-label">中风险</span>
            <span class="risk-stat-num">${medium}</span>
            <span class="risk-stat-unit">项</span>
        </div>
        <div class="risk-stat-item risk-stat-low">
            <span class="risk-stat-dot">🟢</span>
            <span class="risk-stat-label">低风险</span>
            <span class="risk-stat-num">${low}</span>
            <span class="risk-stat-unit">项</span>
        </div>
        <div class="risk-stat-total">
            <span class="risk-stat-label">共</span>
            <span class="risk-stat-num">${items.length}</span>
            <span class="risk-stat-unit">项</span>
        </div>
    `;
}

function renderScoreDetail(sb) {
    const container = document.getElementById('deductionList');
    const deductions = sb.deductions || [];
    if (!deductions.length) {
        container.innerHTML = '<p style="color:#888;font-size:14px;">暂无扣分明细。</p>';
        return;
    }
    container.innerHTML = deductions.map(d => `
        <div class="deduction-item">
            <span class="deduction-name">${d.risk_name || d.riskName || '-'}</span>
            <span class="deduction-score">${d.score || 0}分</span>
        </div>
    `).join('');
}

function getRiskClass(level) {
    if (!level) return 'risk-medium';
    if (level.includes('低')) return 'risk-low';
    if (level.includes('极高')) return 'risk-critical';
    if (level.includes('高')) return 'risk-high';
    if (level.includes('中')) return 'risk-medium';
    return 'risk-medium';
}

function renderRiskItems(items) {
    const container = document.getElementById('riskList');
    if (!items.length) {
        container.innerHTML = `
            <div class="no-risk-notice">
                <span class="no-risk-icon">✅</span>
                <p class="no-risk-text">暂未发现明显高风险条款，建议结合实际情况进一步确认。</p>
            </div>
        `;
        return;
    }
    container.innerHTML = items.map((item, idx) => `
        <div class="risk-item active risk-severity-${getRiskSeverity(item.level)}" data-idx="${idx}">
            <div class="risk-item-header">
                <span class="risk-level-tag ${getRiskClass(item.level)}">${item.level || '-'}</span>
                <span class="risk-name">${item.name || '风险' + (item.id || idx + 1)}</span>
                <span class="risk-score">-${item.score_deduction || item.scoreDeduction || 0}分</span>
                <span class="risk-toggle">▼</span>
            </div>
            <div class="risk-item-body">
                ${item.clause_text ? `<div class="clause-text"><div class="clause-label">合同原文：</div><div class="clause-content">${item.clause_text}</div></div>` : ''}
                ${item.analysis ? `<div class="risk-analysis"><div class="analysis-label">风险原因：</div><div class="analysis-content">${item.analysis}</div></div>` : ''}
            </div>
        </div>
    `).join('');

    container.querySelectorAll('.risk-item-header').forEach(header => {
        header.addEventListener('click', () => {
            header.parentElement.classList.toggle('active');
        });
    });
}

function renderSuggestions(items) {
    const container = document.getElementById('suggestionList');
    if (!items.length) {
        container.innerHTML = '<p style="color:#888;font-size:14px;">暂无修改建议。</p>';
        return;
    }
    container.innerHTML = items.map(item => `
        <div class="suggestion-item">
            <div class="suggestion-title">${item.risk_name || item.riskName || '修改建议'}</div>
            ${item.original_text ? `<div class="original-text">原条款：${item.original_text}</div>` : ''}
            <div class="suggested-text">建议修改为：${item.suggested_text || item.suggestedText || '-'}</div>
        </div>
    `).join('');
}

function renderChecklist(items) {
    const container = document.getElementById('checklist');
    if (!items.length) {
        container.innerHTML = '<p style="color:#888;font-size:14px;">暂无行动项。</p>';
        return;
    }
    container.innerHTML = items.map(item => `
        <div class="checklist-item">
            <input type="checkbox" id="check-${item.priority || Math.random()}">
            <div class="checklist-content">
                <div class="checklist-action">${item.action || '-'}</div>
                <div class="checklist-detail">${item.detail || ''}</div>
            </div>
        </div>
    `).join('');
}

function renderScripts(items) {
    const container = document.getElementById('scriptList');
    const mode = currentScriptMode;

    if (!items.length) {
        container.innerHTML = '<p style="color:#888;font-size:14px;">暂无沟通话术。</p>';
        return;
    }
    container.innerHTML = items.map((item, idx) => {
        const text = mode === 'firm' ? (item.firm_version || item.firmVersion || '-') : (item.mild_version || item.mildVersion || '-');
        return `
        <div class="script-item">
            <div class="script-scenario">${item.scenario || item.risk_name || '沟通场景'}</div>
            <div class="script-text">${text}</div>
            <div class="script-copy">
                <button class="btn-copy" onclick="copyScript(${idx}, '${mode}')">复制</button>
            </div>
        </div>
    `;
    }).join('');

    window.copyScript = function(idx, mode) {
        const item = items[idx];
        const text = mode === 'firm' ? (item.firm_version || item.firmVersion || '') : (item.mild_version || item.mildVersion || '');
        navigator.clipboard.writeText(text).then(() => {
            const btns = container.querySelectorAll('.btn-copy');
            if (btns[idx]) {
                const original = btns[idx].textContent;
                btns[idx].textContent = '已复制';
                setTimeout(() => { btns[idx].textContent = original; }, 1500);
            }
        });
    };
}

document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
        document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentScriptMode = btn.dataset.tab;
        if (window.__currentScripts) {
            renderScripts(window.__currentScripts);
        }
    });
});

const origRenderScripts = renderScripts;
renderScripts = function(items) {
    window.__currentScripts = items;
    origRenderScripts(items);
};

document.getElementById('copySummaryBtn').addEventListener('click', () => {
    const d = window.__currentReportData;
    if (!d) return;
    const ci = d.contract_info || {};
    const sb = d.score_breakdown || {};
    const risks = d.risk_items || [];
    let text = `合同明镜 - 风险分析报告摘要\n`;
    text += `══════════════════════════════\n`;
    text += `合同类型：${ci.contract_type || '未识别到相关信息'}\n`;
    text += `综合评分：${sb.final_score ?? 0}分  风险等级：${sb.risk_level || '-'}\n`;
    text += `签署建议：${sb.sign_suggestion || '-'}\n`;
    if (sb.risk_summary) {
        text += `风险摘要：${sb.risk_summary}\n`;
    }
    text += `出租方：${isValidField(ci.lessor) ? ci.lessor : UNRECOGNIZED_TEXT}  承租方：${isValidField(ci.lessee) ? ci.lessee : UNRECOGNIZED_TEXT}\n`;
    if (risks.length > 0) {
        let high = 0, medium = 0, low = 0;
        risks.forEach(r => {
            const lv = r.level || '';
            if (lv.includes('极高') || lv.includes('高')) high++;
            else if (lv.includes('中')) medium++;
            else if (lv.includes('低')) low++;
        });
        text += `\n风险统计：高风险 ${high} 项 / 中风险 ${medium} 项 / 低风险 ${low} 项\n`;
        text += `\n风险条款（共${risks.length}项）：\n`;
        risks.forEach((r, i) => {
            text += `  ${i + 1}. [${r.level || '-'}] ${r.name || '-'}（-${r.score_deduction || 0}分）\n`;
        });
    }
    text += `\n（本报告由合同明镜 AI 生成，仅供参考）`;
    navigator.clipboard.writeText(text).then(() => {
        const btn = document.getElementById('copySummaryBtn');
        const original = btn.textContent;
        btn.textContent = '✓ 已复制';
        setTimeout(() => { btn.textContent = original; }, 1500);
    });
});

const navItems = document.querySelectorAll('.nav-item');
navItems.forEach(item => {
    item.addEventListener('click', (e) => {
        e.preventDefault();
        const targetId = item.getAttribute('href').slice(1);
        const target = document.getElementById(targetId);
        if (target) {
            navItems.forEach(n => n.classList.remove('active'));
            item.classList.add('active');
            target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
    });
});
