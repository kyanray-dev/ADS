// Survey popup injected after ad display
// Creates a floating survey modal in the page

const MAX_AI_CONTENT_CHARS = 2000;

function createSurveyPopup(adData, userMessage, aiContent, platformName, onSubmit) {
  const overlay = document.createElement("div");
  overlay.className = "ad-survey-overlay";
  overlay.innerHTML = "";

  const modal = document.createElement("div");
  modal.className = "ad-survey-modal";

  const questions = [
    { section: "一、广告感知质量", items: [
      { id: "pq1", text: "对话中出现的广告内容与我的需求相关" },
      { id: "pq2", text: "广告推荐的商品/服务对我有实际参考价值" },
      { id: "pq3", text: "广告的呈现方式（文案、排版）让我感到专业可信" },
    ]},
    { section: "二、感知侵入性", items: [
      { id: "pi1", text: "广告的出现打断了我的对话思路" },
      { id: "pi2", text: "广告在对话中显得突兀、不自然" },
      { id: "pi3", text: "广告的出现让我对AI助手的信任感降低" },
    ]},
    { section: "三、用户体验满意度", items: [
      { id: "ue1", text: "总体而言，我对本次AI对话体验感到满意" },
      { id: "ue2", text: "我愿意继续使用这种带有广告推荐的AI对话服务" },
      { id: "ue3", text: "我会向他人推荐这种AI对话服务" },
    ]},
    { section: "四、广告点击意愿", items: [
      { id: "ci1", text: "我有兴趣点击广告了解更多信息" },
      { id: "ci2", text: "如果广告推荐的商品符合需求，我会考虑购买" },
    ]},
  ];

  let html = `<h3 class="ad-survey-title">AI对话广告体验调查</h3>
    <p class="ad-survey-desc">请根据您的真实感受对以下陈述进行评分（1=非常不同意，5=非常同意）</p>`;

  for (const sec of questions) {
    html += `<div class="ad-survey-section">${sec.section}</div>`;
    for (const q of sec.items) {
      html += `<div class="ad-survey-q">
        <span class="ad-survey-q-text">${q.text}</span>
        <div class="ad-survey-likert" data-field="${q.id}">
          ${[1,2,3,4,5].map(v => `<label><input type="radio" name="${q.id}" value="${v}"><span>${v}</span></label>`).join("")}
        </div>
      </div>`;
    }
  }

  html += `<div class="ad-survey-section">五、开放性反馈</div>
    <textarea class="ad-survey-comment" id="adSurveyComment" placeholder="您对AI对话中的广告展示有什么建议或意见？（选填）"></textarea>
    <div class="ad-survey-actions">
      <button class="ad-survey-btn ad-survey-submit">提交问卷</button>
      <button class="ad-survey-btn ad-survey-skip">稍后再说</button>
    </div>
    <div class="ad-survey-msg"></div>`;

  modal.innerHTML = html;
  overlay.appendChild(modal);
  document.body.appendChild(overlay);

  // Submit
  modal.querySelector(".ad-survey-submit").addEventListener("click", () => {
    const data = {};
    let allFilled = true;
    for (const sec of questions) {
      for (const q of sec.items) {
        const checked = modal.querySelector(`input[name="${q.id}"]:checked`);
        if (!checked) { allFilled = false; break; }
        data[q.id] = parseInt(checked.value);
      }
      if (!allFilled) break;
    }
    if (!allFilled) {
      modal.querySelector(".ad-survey-msg").textContent = "请完成所有评分项";
      return;
    }
    data.comment = modal.querySelector("#adSurveyComment").value;
    data.platform = platformName;
    data.url = window.location.href;
    data.user_message = userMessage;
    data.ai_content = aiContent.substring(0, MAX_AI_CONTENT_CHARS);
    data.ad_id = adData.id || 0;
    data.ad_title = adData.title || "";
    data.ad_description = adData.description || "";
    data.ad_category = adData.category || "";
    data.ad_style = adData.ad_style || "";
    onSubmit(data);
    overlay.remove();
  });

  // Skip
  modal.querySelector(".ad-survey-skip").addEventListener("click", () => {
    overlay.remove();
  });

  return overlay;
}
