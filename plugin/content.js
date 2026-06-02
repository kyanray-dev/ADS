(function () {
  "use strict";

  const PROCESSED_ATTR = "data-ad-injected";
  const PENDING_ATTR = "data-ad-pending";
  const TURN_PROCESSED_ATTR = "data-ad-turn-injected";
  const TURN_PENDING_ATTR = "data-ad-turn-pending";
  const USER_PROCESSED_ATTR = "data-ad-user-injected";
  const USER_PENDING_ATTR = "data-ad-user-pending";
  const AD_CLASS = "ai-ad-inline";
  const LOG = "[AdPlugin]";
  const COMPLETE_DELAY = 500;
  const INITIAL_SCAN_DELAY = 800;
  const MAX_WAIT = 45000;
  const MIN_RESPONSE_CHARS = 2;
  const DOCUMENT_POSITION_FOLLOWING = 4;
  const observedRoots = new WeakSet();
  let surveyPageKey = getSurveyPageKey();
  let surveyAdCount = 0;
  const USER_FALLBACK_SELECTOR = [
    "article",
    "section",
    "div",
    "p",
    "span",
    "pre",
    "blockquote",
    "cib-message",
    "cib-chat-turn",
    "[class]",
    "[data-role]",
    "[data-testid]",
    "[data-message-author-role]",
  ].join(", ");
  const USER_TEXT_REJECTS = new Set([
    "复制",
    "编辑",
    "分享",
    "删除",
    "更多",
    "点赞",
    "点踩",
    "重新生成",
    "继续生成",
    "停止生成",
    "展开",
    "收起",
    "广告",
  ]);
  const TOOL_STATUS_PATTERNS = [
    /^已(?:为你)?(?:读取|阅读|查看|检索|搜索|浏览)了?\s*\d+\s*个(?:网页|网站|页面|结果|来源|资料|文档|文件)\s*[。.!！,，]?$/,
    /^(?:读取|阅读|查看|检索|搜索|浏览)了?\s*\d+\s*个(?:网页|网站|页面|结果|来源|资料|文档|文件)\s*[。.!！,，]?$/,
    /^正在(?:搜索|检索|读取|阅读|查看|浏览)(?:网页|网站|页面|结果|来源|资料|文档|文件|互联网|网络|Web).{0,30}$/,
    /^(?:搜索|检索|读取|阅读|查看|浏览)(?:网页|网站|页面|结果|来源|资料|文档|文件|互联网|网络|Web)?中.{0,30}$/,
  ];
  const PAGE_CHROME_SELECTORS = [
    `.${AD_CLASS}`,
    "button",
    "textarea",
    "input",
    "select",
    "[contenteditable='true']",
    "[role='button']",
    "[role='banner']",
    "[role='navigation']",
    "nav",
    "aside",
    "header",
    "footer",
    ".sidebar",
    "[class*='toolbar' i]",
  ];

  const host = window.location.hostname;
  const platform = PLATFORMS.find((p) => {
    const matches = p.hostMatches || (p.hostMatch ? [p.hostMatch] : []);
    const hostMatched = matches.some(
      (match) => host === match || host.endsWith(`.${match}`)
    );
    if (!hostMatched) return false;

    const pathMatches = p.pathMatches || [];
    if (!pathMatches.length) return true;

    const path = window.location.pathname || "/";
    return pathMatches.some((match) => {
      if (match instanceof RegExp) return match.test(path);
      return path === match || path.startsWith(match);
    });
  });
  if (!platform) return;

  console.log(LOG, "平台识别:", platform.name, "| URL:", location.href);

  function normalizeText(text) {
    return (text || "").replace(/\s+/g, " ").trim();
  }

  function getSurveyPageKey() {
    const url = new window.URL(location.href);
    const transientParams = new Set([
      "chat_enter_method",
      "from",
      "source",
      "spm",
    ]);

    url.hash = "";
    for (const key of Array.from(url.searchParams.keys())) {
      if (transientParams.has(key) || key.startsWith("utm_")) {
        url.searchParams.delete(key);
      }
    }

    return `${url.origin}${url.pathname}${url.search}`;
  }

  function getText(el) {
    return normalizeText(el?.innerText || el?.textContent || "");
  }

  function uniq(elements) {
    return Array.from(new Set(elements.filter(Boolean)));
  }

  function getRoots(root = document) {
    const roots = [];
    const baseRoot = root === document.body ? document : root;
    roots.push(baseRoot);
    const visit = (node) => {
      if (!node?.querySelectorAll) return;
      for (const el of node.querySelectorAll("*")) {
        if (el.shadowRoot) {
          roots.push(el.shadowRoot);
          visit(el.shadowRoot);
        }
      }
    };
    visit(baseRoot);
    return roots;
  }

  function queryAll(selector, root = document) {
    const out = [];
    for (const currentRoot of getRoots(root)) {
      try {
        if (currentRoot.nodeType === 1 && matchesSelector(currentRoot, selector)) {
          out.push(currentRoot);
        }
        out.push(...currentRoot.querySelectorAll(selector));
      } catch (e) {
        console.debug(LOG, "选择器无效:", selector, e.message);
      }
    }
    return uniq(out);
  }

  function queryFirst(selector, root = document) {
    return queryAll(selector, root)[0] || null;
  }

  function matchesSelector(el, selector) {
    if (!el?.matches) return false;
    try {
      return el.matches(selector);
    } catch (e) {
      return false;
    }
  }

  function closestAny(el, selectors = []) {
    for (let cur = el; cur && cur.nodeType === 1; cur = cur.parentElement) {
      if (selectors.some((sel) => matchesSelector(cur, sel))) return cur;
    }
    return null;
  }

  function isInsideAny(el, selectors = []) {
    const ownerRoot = el?.getRootNode?.() || document;
    for (const sel of selectors) {
      for (const userEl of queryAll(sel, ownerRoot)) {
        if (userEl === el || userEl.contains(el)) return true;
      }
    }
    return false;
  }

  function precedesTarget(el, target) {
    if (!el || !target || el === target || el.contains(target)) return false;
    return !!(el.compareDocumentPosition(target) & DOCUMENT_POSITION_FOLLOWING);
  }

  function getTurnSelectors() {
    const selectors = [];
    if (platform.responseTurnSelector) selectors.push(platform.responseTurnSelector);
    if (platform.responseTurnSelectors) {
      selectors.push(...platform.responseTurnSelectors);
    }
    return selectors;
  }

  function getUserTurnSelectors() {
    const selectors = [];
    if (platform.userTurnSelector) selectors.push(platform.userTurnSelector);
    if (platform.userTurnSelectors) selectors.push(...platform.userTurnSelectors);
    return selectors;
  }

  function getUserLockElement(userEl) {
    if (!userEl) return null;
    return closestAny(userEl, getUserTurnSelectors()) || userEl;
  }

  function hasAdForTurn(turn) {
    if (!turn) return false;
    if (turn.querySelector?.(`.${AD_CLASS}`)) return true;
    if (platform.insertMode === "after-turn") {
      return turn.nextElementSibling?.classList?.contains(AD_CLASS) || false;
    }
    return false;
  }

  function clearPending(el, turn) {
    el?.removeAttribute(PENDING_ATTR);
    turn?.removeAttribute(TURN_PENDING_ATTR);
  }

  function clearAllPending(el, turn, userTurn) {
    clearPending(el, turn);
    userTurn?.removeAttribute(USER_PENDING_ATTR);
  }

  function getTurnContainer(el) {
    const explicitTurn = closestAny(el, getTurnSelectors());
    if (explicitTurn) return explicitTurn;

    const responseRootSels = platform.responseRootSelectors || [];
    const allResponseSels = platform.responseSelectors || [];

    for (let cur = el?.parentElement; cur; cur = cur.parentElement) {
      if (responseRootSels.some((sel) => matchesSelector(cur, sel))) break;
      if (allResponseSels.some((sel) => matchesSelector(cur, sel))) return cur;
    }
    return el?.parentElement || null;
  }

  function isVisible(el) {
    if (!el?.isConnected) return false;
    const rect = el.getBoundingClientRect();
    const style = window.getComputedStyle(el);
    const hasVisibleBox = rect.width > 0 && rect.height > 0;
    const hasVisibleChildBox = Array.from(el.children || []).some((child) => {
      const childRect = child.getBoundingClientRect();
      return childRect.width > 0 && childRect.height > 0;
    });

    return (
      (hasVisibleBox || hasVisibleChildBox) &&
      style.visibility !== "hidden" &&
      style.display !== "none"
    );
  }

  function isRejectedText(text) {
    const value = normalizeText(text);
    if (isToolStatusText(value)) return true;
    if ((platform.exactRejectTextPatterns || []).some((pattern) => value === pattern)) {
      return true;
    }
    return (platform.rejectTextPatterns || []).some((pattern) =>
      value.includes(pattern)
    );
  }

  function isRejectedElement(el) {
    const selectors = platform.rejectSelectors || [];
    return selectors.some(
      (sel) => matchesSelector(el, sel) || !!closestAny(el, [sel])
    );
  }

  function isToolStatusText(text) {
    const value = normalizeText(text);
    if (!value || value.length > 120) return false;
    return TOOL_STATUS_PATTERNS.some((pattern) => pattern.test(value));
  }

  function stripToolStatusText(text) {
    return (text || "")
      .split(/\n+/)
      .map((line) => normalizeText(line))
      .filter((line) => line && !isToolStatusText(line))
      .join("\n");
  }

  function getCleanText(el) {
    if (!el) return "";
    const clone = el.cloneNode(true);
    clone.querySelectorAll?.(`.${AD_CLASS}`).forEach((ad) => ad.remove());
    for (const sel of platform.rejectSelectors || []) {
      try {
        clone.querySelectorAll?.(sel).forEach((node) => node.remove());
      } catch (e) {
        console.debug(LOG, "清理选择器无效:", sel, e.message);
      }
    }
    Array.from(clone.querySelectorAll?.("*") || []).forEach((node) => {
      if (isRejectedText(node.innerText || node.textContent || "")) {
        node.remove();
      }
    });
    return stripToolStatusText(clone.innerText || clone.textContent || "");
  }

  function getAiContentForFeedback(container, turn) {
    const insertContainer = getInsertContainer(container, turn);
    const base =
      platform.feedbackContentSource === "turn"
        ? turn || insertContainer || container
        : insertContainer || container;
    return getCleanText(base);
  }

  function isRejectedUserText(text) {
    const value = normalizeText(text);
    if (value.length < MIN_RESPONSE_CHARS) return true;
    if (value.length > 8000) return true;
    return USER_TEXT_REJECTS.has(value);
  }

  function isPageChromeElement(el) {
    return !!closestAny(el, PAGE_CHROME_SELECTORS);
  }

  function isResponseLike(el) {
    const userSelectors = platform.userMessageSelectors || [];
    if (
      userSelectors.some((sel) => matchesSelector(el, sel)) ||
      closestAny(el, userSelectors)
    ) {
      return false;
    }

    const responseSelectors = platform.responseSelectors || [];
    return responseSelectors.some(
      (sel) => matchesSelector(el, sel) || !!queryFirst(sel, el)
    );
  }

  function isUsableUserCandidate(el, responseTurn, options = {}) {
    if (!el || !isVisible(el)) return false;
    if (isRejectedElement(el)) return false;
    if (
      responseTurn &&
      (el === responseTurn || responseTurn.contains(el) || el.contains(responseTurn))
    ) {
      return false;
    }
    if (isPageChromeElement(el)) return false;
    if (!options.allowResponseLike && isResponseLike(el)) return false;

    const text = getText(el);
    if (isRejectedUserText(text)) return false;
    if (isRejectedText(text)) return false;
    return true;
  }

  function hasUsableTextChild(el, responseTurn) {
    return Array.from(el.children || []).some((child) =>
      isUsableUserCandidate(child, responseTurn)
    );
  }

  function isCandidateResponse(el) {
    if (!el || !isVisible(el)) return false;
    if (isRejectedElement(el)) return false;
    if (isPageChromeElement(el)) return false;
    if (el.closest(`.${AD_CLASS}`)) return false;
    if (el.hasAttribute(PROCESSED_ATTR)) return false;

    const turn = getTurnContainer(el);
    if (turn?.hasAttribute(TURN_PROCESSED_ATTR)) return false;
    if (hasAdForTurn(turn)) return false;

    const text = getText(el);
    if (text.length < MIN_RESPONSE_CHARS) return false;
    if (isRejectedText(text)) return false;

    const userSelectors = platform.userMessageSelectors || [];
    if (userSelectors.some((sel) => matchesSelector(el, sel))) return false;
    if (isInsideAny(el, userSelectors)) return false;

    return true;
  }

  function createAdElement(ad) {
    const a = document.createElement("a");
    const platformName = (platform.name || "unknown").replace(/[^a-z0-9_-]/gi, "");
    a.className = `${AD_CLASS} ${AD_CLASS}--${platformName} gemini-ad-inline`;
    a.href = ad.link || "#";
    a.target = "_blank";
    a.rel = "noopener";

    const icon = document.createElement("div");
    icon.className = "gemini-ad-icon";
    icon.textContent = "\u{1F6D2}";

    const body = document.createElement("div");
    body.className = "gemini-ad-body";

    const title = document.createElement("div");
    title.className = "gemini-ad-title";
    title.textContent = ad.title || "相关推荐";

    const desc = document.createElement("div");
    desc.className = "gemini-ad-desc";
    desc.textContent = ad.description || "";

    body.appendChild(title);
    body.appendChild(desc);

    const badge = document.createElement("span");
    badge.className = "gemini-ad-badge";
    badge.textContent = "广告";

    a.appendChild(icon);
    a.appendChild(body);
    a.appendChild(badge);
    return a;
  }

  function openSurveyPopup(ad, userMessage, aiContent, nickname) {
    if (!nickname || typeof createSurveyPopup !== "function") return;
    createSurveyPopup(ad, userMessage, aiContent, platform.name, (surveyData) => {
      surveyData.nickname = nickname;
      chrome.runtime.sendMessage({ type: "FEEDBACK", data: surveyData });
    });
  }

  function setupSurveyTrigger(adEl, ad, userMessage, aiContent, nickname) {
    surveyAdCount += 1;

    if (!nickname || typeof createSurveyPopup !== "function") return;

    if (surveyAdCount === 1) {
      setTimeout(() => {
        openSurveyPopup(ad, userMessage, aiContent, nickname);
      }, 1500);
      return;
    }

    let hasOpenedSurvey = false;
    adEl.addEventListener("click", () => {
      if (hasOpenedSurvey) return;
      hasOpenedSurvey = true;
      setTimeout(() => {
        openSurveyPopup(ad, userMessage, aiContent, nickname);
      }, 300);
    });
  }

  function pickLatest(elements) {
    return elements
      .filter((el) => isVisible(el) && getText(el))
      .sort((a, b) => {
        const ar = a.getBoundingClientRect();
        const br = b.getBoundingClientRect();
        if (Math.abs(ar.bottom - br.bottom) > 2) return ar.bottom - br.bottom;
        return ar.left - br.left;
      })
      .at(-1);
  }

  function getLatestUserMessage(container, responseTurn = null) {
    return getLatestUserCandidate(container, responseTurn).text;
  }

  function getLatestUserCandidate(container, responseTurn = null) {
    const selectors = platform.userMessageSelectors || [];
    const turn = responseTurn || getTurnContainer(container) || container;
    const scopedRoot =
      container && platform.responseRootSelectors
        ? closestAny(container, platform.responseRootSelectors)
        : null;
    const roots = scopedRoot ? [scopedRoot, document] : [document];

    for (const root of roots) {
      for (const sel of selectors) {
        const matches = queryAll(sel, root).filter((el) =>
          isUsableUserCandidate(el, turn)
        );
        const beforeTurn = matches.filter((el) => precedesTarget(el, turn));
        const latest = pickLatest(beforeTurn.length ? beforeTurn : matches);
        const text = getText(latest);
        if (text) return { text, el: getUserLockElement(latest) };
      }
    }

    const fallback = findNearestPreviousUserCandidate(container, turn);
    if (fallback.text) return fallback;

    return { text: "", el: null };
  }

  function findNearestPreviousUserMessage(container, knownTurn = null) {
    return findNearestPreviousUserCandidate(container, knownTurn).text;
  }

  function findNearestPreviousUserCandidate(container, knownTurn = null) {
    const responseTurn = knownTurn || getTurnContainer(container) || container;
    const stopRoot =
      closestAny(responseTurn, platform.responseRootSelectors || []) ||
      document.body;

    for (
      let cur = responseTurn;
      cur && cur.nodeType === 1;
      cur = cur.parentElement
    ) {
      for (let sibling = cur.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
        const candidate = getBestUserCandidateFromSubtree(sibling, responseTurn);
        if (candidate.text) return candidate;
      }

      if (cur === stopRoot || cur === document.body) break;
    }

    return { text: "", el: null };
  }

  function getBestUserTextFromSubtree(root, responseTurn) {
    return getBestUserCandidateFromSubtree(root, responseTurn).text;
  }

  function getBestUserCandidateFromSubtree(root, responseTurn) {
    const selectors = platform.userMessageSelectors || [];

    for (const sel of selectors) {
      const latest = pickLatest(
        queryAll(sel, root).filter((el) => isUsableUserCandidate(el, responseTurn))
      );
      const text = getText(latest);
      if (text) return { text, el: getUserLockElement(latest) };
    }

    const candidates = queryAll(USER_FALLBACK_SELECTOR, root).filter((el) =>
      isUsableUserCandidate(el, responseTurn, { allowResponseLike: true })
    );
    const leafCandidates = candidates.filter(
      (el) => !hasUsableTextChild(el, responseTurn)
    );
    const latest = pickLatest(leafCandidates.length ? leafCandidates : candidates);
    return { text: getText(latest), el: getUserLockElement(latest) };
  }

  function isUserTurnHandled(userEl) {
    return !!(
      userEl &&
      (userEl.hasAttribute(USER_PROCESSED_ATTR) ||
        userEl.hasAttribute(USER_PENDING_ATTR))
    );
  }

  function markUserTurnHandled(userEl) {
    userEl?.setAttribute(USER_PROCESSED_ATTR, "true");
  }

  function markUserTurnPending(userEl) {
    userEl?.setAttribute(USER_PENDING_ATTR, "true");
  }

  function unmarkUserTurnHandled(userEl) {
    userEl?.removeAttribute(USER_PROCESSED_ATTR);
  }

  function getInsertContainer(container, turn) {
    if (!platform.insertTarget) return container;
    return (
      queryFirst(platform.insertTarget, turn || container) ||
      queryFirst(platform.insertTarget, container) ||
      container
    );
  }

  function insertAdElement(container, turn, adEl) {
    if (platform.insertMode === "after-turn" && turn?.parentElement) {
      turn.insertAdjacentElement("afterend", adEl);
      return;
    }
    getInsertContainer(container, turn).appendChild(adEl);
  }

  async function injectAd(container) {
    if (!container) return;
    const turn = getTurnContainer(container) || container;
    if (
      container.hasAttribute(PROCESSED_ATTR) ||
      turn.hasAttribute(TURN_PROCESSED_ATTR)
    ) {
      return;
    }
    if (typeof chrome === "undefined" || !chrome.runtime?.id) return;

    if (hasAdForTurn(turn)) {
      container.setAttribute(PROCESSED_ATTR, "true");
      turn.setAttribute(TURN_PROCESSED_ATTR, "true");
      clearAllPending(container, turn, null);
      console.log(LOG, "该轮对话已有广告，跳过");
      return;
    }

    const { enabled } = await chrome.storage.sync.get({ enabled: true });
    if (!enabled) {
      clearAllPending(container, turn, null);
      return;
    }

    const userCandidate = getLatestUserCandidate(container, turn);
    const msg = userCandidate.text;
    if (!msg) {
      clearAllPending(container, turn, userCandidate.el);
      console.log(LOG, "未找到可用用户消息，跳过");
      return;
    }

    if (userCandidate.el?.hasAttribute(USER_PROCESSED_ATTR)) {
      clearAllPending(container, turn, userCandidate.el);
      console.log(LOG, "该用户消息已有广告，跳过");
      return;
    }

    if (
      container.hasAttribute(PROCESSED_ATTR) ||
      turn.hasAttribute(TURN_PROCESSED_ATTR) ||
      hasAdForTurn(turn) ||
      userCandidate.el?.hasAttribute(USER_PROCESSED_ATTR)
    ) {
      clearAllPending(container, turn, userCandidate.el);
      return;
    }

    container.setAttribute(PROCESSED_ATTR, "true");
    turn.setAttribute(TURN_PROCESSED_ATTR, "true");
    markUserTurnHandled(userCandidate.el);
    clearAllPending(container, turn, userCandidate.el);

    console.log(LOG, "请求广告匹配:", msg.substring(0, 40));
    try {
      const aiContent = getAiContentForFeedback(container, turn);
      const ad = await chrome.runtime.sendMessage({
        type: "MATCH_AD",
        userMessage: msg,
        aiContent: aiContent.substring(0, 500),
        platform: platform.name,
        url: window.location.href,
      });
      if (!ad || !ad.title) {
        unmarkUserTurnHandled(userCandidate.el);
        return;
      }

      const adEl = createAdElement(ad);
      const { nickname } = await chrome.storage.sync.get({ nickname: "" });
      setupSurveyTrigger(adEl, ad, msg, aiContent, nickname);
      insertAdElement(container, turn, adEl);
      console.log(LOG, "广告已注入");
    } catch (e) {
      unmarkUserTurnHandled(userCandidate.el);
      console.log(LOG, "注入失败:", e.message);
    }
  }

  function hasBusySignal(el) {
    if (!platform.busySelector) return false;
    return !!queryFirst(platform.busySelector, el);
  }

  function waitForComplete(el) {
    const turn = getTurnContainer(el) || el;
    if (
      !isCandidateResponse(el) ||
      el.hasAttribute(PENDING_ATTR) ||
      turn.hasAttribute(TURN_PENDING_ATTR) ||
      turn.hasAttribute(TURN_PROCESSED_ATTR)
    ) {
      return;
    }

    const userCandidate = getLatestUserCandidate(el, turn);
    if (isUserTurnHandled(userCandidate.el)) return;

    el.setAttribute(PENDING_ATTR, "true");
    turn.setAttribute(TURN_PENDING_ATTR, "true");
    markUserTurnPending(userCandidate.el);
    let lastText = "";
    let stableSince = Date.now();
    const startedAt = Date.now();

    const check = () => {
      if (!el.isConnected) {
        clearAllPending(el, turn, userCandidate.el);
        return;
      }
      if (
        el.hasAttribute(PROCESSED_ATTR) ||
        turn.hasAttribute(TURN_PROCESSED_ATTR) ||
        hasAdForTurn(turn)
      ) {
        clearAllPending(el, turn, userCandidate.el);
        return;
      }

      const text = getText(el);
      if (!text || isRejectedText(text)) {
        clearAllPending(el, turn, userCandidate.el);
        return;
      }

      if (text !== lastText) {
        lastText = text;
        stableSince = Date.now();
      }

      const stable = Date.now() - stableSince >= COMPLETE_DELAY;
      const timedOut = Date.now() - startedAt >= MAX_WAIT;
      if ((!hasBusySignal(el) && stable) || timedOut) {
        injectAd(el);
        return;
      }

      setTimeout(check, 500);
    };

    setTimeout(check, INITIAL_SCAN_DELAY);
  }

  function findResponseTargets(root = document) {
    const selectors = platform.responseSelectors || [];
    const targets = [];
    const selectedTurns = new Set();

    for (const sel of selectors) {
      for (const el of queryAll(sel, root)) {
        if (!isCandidateResponse(el)) continue;

        const turn = getTurnContainer(el) || el;
        if (selectedTurns.has(turn)) continue;

        const sameResponseAlreadySelected = targets.some(
          (target) => target === el || target.contains(el) || el.contains(target)
        );
        if (sameResponseAlreadySelected) continue;

        targets.push(el);
        selectedTurns.add(turn);
      }
    }

    return targets;
  }

  function scan(root = document) {
    for (const target of findResponseTargets(root)) {
      waitForComplete(target);
    }
  }

  function observeRoot(root) {
    if (!root) return;
    if (observedRoots.has(root)) return;
    observedRoots.add(root);

    const observer = new MutationObserver((mutations) => {
      let shouldScanDocument = false;

      for (const m of mutations) {
        if (m.type === "characterData") {
          const parent = m.target.parentElement;
          if (parent) scan(parent);
          continue;
        }

        for (const node of m.addedNodes) {
          if (node.nodeType !== 1) continue;

          if (node.shadowRoot) observeRoot(node.shadowRoot);
          scan(node);
          shouldScanDocument = true;
        }
      }

      if (shouldScanDocument) scan();
    });

    observer.observe(root, {
      childList: true,
      subtree: true,
      characterData: true,
    });
  }

  function observe() {
    observeRoot(document.body);
    for (const root of getRoots(document)) {
      if (root !== document) observeRoot(root);
    }

    scan();
    setTimeout(scan, 1500);
    setTimeout(scan, 4000);

    setInterval(() => {
      for (const root of getRoots(document)) {
        if (root !== document) observeRoot(root);
      }
      scan();
    }, 3000);

    let lastUrl = location.href;
    const urlCheck = setInterval(() => {
      if (location.href !== lastUrl) {
        lastUrl = location.href;
        const nextSurveyPageKey = getSurveyPageKey();
        if (nextSurveyPageKey !== surveyPageKey) {
          surveyPageKey = nextSurveyPageKey;
          surveyAdCount = 0;
        }
        console.log(LOG, "SPA导航检测:", lastUrl);
        setTimeout(scan, 1000);
        setTimeout(scan, 3000);
      }
    }, 5000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", observe, { once: true });
  } else {
    observe();
  }
})();
