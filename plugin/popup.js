const DEFAULT_SERVER = "http://117.72.74.27";
const DEFAULT_AD_STYLE = "native-link";
const STYLE_LABELS = {
  "native-link": "AI回复末尾文字链",
  card: "独立广告卡片",
};

document.addEventListener("DOMContentLoaded", async () => {
  const { nickname, serverUrl, enabled, adStyle } = await chrome.storage.sync.get({
    nickname: "",
    serverUrl: DEFAULT_SERVER,
    enabled: true,
    adStyle: DEFAULT_AD_STYLE,
  });

  if (nickname) {
    showSettings(nickname, enabled, adStyle);
  } else {
    showLogin();
  }

  // Navigation
  document.getElementById("toRegister").addEventListener("click", showRegister);
  document.getElementById("toLogin").addEventListener("click", showLogin);

  // Login
  document.getElementById("loginBtn").addEventListener("click", async () => {
    const nick = document.getElementById("loginNick").value.trim();
    const pwd = document.getElementById("loginPwd").value;
    if (!nick || !pwd) return showMsg("loginMsg", "请填写所有字段", true);
    try {
      const { serverUrl } = await chrome.storage.sync.get({ serverUrl: DEFAULT_SERVER });
      const resp = await fetch(`${serverUrl}/api/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nickname: nick, password: pwd }),
      });
      if (!resp.ok) {
        const err = await resp.json();
        return showMsg("loginMsg", err.detail || "登录失败", true);
      }
      const data = await resp.json();
      const assignedAdStyle = normalizeAdStyle(data.ad_style);
      await chrome.storage.sync.set({ nickname: nick, adStyle: assignedAdStyle });
      showSettings(nick, true, assignedAdStyle);
    } catch (e) {
      showMsg("loginMsg", "无法连接服务器", true);
    }
  });

  // Register
  document.getElementById("regBtn").addEventListener("click", async () => {
    const fields = {
      nickname: document.getElementById("regNick").value.trim(),
      password: document.getElementById("regPwd").value,
      gender: document.getElementById("regGender").value,
      age_range: document.getElementById("regAge").value,
      education: document.getElementById("regEdu").value,
      occupation: document.getElementById("regOcc").value,
    };
    if (Object.values(fields).some((v) => !v)) return showMsg("regMsg", "请填写所有字段", true);
    try {
      const { serverUrl } = await chrome.storage.sync.get({ serverUrl: DEFAULT_SERVER });
      const resp = await fetch(`${serverUrl}/api/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(fields),
      });
      if (!resp.ok) {
        const err = await resp.json();
        return showMsg("regMsg", err.detail || "注册失败", true);
      }
      const data = await resp.json();
      const assignedAdStyle = normalizeAdStyle(data.ad_style);
      await chrome.storage.sync.set({
        nickname: fields.nickname,
        adStyle: assignedAdStyle,
      });
      showSettings(fields.nickname, true, assignedAdStyle);
    } catch (e) {
      showMsg("regMsg", "无法连接服务器", true);
    }
  });

  document.getElementById("enabled").addEventListener("change", () => {
    updateEnabledStatus(document.getElementById("enabled").checked);
  });

  // Save settings
  document.getElementById("saveBtn").addEventListener("click", async () => {
    try {
      const enabled = document.getElementById("enabled").checked;
      await chrome.storage.sync.set({ enabled });
      window.close();
    } catch (e) {
      showMsg("settingsMsg", "保存失败，请重试", true);
    }
  });

  // Logout
  document.getElementById("logoutBtn").addEventListener("click", async () => {
    await chrome.storage.sync.remove(["nickname", "adStyle"]);
    showLogin();
  });
});

function showLogin() {
  document.getElementById("loginView").classList.remove("hidden");
  document.getElementById("registerView").classList.add("hidden");
  document.getElementById("settingsView").classList.add("hidden");
}

function showRegister() {
  document.getElementById("loginView").classList.add("hidden");
  document.getElementById("registerView").classList.remove("hidden");
  document.getElementById("settingsView").classList.add("hidden");
}

function showSettings(nick, enabled, adStyle = DEFAULT_AD_STYLE) {
  document.getElementById("loginView").classList.add("hidden");
  document.getElementById("registerView").classList.add("hidden");
  document.getElementById("settingsView").classList.remove("hidden");
  document.getElementById("currentUser").textContent = nick;
  document.getElementById("enabled").checked = enabled;
  updateEnabledStatus(enabled);
  updateAdStyleHelp(adStyle);
}

function updateEnabledStatus(enabled) {
  const el = document.getElementById("enabledStatus");
  if (!el) return;
  el.textContent = enabled
    ? "已开启，将在AI回复后展示相关广告。"
    : "已关闭，不会在AI回复后展示广告。";
}

function updateAdStyleHelp(adStyle) {
  const normalized = normalizeAdStyle(adStyle);
  const label = document.getElementById("adStyleLabel");
  if (label) label.textContent = STYLE_LABELS[normalized] || STYLE_LABELS[DEFAULT_AD_STYLE];

  const el = document.getElementById("adStyleHelp");
  if (!el) return;
  el.textContent = normalized === "card"
    ? "你被分配到独立广告卡片组；该分组由注册顺序自动决定，登录后保持不变。"
    : "你被分配到AI回复末尾文字链组；该分组由注册顺序自动决定，登录后保持不变。";
}

function normalizeAdStyle(adStyle) {
  return adStyle === "card" ? "card" : DEFAULT_AD_STYLE;
}

function showMsg(id, text, isErr) {
  const el = document.getElementById(id);
  if (!el) return;
  // Find or create msg element
  let msg = el.querySelector(".msg") || el;
  if (el.classList.contains("msg")) msg = el;
  msg.textContent = text;
  msg.className = "msg " + (isErr ? "err" : "ok");
  setTimeout(() => { msg.className = "msg"; }, 3000);
}
