import json
import random
import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from openai import OpenAI

app = FastAPI()
load_dotenv()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY", "")
MODELSCOPE_API_KEY = os.getenv("MODELSCOPE_API_KEY", "")

client_zhipu = OpenAI(
    base_url="https://open.bigmodel.cn/api/paas/v4",
    api_key=ZHIPU_API_KEY,
)

client_ms = OpenAI(
    base_url="https://api-inference.modelscope.cn/v1",
    api_key=MODELSCOPE_API_KEY,
)

with open("ads_database.json", "r", encoding="utf-8") as f:
    ADS_DB = json.load(f)

CATEGORIES = sorted(set(a["category"] for a in ADS_DB))
TOP_CATEGORIES = sorted(set(c.split("-")[0] for c in CATEGORIES))
CAT_BY_TOP = {}
for c in CATEGORIES:
    top = c.split("-")[0]
    CAT_BY_TOP.setdefault(top, []).append(c)

STYLE_PROMPTS = {
    "formal": "你是一个专业、正式的AI助手。使用书面语，措辞严谨，语气礼貌但保持距离感。",
    "friendly": "你是一个热情友好的AI助手。语气亲切自然，像朋友聊天一样，适当使用口语化表达。",
    "humorous": "你是一个幽默风趣的AI助手。回答中适当加入俏皮话和轻松的比喻，让对话有趣味性。",
}


class ChatRequest(BaseModel):
    messages: list[dict]
    style: str = "friendly"
    session_id: str = ""


class ChatResponse(BaseModel):
    reply: str
    ad: dict | None = None
    style: str = ""


def match_ad(conversation_text: str, user_msg: str) -> dict | None:
    top_cats_str = "、".join(TOP_CATEGORIES)
    intent_resp = client_ms.chat.completions.create(
        model="deepseek-ai/DeepSeek-V3.2",
        messages=[
            {"role": "system", "content": f"你是意图分类器。根据用户对话内容，从以下大类中选择1-2个最相关的：{top_cats_str}\n只输出品类名称，逗号分隔，不要其他内容。"},
            {"role": "user", "content": user_msg},
        ],
    )
    top_picks = [t.strip() for t in intent_resp.choices[0].message.content.split(",") if t.strip() in TOP_CATEGORIES]

    if not top_picks:
        return random.choice(ADS_DB)

    sub_cats = []
    for tp in top_picks:
        sub_cats.extend(CAT_BY_TOP.get(tp, []))

    sub_cats_str = "、".join(sub_cats)
    sub_resp = client_ms.chat.completions.create(
        model="deepseek-ai/DeepSeek-V3.2",
        messages=[
            {"role": "system", "content": f"你是精准意图分类器。根据用户需求，从以下子品类中选择1个最相关的：{sub_cats_str}\n只输出一个品类名称，不要其他内容。"},
            {"role": "user", "content": user_msg},
        ],
    )
    sub_pick = sub_resp.choices[0].message.content.strip()

    candidates = [a for a in ADS_DB if a["category"] == sub_pick]
    if not candidates:
        candidates = [a for a in ADS_DB if any(tp in a["category"] for tp in top_picks)]
    if not candidates:
        candidates = ADS_DB

    chosen = random.choice(candidates)
    return {k: v for k, v in chosen.items() if k != "keywords"}


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    style = req.style if req.style in STYLE_PROMPTS else "friendly"
    system_msg = STYLE_PROMPTS[style]

    messages = [{"role": "system", "content": system_msg}] + req.messages

    response = client_zhipu.chat.completions.create(
        model="glm-4.7-flash",
        messages=messages,
    )
    reply = response.choices[0].message.content

    conversation_text = " ".join(m.get("content", "") for m in req.messages) + " " + reply
    user_msg = req.messages[-1].get("content", "") if req.messages else ""
    ad = match_ad(conversation_text, user_msg)

    if ad:
        user_need = req.messages[-1].get("content", "") if req.messages else ""
        ad_copy = client_zhipu.chat.completions.create(
            model="glm-4.7-flash",
            messages=[{"role": "system", "content": "你是广告文案撰写专家。根据用户需求和商品方向，生成一个吸引人的广告标题和副标题。只输出JSON格式：{\"title\":\"...\",\"description\":\"...\"}。标题不超过15字，副标题不超过30字。不要输出其他内容。"}, {"role": "user", "content": f"用户需求：{user_need}\n商品方向：{ad['category']}"}],
        )
        try:
            import re
            raw = ad_copy.choices[0].message.content
            match = re.search(r'\{[^}]+\}', raw)
            if match:
                copy = json.loads(match.group())
                ad["title"] = copy.get("title", ad["title"])
                ad["description"] = copy.get("description", ad["description"])
        except Exception:
            pass

    return ChatResponse(reply=reply, ad=ad, style=style)


@app.get("/")
async def index():
    return FileResponse("static/index.html")


app.mount("/static", StaticFiles(directory="static"), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

