const sampleCompanies = [
  { code: "000001", name: "平安银行", exchange: "深圳证券交易所", board: "深市主板", industry: "银行", totalShares: "194.06 亿股", circulatingShares: "194.06 亿股", totalValue: "2,180.34 亿元", circulatingValue: "2,180.29 亿元", listingDate: "1991-04-03", latest: "11.23", collectedAt: "2026-07-19 09:30:00" },
  { code: "600000", name: "浦发银行", exchange: "上海证券交易所", board: "沪市主板", industry: "银行", totalShares: "293.52 亿股", circulatingShares: "293.52 亿股", totalValue: "3,648.23 亿元", circulatingValue: "3,648.23 亿元", listingDate: "1999-11-10", latest: "12.43", collectedAt: "2026-07-19 09:30:00" },
  { code: "600036", name: "招商银行", exchange: "上海证券交易所", board: "沪市主板", industry: "银行", totalShares: "252.20 亿股", circulatingShares: "206.29 亿股", totalValue: "10,462.08 亿元", circulatingValue: "8,557.20 亿元", listingDate: "2002-04-09", latest: "41.48", collectedAt: "2026-07-19 09:30:00" },
  { code: "601398", name: "工商银行", exchange: "上海证券交易所", board: "沪市主板", industry: "银行", totalShares: "3,564.06 亿股", circulatingShares: "2,696.12 亿股", totalValue: "25,948.36 亿元", circulatingValue: "19,629.72 亿元", listingDate: "2006-10-27", latest: "7.28", collectedAt: "2026-07-19 09:30:00" },
  { code: "601939", name: "建设银行", exchange: "上海证券交易所", board: "沪市主板", industry: "银行", totalShares: "2,500.11 亿股", circulatingShares: "95.94 亿股", totalValue: "23,251.02 亿元", circulatingValue: "892.26 亿元", listingDate: "2007-09-25", latest: "9.30", collectedAt: "2026-07-19 09:30:00" },
  { code: "300750", name: "宁德时代", exchange: "深圳证券交易所", board: "创业板", industry: "电池", totalShares: "44.03 亿股", circulatingShares: "39.27 亿股", totalValue: "12,028.50 亿元", circulatingValue: "10,728.72 亿元", listingDate: "2018-06-11", latest: "273.20", collectedAt: "2026-07-19 09:30:00" },
  { code: "688981", name: "中芯国际", exchange: "上海证券交易所", board: "科创板", industry: "半导体", totalShares: "79.74 亿股", circulatingShares: "20.08 亿股", totalValue: "7,892.66 亿元", circulatingValue: "1,987.92 亿元", listingDate: "2020-07-16", latest: "98.98", collectedAt: "2026-07-19 09:30:00" },
  { code: "830799", name: "艾融软件", exchange: "北京证券交易所", board: "北交所", industry: "软件服务", totalShares: "2.10 亿股", circulatingShares: "1.31 亿股", totalValue: "104.18 亿元", circulatingValue: "64.97 亿元", listingDate: "2020-07-27", latest: "49.61", collectedAt: "2026-07-19 09:30:00" },
];

const csvFieldMap = {
  "股票代码": "code",
  "股票简称": "name",
  "交易所": "exchange",
  "板块": "board",
  "行业": "industry",
  "总股本": "totalShares",
  "流通股": "circulatingShares",
  "总市值": "totalValue",
  "流通市值": "circulatingValue",
  "上市时间": "listingDate",
  "最新": "latest",
  "采集时间": "collectedAt",
};

const requiredKeys = ["code", "name", "exchange", "board", "totalShares", "circulatingShares", "industry", "totalValue", "circulatingValue", "listingDate"];
const illegalPattern = /(失败|错误|异常|超时|\berror\b|\bfailed\b|\bfailure\b|\btimeout\b)/i;

let companies = sampleCompanies.map((company) => ({ ...company }));
let dataSourceName = "内置演示数据";
let queryMode = "code";
let toastTimer;

const $ = (selector, parent = document) => parent.querySelector(selector);
const $$ = (selector, parent = document) => [...parent.querySelectorAll(selector)];

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function normalizeCode(value) {
  const text = String(value ?? "").trim().replace(/\.0$/, "");
  return /^\d+$/.test(text) ? text.padStart(6, "0") : text;
}

function isBlank(value) {
  return ["", "-", "--", "nan", "none", "null", "nat"].includes(String(value ?? "").trim().toLowerCase());
}

function companyHasIllegalMarker(company) {
  return Object.values(company).some((value) => illegalPattern.test(String(value ?? "")));
}

function companyMissingFields(company) {
  return requiredKeys.filter((key) => isBlank(company[key]));
}

function getQualityReport() {
  const seen = new Set();
  let duplicateCount = 0;
  let illegalCount = 0;
  let incompleteCount = 0;
  let completeFieldCount = 0;
  const totalFieldCount = companies.length * requiredKeys.length;

  companies.forEach((company) => {
    if (seen.has(company.code)) duplicateCount += 1;
    seen.add(company.code);
    if (companyHasIllegalMarker(company)) illegalCount += 1;
    const missing = companyMissingFields(company);
    if (missing.length) incompleteCount += 1;
    completeFieldCount += requiredKeys.length - missing.length;
  });

  const completeness = totalFieldCount ? Math.round((completeFieldCount / totalFieldCount) * 100) : 0;
  const penalty = duplicateCount * 8 + illegalCount * 12 + incompleteCount * 5;
  const score = Math.max(0, Math.min(100, completeness - penalty));
  return { duplicateCount, illegalCount, incompleteCount, completeness, score };
}

function shortExchange(exchange) {
  if (exchange.includes("上海")) return "上交所";
  if (exchange.includes("深圳")) return "深交所";
  if (exchange.includes("北京")) return "北交所";
  return exchange || "未知";
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("visible");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("visible"), 2600);
}

function navigate(view) {
  const safeView = ["home", "query", "quality", "guide"].includes(view) ? view : "home";
  $$("[data-view-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.viewPanel === safeView));
  $$(".nav-item").forEach((item) => item.classList.toggle("active", item.dataset.view === safeView));
  if (window.location.hash !== `#${safeView}`) window.history.replaceState(null, "", `#${safeView}`);
  window.scrollTo({ top: 0, behavior: "instant" });
}

function renderDashboard() {
  const exchanges = new Set(companies.map((company) => company.exchange).filter(Boolean));
  const industries = new Set(companies.map((company) => company.industry).filter(Boolean));
  const report = getQualityReport();
  $("#metric-companies").textContent = companies.length.toLocaleString("zh-CN");
  $("#metric-exchanges").textContent = exchanges.size;
  $("#metric-industries").textContent = industries.size;
  $("#metric-quality").textContent = `${report.completeness}%`;
  $("#quality-ring").style.setProperty("--score", report.score);
  $("#quality-ring-value").textContent = report.score;
  $("#quality-complete").textContent = report.incompleteCount ? `${report.incompleteCount} 条待处理` : "完整";
  $("#quality-duplicates").textContent = `${report.duplicateCount} 条`;
  $("#quality-illegal").textContent = `${report.illegalCount} 条`;
  $("#dataset-label").textContent = `${dataSourceName.replace("内置", "")} · ${companies.length.toLocaleString("zh-CN")} 条`;
  $("#sidebar-source").textContent = dataSourceName;

  const preview = companies.slice(0, 6);
  $("#company-table-body").innerHTML = preview.map((company) => `
    <tr data-code="${escapeHtml(company.code)}">
      <td class="code-cell">${escapeHtml(company.code)}</td>
      <td class="name-cell">${escapeHtml(company.name)}</td>
      <td>${escapeHtml(shortExchange(company.exchange))}</td>
      <td>${escapeHtml(company.board)}</td>
      <td>${escapeHtml(company.industry)}</td>
      <td>${escapeHtml(company.listingDate)}</td>
      <td><span class="status-pill">${companyHasIllegalMarker(company) || companyMissingFields(company).length ? "待检查" : "正常"}</span></td>
    </tr>`).join("");

  $$("#company-table-body tr").forEach((row) => row.addEventListener("click", () => openCompany(row.dataset.code)));

  const exchangeCounts = companies.reduce((counts, company) => {
    const key = shortExchange(company.exchange);
    counts[key] = (counts[key] || 0) + 1;
    return counts;
  }, {});
  const max = Math.max(...Object.values(exchangeCounts), 1);
  const preferredOrder = ["上交所", "深交所", "北交所"];
  $("#exchange-distribution").innerHTML = preferredOrder
    .filter((exchange) => exchangeCounts[exchange])
    .map((exchange) => `
      <div class="bar-row"><span>${exchange}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.max(7, (exchangeCounts[exchange] / max) * 100)}%"></div></div><strong>${exchangeCounts[exchange]}</strong></div>`)
    .join("");

  renderValidation();
}

function detailCard(label, value, note) {
  return `<div class="detail-card"><small>${escapeHtml(label)}</small><strong>${escapeHtml(value || "—")}</strong><span>${escapeHtml(note)}</span></div>`;
}

function renderSingleCompany(company) {
  const initials = company.name.slice(0, 2);
  return `
    <div class="result-layout">
      <article class="panel result-profile">
        <div class="result-company-head">
          <div class="result-title"><div class="company-logo">${escapeHtml(initials)}</div><div><h2>${escapeHtml(company.name)}</h2><p>${escapeHtml(company.exchange)} · ${escapeHtml(company.board)}</p></div></div>
          <span class="result-code">${escapeHtml(company.code)}</span>
        </div>
        <div class="detail-grid">
          ${detailCard("所属行业", company.industry, "公司行业分类")}
          ${detailCard("总股本", company.totalShares, "股份总规模")}
          ${detailCard("流通股", company.circulatingShares, "当前流通规模")}
          ${detailCard("总市值", company.totalValue, "数据源返回值")}
          ${detailCard("流通市值", company.circulatingValue, "数据源返回值")}
          ${detailCard("最新", company.latest, "数据采集时点")}
        </div>
        <div class="insight-strip"><span class="insight-icon">✦</span><div><strong>查询结论</strong><p>已从当前本地数据源定位唯一公司记录，代码、名称及关键详情字段均可直接用于后续分析或知识库导入。</p></div></div>
      </article>
      <aside class="panel result-side">
        <span class="panel-kicker">RECORD DETAILS</span><h3>记录信息</h3>
        <div class="fact-list">
          <div class="fact-row"><span>股票代码</span><strong>${escapeHtml(company.code)}</strong></div>
          <div class="fact-row"><span>股票简称</span><strong>${escapeHtml(company.name)}</strong></div>
          <div class="fact-row"><span>交易所</span><strong>${escapeHtml(shortExchange(company.exchange))}</strong></div>
          <div class="fact-row"><span>板块</span><strong>${escapeHtml(company.board)}</strong></div>
          <div class="fact-row"><span>上市时间</span><strong>${escapeHtml(company.listingDate)}</strong></div>
          <div class="fact-row"><span>采集时间</span><strong>${escapeHtml(company.collectedAt || "—")}</strong></div>
        </div>
        <div class="result-notice"><span>✓</span><p>本页仅展示数据查询结果，不构成任何投资建议。</p></div>
      </aside>
    </div>`;
}

function renderKeywordResults(results, keyword) {
  return `
    <article class="panel keyword-results">
      <div class="panel-header"><div><span class="panel-kicker">KEYWORD RESULTS</span><h2>“${escapeHtml(keyword)}”相关公司</h2></div><span class="keyword-summary">共匹配 ${results.length} 家公司 · 显示全部详细字段</span></div>
      <div class="table-scroll"><table><thead><tr><th>股票代码</th><th>股票简称</th><th>交易所</th><th>板块</th><th>行业</th><th>总股本</th><th>流通股</th><th>总市值</th><th>上市日期</th><th>状态</th></tr></thead>
      <tbody>${results.map((company) => `<tr data-code="${escapeHtml(company.code)}"><td class="code-cell">${escapeHtml(company.code)}</td><td class="name-cell">${escapeHtml(company.name)}</td><td>${escapeHtml(shortExchange(company.exchange))}</td><td>${escapeHtml(company.board)}</td><td>${escapeHtml(company.industry)}</td><td>${escapeHtml(company.totalShares)}</td><td>${escapeHtml(company.circulatingShares)}</td><td>${escapeHtml(company.totalValue)}</td><td>${escapeHtml(company.listingDate)}</td><td><span class="status-pill">正常</span></td></tr>`).join("")}</tbody></table></div>
    </article>`;
}

function setQueryMode(mode, value) {
  queryMode = mode === "keyword" ? "keyword" : "code";
  $$(".query-tab").forEach((tab) => tab.classList.toggle("active", tab.dataset.queryMode === queryMode));
  const input = $("#query-input");
  $("#query-hint").textContent = queryMode === "code" ? "请输入六位股票代码" : "搜索名称、行业、板块或交易所";
  input.placeholder = queryMode === "code" ? "例如：000001" : "例如：银行";
  input.value = value ?? (queryMode === "code" ? "000001" : "银行");
}

function runQuery() {
  const raw = $("#query-input").value.trim();
  if (!raw) {
    showToast("请输入查询条件");
    return;
  }

  const result = $("#query-result");
  if (queryMode === "code") {
    const code = normalizeCode(raw);
    const company = companies.find((item) => item.code === code);
    if (!company) {
      result.innerHTML = `<article class="panel empty-result"><div><strong>未找到股票代码 ${escapeHtml(code)}</strong><p>请检查代码是否为六位数字，或导入包含该公司的“上市公司.csv”后重试。</p></div></article>`;
      return;
    }
    result.innerHTML = renderSingleCompany(company);
  } else {
    const keyword = raw.toLocaleLowerCase("zh-CN");
    const matches = companies.filter((company) => [company.code, company.name, company.industry, company.board, company.exchange].some((value) => String(value ?? "").toLocaleLowerCase("zh-CN").includes(keyword)));
    if (!matches.length) {
      result.innerHTML = `<article class="panel empty-result"><div><strong>没有与“${escapeHtml(raw)}”匹配的公司</strong><p>默认检索代码、公司简称、行业、板块和交易所。可以尝试“银行”“半导体”或导入完整 CSV。</p></div></article>`;
      return;
    }
    result.innerHTML = renderKeywordResults(matches, raw);
    $$("#query-result tbody tr").forEach((row) => row.addEventListener("click", () => openCompany(row.dataset.code)));
  }
}

function openCompany(code) {
  navigate("query");
  setQueryMode("code", code);
  runQuery();
}

function renderValidation() {
  const report = getQualityReport();
  $("#validation-score").textContent = report.score;
  $("#validation-summary").textContent = report.score === 100 ? "当前数据通过浏览器端基础检查" : "发现待处理项，建议运行 02 脚本严格修复";
  const checks = [
    ["关键字段完整性", `${report.incompleteCount} 条不完整`, report.incompleteCount === 0],
    ["股票代码唯一性", `${report.duplicateCount} 条重复`, report.duplicateCount === 0],
    ["非法失败标记", `${report.illegalCount} 条命中`, report.illegalCount === 0],
    ["数据记录范围", `${companies.length} 条记录`, companies.length > 0],
  ];
  $("#validation-list").innerHTML = checks.map(([title, value, passed]) => `
    <div class="validation-item"><span class="validation-icon">${passed ? "✓" : "!"}</span><div><strong>${title}</strong><small>${passed ? "检查通过" : "需要处理"}</small></div><span class="validation-value">${value}</span></div>`).join("");
}

function parseCsv(text) {
  const source = text.replace(/^\uFEFF/, "");
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;

  for (let index = 0; index < source.length; index += 1) {
    const char = source[index];
    const next = source[index + 1];
    if (char === '"' && quoted && next === '"') {
      cell += '"';
      index += 1;
    } else if (char === '"') {
      quoted = !quoted;
    } else if (char === "," && !quoted) {
      row.push(cell);
      cell = "";
    } else if ((char === "\n" || char === "\r") && !quoted) {
      if (char === "\r" && next === "\n") index += 1;
      row.push(cell);
      if (row.some((value) => value !== "")) rows.push(row);
      row = [];
      cell = "";
    } else {
      cell += char;
    }
  }
  if (cell.length || row.length) {
    row.push(cell);
    rows.push(row);
  }
  return rows;
}

function csvRowsToCompanies(rows) {
  if (rows.length < 2) throw new Error("CSV 没有可读取的数据行");
  const headers = rows[0].map((header) => header.trim());
  for (const requiredHeader of ["股票代码", "股票简称"]) {
    if (!headers.includes(requiredHeader)) throw new Error(`CSV 缺少“${requiredHeader}”列`);
  }
  return rows.slice(1).map((values) => {
    const company = {};
    headers.forEach((header, index) => {
      const key = csvFieldMap[header];
      if (key) company[key] = String(values[index] ?? "").trim();
    });
    company.code = normalizeCode(company.code);
    return company;
  }).filter((company) => company.code || company.name);
}

function importCsv(file) {
  const reader = new FileReader();
  reader.addEventListener("load", () => {
    try {
      const imported = csvRowsToCompanies(parseCsv(String(reader.result)));
      if (!imported.length) throw new Error("CSV 中没有有效公司记录");
      companies = imported;
      dataSourceName = file.name;
      renderDashboard();
      setQueryMode("code", companies[0].code);
      runQuery();
      showToast(`已在本地载入 ${companies.length.toLocaleString("zh-CN")} 条公司记录`);
    } catch (error) {
      showToast(`导入失败：${error.message}`);
    }
  });
  reader.addEventListener("error", () => showToast("文件读取失败，请检查 CSV"));
  reader.readAsText(file, "UTF-8");
}

function triggerImport() {
  $("#csv-file-input").click();
}

function handleGlobalSearch() {
  const value = $("#global-search").value.trim();
  if (!value) {
    showToast("请输入股票代码、公司名称或行业关键字");
    return;
  }
  navigate("query");
  setQueryMode(/^\d{1,6}$/.test(value) ? "code" : "keyword", value);
  runQuery();
}

function bindEvents() {
  $$(".nav-item").forEach((item) => item.addEventListener("click", () => navigate(item.dataset.view)));
  $$(".query-tab").forEach((tab) => tab.addEventListener("click", () => setQueryMode(tab.dataset.queryMode)));
  $$("#quick-keywords button").forEach((button) => button.addEventListener("click", () => {
    setQueryMode(button.dataset.mode, button.dataset.value);
    runQuery();
  }));
  $("#query-button").addEventListener("click", runQuery);
  $("#query-input").addEventListener("keydown", (event) => { if (event.key === "Enter") runQuery(); });
  $("#global-search-button").addEventListener("click", handleGlobalSearch);
  $("#global-search").addEventListener("keydown", (event) => { if (event.key === "Enter") handleGlobalSearch(); });
  $("#view-pingan").addEventListener("click", () => openCompany("000001"));
  $("#open-query").addEventListener("click", () => navigate("query"));
  ["#import-button", "#sidebar-import", "#quality-import"].forEach((selector) => $(selector).addEventListener("click", triggerImport));
  $("#csv-file-input").addEventListener("change", (event) => {
    const [file] = event.target.files;
    if (file) importCsv(file);
    event.target.value = "";
  });
  $("#run-validation").addEventListener("click", () => {
    renderValidation();
    showToast("数据质量检查已完成");
  });
  $("#theme-button").addEventListener("click", () => document.body.classList.toggle("soft-light"));
  window.addEventListener("hashchange", () => navigate(window.location.hash.slice(1)));
}

function init() {
  const formatter = new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", weekday: "short" });
  $("#header-date").textContent = formatter.format(new Date());
  bindEvents();
  renderDashboard();
  setQueryMode("code", "000001");
  runQuery();
  navigate(window.location.hash.slice(1) || "home");
}

init();
