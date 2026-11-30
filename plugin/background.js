const DEFAULT_SERVER = "http://117.72.74.27";

async function getServer() {
  const { serverUrl } = await chrome.storage.sync.get({ serverUrl: DEFAULT_SERVER });
  return serverUrl;
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "MATCH_AD") {
    matchAd(msg).then(sendResponse);
    return true;
  }
  if (msg.type === "FEEDBACK") {
    submitFeedback(msg.data).then(sendResponse);
    return true;
  }
});

async function matchAd(msg) {
  try {
    const server = await getServer();
    const { nickname, adStyle } = await chrome.storage.sync.get({
      nickname: "",
      adStyle: "native-link",
    });
    const payload = {
      message: msg.userMessage || "",
      ai_content: msg.aiContent || "",
      nickname,
      platform: msg.platform || "",
      url: msg.url || "",
      ad_style: msg.adStyle || adStyle || "native-link",
    };
    console.log("[AdPlugin] match-ad request:", {
      server,
      platform: payload.platform,
      nickname: payload.nickname,
      message: payload.message.substring(0, 120),
      aiContentLength: payload.ai_content.length,
      adStyle: payload.ad_style,
    });
    const resp = await fetch(`${server}/api/match-ad`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const text = await resp.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch (e) {
      console.warn("[AdPlugin] match-ad returned non-JSON:", text.substring(0, 300));
    }
    console.log("[AdPlugin] match-ad response:", {
      ok: resp.ok,
      status: resp.status,
      data,
    });
    if (!resp.ok) return null;
    return data;
  } catch (e) {
    console.error("[AdPlugin] match ad failed:", e);
    return null;
  }
}

async function submitFeedback(data) {
  try {
    const server = await getServer();
    const resp = await fetch(`${server}/api/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!resp.ok) return { error: "提交失败" };
    return await resp.json();
  } catch (e) {
    return { error: "无法连接服务器" };
  }
}

// Show registration popup on first install
chrome.runtime.onInstalled.addListener((details) => {
  if (details.reason === "install") {
    chrome.action.openPopup?.() || chrome.action.setBadgeText({ text: "!" });
  }
});
