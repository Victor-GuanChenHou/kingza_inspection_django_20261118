/* 檢驗報告自動判讀（免費版：讀 PDF 文字層＋檔名）
 * 瀏覽器：window.ReportParser；Node 測試：module.exports
 * 只「建議」欄位，存檔前一定由使用者確認。
 */
(function (root) {
  'use strict';

  /* ---------- 共用 ---------- */
  const pad = n => String(n).padStart(2, '0');
  function mkDate(y, m, d) {
    y = +y; m = +m; d = +d;
    if (y >= 100 && y < 200) y += 1911;            // 民國年
    else if (y < 100) y += 2000;                   // 兩位數西元
    if (y < 2000 || y > 2100 || m < 1 || m > 12 || d < 1 || d > 31) return null;
    const t = new Date(Date.UTC(y, m - 1, d));
    if (t.getUTCMonth() !== m - 1) return null;   // 2/30 之類
    return `${y}-${pad(m)}-${pad(d)}`;
  }
  const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };

  // 從一段字串找第一個日期（西元、民國、英文）
  function firstDate(s) {
    let m;
    const cands = [];
    const push = (idx, v) => { if (v) cands.push([idx, v]); };
    const reYMD = /(?<!\d)(20\d{2})\s*[\/\-.年]\s*(\d{1,2})\s*[\/\-.月]\s*(\d{1,2})(?!\d)/g;
    while ((m = reYMD.exec(s))) push(m.index, mkDate(m[1], m[2], m[3]));
    const reROC = /(?<!\d)(1[0-2]\d)\s*[\/.年]\s*(\d{1,2})\s*[\/.月]\s*(\d{1,2})(?!\d)/g;
    while ((m = reROC.exec(s))) push(m.index, mkDate(m[1], m[2], m[3]));
    const reCompact = /(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)/g;
    while ((m = reCompact.exec(s))) push(m.index, mkDate(m[1], m[2], m[3]));
    const reEn1 = /(?<!\d)(\d{1,2})[\s\-]+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?[\s,\-]+(20\d{2})/gi;
    while ((m = reEn1.exec(s))) push(m.index, mkDate(m[3], MONTHS[m[2].slice(0, 3).toLowerCase()], m[1]));
    const reEn2 = /(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),?\s+(20\d{2})/gi;
    while ((m = reEn2.exec(s))) push(m.index, mkDate(m[3], MONTHS[m[1].slice(0, 3).toLowerCase()], m[2]));
    const reEn3 = /(January|February|March|April|May|June|July|August|September|October|November|December)\s+(20\d{2})/gi;
    while ((m = reEn3.exec(s))) push(m.index, mkDate(m[2], MONTHS[m[1].slice(0, 3).toLowerCase()], 1));
    cands.sort((a, b) => a[0] - b[0]);
    return cands.length ? cands[0][1] : null;
  }

  /* ---------- 檔名 ---------- */
  function parseFilename(name) {
    const stem = name.replace(/\.[^.]+$/, '');
    const out = { title: stem };
    let m;
    if ((m = stem.match(/效期(\d{2})(\d{2})(\d{2})(?!\d)/))) out.expiry_date = mkDate('20' + m[1], m[2], m[3]);
    if (!out.expiry_date && (m = stem.match(/\((20\d{2})(\d{2})(\d{2})\)/))) out.expiry_date = mkDate(m[1], m[2], m[3]);
    const today = new Date().toISOString().slice(0, 10);
    const pats = [
      /(?<!\d)(20\d{2})[.\-]?(\d{2})[.\-]?(\d{2})(?!\d)/,      // 20250728 / 2025.08.20 / 2025-05-26
      /(?<!\d)(20\d{2})\.(\d{1,2})\.(\d{1,2})(?!\d)/,
      /(?<!\d)(1[12]\d)\.(\d{1,2})\.(\d{1,2})(?!\d)/,          // 114.3.20
      /(?<!\d)(2\d)\.(\d{2})\.(\d{2})(?!\d)/,                   // 26.11.03
      /(?<!\d)(1[12]\d)(\d{2})(\d{2})(?!\d)/,                   // 1140826
      /(?<!\d)(\d{2})(\d{2})(\d{2})(?!\d)/,                     // 241227
    ];
    for (const p of pats) {
      if ((m = stem.match(p))) {
        const d = mkDate(m[1], m[2], m[3]);
        if (d && d >= '2018-01-01' && d <= today && d !== out.expiry_date) { out.test_date = d; break; }
      }
    }
    if (!out.test_date && (m = stem.match(/(1[12]\d)年(\d{1,2})月/))) out.test_date = mkDate(m[1], m[2], 1);
    return out;
  }

  /* ---------- 文件類型 ---------- */
  function guessType(s) {
    if (/SDS|安全資料表|Safety Data Sheet/i.test(s)) return 'SDS';
    if (/\bCOA\b|Certificate of Analysis|分析證明/i.test(s)) return 'COA';
    if (/進口|輸入許可|輸入查驗|報單|檢疫|FDA|產地證明|Health Certificate/i.test(s)) return '進口文件';
    if (/聲明|切結|協議/.test(s)) return '聲明書／切結書';
    if (/登記證|環保標章|認證|认证|證書/.test(s)) return '證照／登記證';
    return '檢驗報告';
  }

  /* ---------- 檢驗項目 ---------- */
  // 標準名稱 → 判斷用關鍵字（檔名＋PDF 文字都會掃；結果只是建議，存檔前由使用者確認）
  const TEST_ITEMS = [
    ['農藥殘留', /農藥|農殘|pesticide/i],
    ['重金屬', /重金屬|heavy\s*metal|鎘|總汞|甲基汞|無機砷|鉛\s*\(?\s*Pb/i],
    ['動物用藥', /動物用藥|動物藥|動殘|抗生素|四環黴素|磺胺|氯黴素|硝基呋喃|veterinary\s*drug|antibiotic/i],
    ['乙型受體素（瘦肉精）', /乙型受體素|瘦肉精|萊克多巴胺|ractopamine|β-?agonist/i],
    ['微生物', /微生物|生菌數|大腸桿菌|大腸菌群|沙門|李斯特|金黃色葡萄球菌|腸桿菌|腸炎弧菌|黴菌|coliform|E\.\s?coli|salmonella|listeria|aerobic\s*plate/i],
    ['黃麴毒素', /黃麴毒|aflatoxin/i],
    ['塑化劑', /塑化劑|鄰苯二甲酸|phthalate/i],
    ['防腐劑', /防腐劑|苯甲酸|己二烯酸|去水醋酸|preservative/i],
    ['二氧化硫／漂白劑', /二氧化硫|漂白劑|過氧化氫|sulfur\s*dioxide/i],
    ['色素（蘇丹紅等）', /蘇丹紅|sudan|人工色素|著色劑/i],
    ['過敏原', /過敏原|allergen/i],
    ['營養成分', /營養標示|營養成分|nutrition/i],
    ['三聚氰胺', /三聚氰胺|melamine/i],
    ['溶出／材質試驗', /溶出試驗|蒸發殘渣|材質試驗|耐熱|高溫試驗|甲醛/],
    ['戴奧辛', /戴奧辛|dioxin/i],
    ['苯并芘', /苯[并駢]\s?\[?a?\]?\s?芘|benzo\s*\[?a\]?\s*pyrene/i],
    ['油品品質（酸價等）', /酸價|總極性化合物|芥酸|acid\s*value/i],
    ['輻射', /輻射|放射性|碘\s?-?\s?131|銫\s?-?\s?13[47]/],
  ];
  // 檔名常見縮寫：「動殘.農殘.重.抗.戴.苯.黃.瘦」
  const ABBR = { '重': '重金屬', '抗': '動物用藥', '戴': '戴奧辛', '苯': '苯并芘', '黃': '黃麴毒素', '瘦': '乙型受體素（瘦肉精）', '芥': '油品品質（酸價等）' };
  function detectTestItems(...texts) {
    const found = new Set();
    for (const t of texts) {
      if (!t) continue;
      for (const [name, re] of TEST_ITEMS) if (re.test(t)) found.add(name);
      for (const tok of String(t).split(/[.、,，+_\s\-－]+/)) if (ABBR[tok]) found.add(ABBR[tok]);
    }
    return TEST_ITEMS.map(x => x[0]).filter(n => found.has(n));   // 固定順序
  }

  /* ---------- 文件文字 ---------- */
  const LABS = [
    [/SGS|台灣檢驗科技/i, 'SGS 台灣檢驗科技'], [/Intertek|天祥/i, 'Intertek 天祥'], [/Eurofins|歐陸/i, 'Eurofins 歐陸'],
    [/台美檢驗/, '台美檢驗'], [/華聯檢驗/, '華聯檢驗'], [/全國公證/, '全國公證檢驗'], [/精湛檢驗/, '精湛檢驗'],
    [/中央畜產會/, '中央畜產會'], [/食品工業發展研究所/, '食品工業發展研究所'], [/T[ÜU]V/, 'TÜV'],
    [/Bureau Veritas|必維/i, 'Bureau Veritas 必維'], [/QIMA/, 'QIMA'],
  ];
  // 政府機關常被報告「引用」（依衛福部公告方法…），所以放最後、且只在找不到檢驗公司時才用
  const GOV = [[/動植物防疫檢疫|輸出入動物檢疫/, '農業部動植物防疫檢疫署'], [/輸入查驗|食品藥物管理署/, '衛福部食藥署（輸入查驗）']];

  function normalize(t) {
    return t
      .replace(/[０-９]/g, c => String.fromCharCode(c.charCodeAt(0) - 0xFEE0))
      .replace(/／/g, '/').replace(/：/g, ':').replace(/（/g, '(').replace(/）/g, ')')
      .replace(/([一-鿿])[ \t]+(?=[一-鿿])/g, '$1')   // 「報 告 日 期」→「報告日期」
      .replace(/[ \t]+/g, ' ');
  }

  function parseText(raw) {
    const t = normalize(raw || '');
    const out = {};
    if (t.replace(/\s/g, '').length < 40) return out;
    let m;

    // 報告日期：關鍵字後 50 字內的第一個日期；找不到再看關鍵字前 40 字（表格排版）
    const keys = /(報告(?:發行|簽發)?日期|發行日期|簽發日期|出具日期|核發日期|報告日|Report Date|Date of (?:Report|Issue|issuance)|Issue Date|DATE)/gi;
    while ((m = keys.exec(t))) {
      const after = t.slice(m.index + m[0].length, m.index + m[0].length + 50);
      const d = firstDate(after) || firstDate(t.slice(Math.max(0, m.index - 40), m.index));
      if (d) { out.report_date = d; break; }
    }
    if (!out.report_date) {   // 退而求其次：「日期」
      const re = /(日期|Date)\s*(?:\([^)]{0,30}\))?\s*:?/g;
      while ((m = re.exec(t))) {
        const ctx = t.slice(Math.max(0, m.index - 6), m.index);
        if (/製造|有效|保存|收件|收樣|接收|測試|採樣|生產|到期/.test(ctx)) continue;   // 這些不是報告日期
        const d = firstDate(t.slice(m.index + m[0].length, m.index + m[0].length + 40));
        if (d) { out.report_date = d; break; }
      }
    }

    if ((m = t.match(/(?:測試|檢驗)?報告(?:編號|號碼)\s*(?:\(No\.?\))?\s*[:.]?\s*([A-Z0-9][A-Z0-9\-\/_.]{4,30})/i)) ||
        (m = t.match(/Report\s*No\.?\s*:?\s*([A-Z0-9][A-Z0-9\-\/_.]{4,30})/i)))
      out.report_no = m[1].replace(/[.\-\/]+$/, '');

    for (const [re, name] of LABS) if (re.test(t)) { out.lab = name; break; }
    if (!out.lab && (m = t.match(/([一-鿿]{2,12}(?:檢驗|檢測|驗證)[一-鿿]{0,8}(?:股份有限公司|有限公司|中心|研究所))/))) out.lab = m[1];
    if (!out.lab) for (const [re, name] of GOV) if (re.test(t)) { out.lab = name; break; }

    const company = /([一-鿿A-Za-z()]{2,30}?(?:股份有限公司|有限公司|農會|合作社|企業社|商行))/;
    if ((m = t.match(new RegExp('(?:委託(?:單位|廠商|者|人)?|申請(?:廠商|單位|者|人)|送檢單位|Applicant|Client)\\s*(?:\\([^)]{0,20}\\))?\\s*:?\\s*' + company.source, 'i'))))
      out.client = m[1];
    if (!out.client) {     // 第一個不是檢驗單位的公司名
      const re = new RegExp(company.source, 'g');
      while ((m = re.exec(t))) if (!/檢驗|檢測|驗證|科技|SGS|數網/.test(m[1])) { out.client = m[1]; break; }
    }

    if ((m = t.match(/(?:樣品名稱|產品名稱|商品名稱|品\s?名|Sample (?:Name|Description)|Product Name)\s*(?:\([^)]{0,30}\))?\s*:\s*([^\n]{2,60})/i))) {
      const v = m[1].replace(/^(?:樣品名稱\s*)?(?:Name of )?(?:Samples?(?:\(s\))?)?(?: Name)?\s*:?\s*/i, '')
        .split(/\s{2,}|\s?(?=樣品|批號|製造|有效|數量|規格|收件|報告|委託|包裝|外觀|保存)/)[0].trim();
      if (v && !/^[-—_]+$/.test(v)) out.sample = v.slice(0, 40);
    }

    if (/不合格|不符合規定|\bFAIL(?:ED)?\b/i.test(t)) out.warn_fail = true;
    out.type = guessType(t.slice(0, 600));
    return out;
  }

  /* ---------- 品項建議 ---------- */
  const bigrams = s => { s = (s || '').replace(/[\s()（）\[\]【】\-_/、,，.。:：0-9a-z]/gi, ''); const a = []; for (let i = 0; i < s.length - 1; i++) a.push(s.slice(i, i + 2)); return a; };
  function suggestItems(info, items, limit = 8) {
    const target = [info.sample, info.title, info.client, info.filename].filter(Boolean).join(' ');
    const head = (info.text || '').slice(0, 3000);
    const scored = [];
    for (const it of items) {
      let score = 0;
      if (it.code && head.includes(it.code)) score += 100;
      const bg = bigrams(it.name);
      if (bg.length) {
        const hit = bg.filter(b => target.includes(b)).length;
        score += (hit / bg.length) * 50;
        if (hit >= 2) score += hit * 2;
      }
      if (it.supplier && it.supplier.length >= 2 && (target.includes(it.supplier) || head.includes(it.supplier))) score += 15;
      if (it.archived) score -= 20;
      if (score >= 12) scored.push({ it, score: Math.round(score) });
    }
    return scored.sort((a, b) => b.score - a.score).slice(0, limit);
  }

  /* ---------- 讀 PDF（瀏覽器） ---------- */
  let pdfjsReady = null;
  function loadPdfjs() {
    if (pdfjsReady) return pdfjsReady;
    const base = new URL('vendor/pdfjs/', document.baseURI).href;
    pdfjsReady = new Promise((res, rej) => {
      const s = document.createElement('script');
      s.src = base + 'pdf.min.js';
      s.onload = () => { root.pdfjsLib.GlobalWorkerOptions.workerSrc = base + 'pdf.worker.min.js'; res(root.pdfjsLib); };
      s.onerror = () => { pdfjsReady = null; rej(new Error('PDF 讀取元件載入失敗')); };
      document.head.appendChild(s);
    });
    return pdfjsReady;
  }
  async function pdfText(file, maxPages = 3) {
    const lib = await loadPdfjs();
    const base = new URL('vendor/pdfjs/', document.baseURI).href;
    const doc = await lib.getDocument({ data: await file.arrayBuffer(), cMapUrl: base + 'cmaps/', cMapPacked: true, isEvalSupported: false }).promise;
    let out = '';
    for (let i = 1; i <= Math.min(doc.numPages, maxPages); i++) {
      const c = await (await doc.getPage(i)).getTextContent();
      out += c.items.map(x => x.str + (x.hasEOL ? '\n' : ' ')).join('') + '\n';
    }
    doc.destroy();
    return out;
  }

  // 主函式：分析一批檔案（同一份報告），回傳建議欄位
  async function analyze(files, items) {
    const info = { filename: files.map(f => f.name).join(' '), sources: {} };
    // 檔名
    for (const f of files) {
      const fn = parseFilename(f.name);
      if (!info.title) info.title = fn.title;
      for (const k of ['test_date', 'expiry_date']) if (fn[k] && !info[k]) { info[k] = fn[k]; info.sources[k] = '檔名'; }
    }
    // PDF 文字
    info.textFiles = 0; info.scanFiles = 0;
    let text = '';
    for (const f of files) {
      if (!/\.pdf$/i.test(f.name)) { info.scanFiles++; continue; }
      try {
        const t = await pdfText(f);
        if (t.replace(/\s/g, '').length >= 40) { info.textFiles++; text += t + '\n'; } else info.scanFiles++;
      } catch (e) { info.scanFiles++; info.error = e.message; }
    }
    info.text = text;
    const p = parseText(text);
    if (p.report_date) { info.test_date = p.report_date; info.sources.test_date = '文件內容'; }
    for (const k of ['report_no', 'lab', 'client', 'sample', 'warn_fail']) if (p[k]) info[k] = p[k];
    info.type = guessType(info.filename) !== '檢驗報告' ? guessType(info.filename) : (p.type || '檢驗報告');
    info.test_items = detectTestItems(info.filename, text);
    info.suggestions = items ? suggestItems(info, items) : [];
    return info;
  }

  /* ---------- 檔案指紋 SHA-256（重複上傳檢查）---------- */
  // https 用瀏覽器內建；內網 http 沒有 crypto.subtle，改用下面的純 JS 版本
  const K = new Uint32Array([0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
  function sha256js(bytes) {
    const len = bytes.length, total = ((len + 9 + 63) >> 6) << 6;
    const m = new Uint8Array(total); m.set(bytes); m[len] = 0x80;
    const dv = new DataView(m.buffer);
    dv.setUint32(total - 8, Math.floor(len / 0x20000000)); dv.setUint32(total - 4, (len << 3) >>> 0);
    const H = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
    const W = new Uint32Array(64);
    const r = (x, n) => (x >>> n) | (x << (32 - n));
    for (let o = 0; o < total; o += 64) {
      for (let i = 0; i < 16; i++) W[i] = dv.getUint32(o + i * 4);
      for (let i = 16; i < 64; i++) {
        const s0 = r(W[i-15], 7) ^ r(W[i-15], 18) ^ (W[i-15] >>> 3), s1 = r(W[i-2], 17) ^ r(W[i-2], 19) ^ (W[i-2] >>> 10);
        W[i] = (W[i-16] + s0 + W[i-7] + s1) | 0;
      }
      let [a, b, c, d, e, f, g, h] = H;
      for (let i = 0; i < 64; i++) {
        const t1 = (h + (r(e, 6) ^ r(e, 11) ^ r(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + W[i]) | 0;
        const t2 = ((r(a, 2) ^ r(a, 13) ^ r(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      H[0] += a; H[1] += b; H[2] += c; H[3] += d; H[4] += e; H[5] += f; H[6] += g; H[7] += h;
    }
    return [...H].map(x => x.toString(16).padStart(8, '0')).join('');
  }
  async function sha256(file) {
    const buf = await file.arrayBuffer();
    if (root.crypto && root.crypto.subtle) {
      const h = await root.crypto.subtle.digest('SHA-256', buf);
      return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, '0')).join('');
    }
    return sha256js(new Uint8Array(buf));
  }

  const api = { sha256, sha256js, parseFilename, parseText, guessType, suggestItems, analyze, pdfText, firstDate, normalize,
    detectTestItems, TEST_ITEM_NAMES: TEST_ITEMS.map(x => x[0]) };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.ReportParser = api;
})(typeof window !== 'undefined' ? window : globalThis);
