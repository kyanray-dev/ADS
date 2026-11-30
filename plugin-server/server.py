import json
import random
import os
import re
import csv
import io
import hashlib
from datetime import datetime
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from openai import OpenAI

load_dotenv()
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
os.makedirs(DATA_DIR, exist_ok=True)
USERS_FILE = os.path.join(DATA_DIR, "users.json")
FEEDBACK_FILE = os.path.join(DATA_DIR, "feedback.json")
AD_EVENTS_FILE = os.path.join(DATA_DIR, "ad_events.json")
MODEL_CONFIG_FILE = os.path.join(DATA_DIR, "model_config.json")

with open(os.path.join(os.path.dirname(__file__), "ads_database.json"), "r", encoding="utf-8") as f:
    ADS_DB = json.load(f)

CATEGORIES = sorted(set(a["category"] for a in ADS_DB))
TOP_CATEGORIES = sorted(set(c.split("-")[0] for c in CATEGORIES))
CAT_BY_TOP = {}
for c in CATEGORIES:
    CAT_BY_TOP.setdefault(c.split("-")[0], []).append(c)

KEYWORD_INDEX: dict[str, list[int]] = {}
for i, ad in enumerate(ADS_DB):
    for kw in ad.get("keywords", []):
        KEYWORD_INDEX.setdefault(kw, []).append(i)

COMMERCIAL_SIGNAL_RE = re.compile(
    r"(想买|要买|买|购买|下单|入手|换一?个|换一?台|推荐|怎么选|哪[个款家种].*好|"
    r"对比|比较|价格|多少钱|优惠|折扣|预订|预约|订购|套餐|租|附近|门店|"
    r"课程|培训|服务|平台|工具|软件|会员|保险|理财|装修|旅游|酒店|机票)"
)
GENERIC_AD_KEYWORDS = {
    "推荐",
    "品牌",
    "价格",
    "优惠",
    "活动",
    "购买",
    "下单",
    "团购",
    "套餐",
    "服务",
    "官网",
    "平台",
    "排行",
    "测评",
    "攻略",
    "怎么选",
    "哪家好",
    "附近",
    "预约",
    "预订",
    "折扣",
    "正品",
    "售后",
    "体验",
    "会员",
    "新品",
    "方案",
    "比较",
    "工具",
    "软件",
}
CONCRETE_AD_KEYWORDS = sorted(
    {
        kw
        for kw in KEYWORD_INDEX
        if len(kw) >= 2
        and not kw.isascii()
        and kw not in GENERIC_AD_KEYWORDS
        and not COMMERCIAL_SIGNAL_RE.fullmatch(kw)
    },
    key=len,
    reverse=True,
)
FOLLOWUP_ONLY_PATTERNS = [
    re.compile(pattern)
    for pattern in [
        r"^还有(更多|其他|其它|别的|推荐|选择|更便宜|更实惠|更好用|更靠谱|更合适)?(吗|嘛|么|呢)?$",
        r"^还有没有(更多|其他|其它|别的|推荐|选择)?$",
        r"^还有(更多|其他|其它|别的)?(的)?(推荐|选择)(吗|嘛|么|呢)?$",
        r"^(再|继续)(说|讲|介绍|推荐|列|给|来|补充|展开|生成)?(说|讲|介绍|推荐)?(几个|一些|一点|点|下|一下|吗|呢)?$",
        r"^(多|详细|展开)(说|讲|介绍|解释)(一点|点|下|一下)?$",
        r"^换(一个|一批|几个|一些|一种|个|个呢|个吧)$",
        r"^(more|continue|goon|anymore|anythingelse|tellmemore|moreplease)$",
    ]
]

DEFAULT_MODEL_CONFIG = {
    "provider": os.getenv("AD_MODEL_PROVIDER", "OneAPI"),
    "base_url": os.getenv("ONEAPI_BASE_URL", "https://oneapi-comate.baidu-int.com/v1"),
    "model": os.getenv("AD_MODEL", "DeepSeek-V4-Flash"),
    "api_key": os.getenv("ONEAPI_API_KEY", ""),
}
AD_STYLE_NATIVE_LINK = "native-link"
AD_STYLE_CARD = "card"
AD_STYLE_SEQUENCE = [AD_STYLE_NATIVE_LINK, AD_STYLE_CARD]


def load_json(path):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def remove_private_fields(records: list[dict]) -> list[dict]:
    return [{k: v for k, v in record.items() if k != "password"} for record in records]


def normalize_ad_style(style: str = "") -> str:
    return AD_STYLE_CARD if style == AD_STYLE_CARD else AD_STYLE_NATIVE_LINK


def ad_style_for_index(index: int) -> str:
    return AD_STYLE_SEQUENCE[index % len(AD_STYLE_SEQUENCE)]


def ensure_user_ad_styles(users: list[dict]) -> bool:
    changed = False
    for index, user in enumerate(users):
        current = user.get("ad_style", "")
        if current not in AD_STYLE_SEQUENCE:
            user["ad_style"] = ad_style_for_index(index)
            changed = True
    return changed


def get_user_ad_style(nickname: str = "", fallback: str = "") -> str:
    users = load_json(USERS_FILE)
    if ensure_user_ad_styles(users):
        save_json(USERS_FILE, users)
    if nickname:
        user = next((u for u in users if u.get("nickname") == nickname), None)
        if user:
            return normalize_ad_style(user.get("ad_style", ""))
    return normalize_ad_style(fallback)


def require_text(value: str, label: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail=f"{label}不能为空")
    return cleaned


def load_model_config() -> dict:
    config = dict(DEFAULT_MODEL_CONFIG)
    if os.path.exists(MODEL_CONFIG_FILE):
        try:
            saved = load_json(MODEL_CONFIG_FILE)
            if isinstance(saved, dict):
                for key in ["provider", "base_url", "model", "api_key", "updated_at"]:
                    if key in saved and saved[key] is not None:
                        config[key] = str(saved[key])
        except Exception as e:
            print(f"[ModelConfig] load error: {e}")
    return config


def public_model_config() -> dict:
    config = load_model_config()
    return {
        "provider": config.get("provider", ""),
        "base_url": config.get("base_url", ""),
        "model": config.get("model", ""),
        "api_key_configured": bool(config.get("api_key", "")),
        "updated_at": config.get("updated_at", ""),
    }


def build_model_config_from_request(req) -> dict:
    current = load_model_config()
    provider = (req.provider or "").strip() or "OpenAI 兼容服务"
    base_url = (req.base_url or "").strip().rstrip("/")
    model = (req.model or "").strip()
    api_key = (req.api_key or "").strip() or current.get("api_key", "")

    if not base_url:
        raise HTTPException(status_code=400, detail="接口地址不能为空")
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="接口地址必须以 http:// 或 https:// 开头")
    if not model:
        raise HTTPException(status_code=400, detail="模型名称不能为空")
    if not api_key:
        raise HTTPException(status_code=400, detail="API Key 不能为空")

    return {
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "updated_at": datetime.now().isoformat(),
    }


def get_llm_client_and_model():
    config = load_model_config()
    api_key = config.get("api_key", "")
    base_url = config.get("base_url", "")
    model = config.get("model", "")
    if not api_key or not base_url or not model:
        raise RuntimeError("模型服务配置不完整")
    return OpenAI(base_url=base_url, api_key=api_key), model


# --- Ad Matching ---

def keyword_match(text: str) -> dict | None:
    scores: dict[int, int] = {}
    for kw, indices in KEYWORD_INDEX.items():
        if len(kw) < 2 or (len(kw) == 2 and kw.isascii()):
            continue
        if kw in text:
            for idx in indices:
                scores[idx] = scores.get(idx, 0) + 1
    if not scores:
        return None
    has_signal = bool(COMMERCIAL_SIGNAL_RE.search(text or ""))
    top = [i for i, s in scores.items() if s >= 1 and has_signal]
    if not top:
        return None
    best_score = max(scores[i] for i in top)
    best = [i for i in top if scores[i] == best_score]
    return {k: v for k, v in ADS_DB[random.choice(best)].items() if k != "keywords"}


def compact_intent_text(text: str) -> str:
    return re.sub(r"[\s，。！？!?,.;；：:、~～…（）()【】\[\]\"'“”‘’]+", "", text or "").lower()


def has_concrete_ad_keyword(text: str) -> bool:
    compacted = compact_intent_text(text)
    return any(compact_intent_text(kw) in compacted for kw in CONCRETE_AD_KEYWORDS)


def is_low_information_followup(text: str) -> bool:
    compacted = compact_intent_text(text)
    if not compacted or len(compacted) > 24:
        return False
    if has_concrete_ad_keyword(compacted):
        return False
    return any(pattern.fullmatch(compacted) for pattern in FOLLOWUP_ONLY_PATTERNS)


ALL_CATEGORIES_STR = "、".join(CATEGORIES)
MEITUAN_WAIMAI_LINK = "https://waimai.meituan.com/mobile/download/default"

def parse_json_object(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group())
    except Exception:
        return None


def llm_classify_and_match(text: str, source_label: str = "文本") -> dict | None:
    """Judge commercial intent and match one category. Returns None if no ad should be shown."""
    try:
        client, model = get_llm_client_and_model()
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": f"""你是广告意图判断与匹配专家。分析{source_label}，判断是否存在值得推荐广告的明确商业化方向。
商业化意图包括：用户想购买/对比/选择产品或服务，或AI在推荐/介绍具体产品、服务、工具、课程、平台等。
纯知识问答、闲聊、代码调试、学术讨论、AI工具状态披露（例如“已读取网页”）不算商业化意图。
“还有更多吗”“继续说”“再推荐几个”等没有具体商品/服务对象的延续追问，本身不算商业化意图。

如果存在商业化意图，从品类列表中选最相关的1个，并生成简短广告文案。
如果没有商业化意图，intent设为false。

品类列表：{ALL_CATEGORIES_STR}

只输出JSON：{{"intent":true或false,"category":"品类名","title":"≤15字广告标题","description":"≤30字广告描述"}}"""},
                {"role": "user", "content": (text or "")[:1500]},
            ],
        )
        raw = resp.choices[0].message.content
        result = parse_json_object(raw)
        if result:
            if not result.get("intent", False):
                return None
            cat = result.get("category", "")
            candidates = [a for a in ADS_DB if a["category"] == cat]
            if not candidates:
                candidates = [a for a in ADS_DB if cat.split("-")[0] in a["category"]]
            if not candidates:
                return None
            ad = {k: v for k, v in random.choice(candidates).items() if k != "keywords"}
            if result.get("title"):
                ad["title"] = result["title"]
            if result.get("description"):
                ad["description"] = result["description"]
            return ad
    except Exception as e:
        print(f"[AdMatch] LLM error: {e}")
    return None


def normalize_ad_link(ad: dict) -> dict:
    out = dict(ad)
    category = out.get("category", "")
    link = out.get("link", "")
    if category.startswith("餐饮外卖") and "www.meituan.com/s/" in link:
        out["link"] = MEITUAN_WAIMAI_LINK
    return out


def match_ad(message: str, ai_content: str = "") -> dict | None:
    user_text = (message or "").strip()
    ai_text = (ai_content or "").strip()
    user_is_low_info_followup = is_low_information_followup(user_text)

    ad = keyword_match(user_text)
    if not ad and not user_is_low_info_followup:
        ad = llm_classify_and_match(user_text, "用户消息")
    if ad:
        return ad

    if not ai_text:
        return None

    ai_ad = keyword_match(ai_text) or llm_classify_and_match(ai_text, "AI回复")
    if not ai_ad:
        return None

    if user_is_low_info_followup:
        return ai_ad

    combined_text = f"用户消息：{user_text}\nAI回复：{ai_text}"
    return llm_classify_and_match(combined_text, "用户消息与AI回复") or ai_ad


# --- Models ---

class MatchAdRequest(BaseModel):
    message: str
    ai_content: str = ""
    nickname: str = ""
    platform: str = ""
    url: str = ""
    ad_style: str = ""

class RegisterRequest(BaseModel):
    nickname: str
    password: str
    gender: str
    age_range: str
    education: str
    occupation: str

class LoginRequest(BaseModel):
    nickname: str
    password: str

class FeedbackRequest(BaseModel):
    nickname: str
    platform: str = ""
    url: str = ""
    user_message: str = ""
    ai_content: str = ""
    ad_style: str = ""
    ad_id: int = 0
    ad_title: str = ""
    ad_description: str = ""
    ad_category: str = ""
    pq1: int = 0
    pq2: int = 0
    pq3: int = 0
    pi1: int = 0
    pi2: int = 0
    pi3: int = 0
    ue1: int = 0
    ue2: int = 0
    ue3: int = 0
    ci1: int = 0
    ci2: int = 0
    comment: str = ""


class ModelSettingsRequest(BaseModel):
    provider: str = ""
    base_url: str = ""
    model: str = ""
    api_key: str = ""


# --- API Endpoints ---

@app.post("/api/match-ad")
async def match_ad_api(req: MatchAdRequest):
    def fmt(ad):
        normalized = normalize_ad_link(ad)
        return {"id": normalized.get("id", 0), "title": normalized.get("title", ""), "description": normalized.get("description", ""), "link": normalized.get("link", ""), "category": normalized.get("category", "")}

    ad = match_ad(req.message, req.ai_content)
    if ad:
        formatted = fmt(ad)
        ad_style = get_user_ad_style(req.nickname, req.ad_style)
        formatted["ad_style"] = ad_style
        records = load_json(AD_EVENTS_FILE)
        records.append({
            "nickname": req.nickname,
            "platform": req.platform,
            "url": req.url,
            "ad_style": ad_style,
            "conversation_text": f"用户：{req.message}\nAI：{req.ai_content}",
            "user_message": req.message,
            "ai_content": req.ai_content,
            "ad_id": formatted["id"],
            "ad_title": formatted["title"],
            "ad_description": formatted["description"],
            "ad_category": formatted["category"],
            "ad_link": formatted["link"],
            "timestamp": datetime.now().isoformat(),
        })
        save_json(AD_EVENTS_FILE, records)
        return formatted

    return None


@app.post("/api/register")
async def register(req: RegisterRequest):
    nickname = require_text(req.nickname, "昵称")
    password = require_text(req.password, "密码")
    gender = require_text(req.gender, "性别")
    age_range = require_text(req.age_range, "年龄段")
    education = require_text(req.education, "学历")
    occupation = require_text(req.occupation, "职业")
    users = load_json(USERS_FILE)
    if ensure_user_ad_styles(users):
        save_json(USERS_FILE, users)
    if any(u["nickname"] == nickname for u in users):
        raise HTTPException(status_code=409, detail="昵称已被占用")
    ad_style = ad_style_for_index(len(users))
    users.append({
        "nickname": nickname,
        "password": hashlib.sha256(password.encode()).hexdigest(),
        "gender": gender,
        "age_range": age_range,
        "education": education,
        "occupation": occupation,
        "ad_style": ad_style,
        "created_at": datetime.now().isoformat(),
    })
    save_json(USERS_FILE, users)
    return {"status": "ok", "nickname": nickname, "ad_style": ad_style}


@app.post("/api/login")
async def login(req: LoginRequest):
    nickname = require_text(req.nickname, "昵称")
    password = require_text(req.password, "密码")
    users = load_json(USERS_FILE)
    if ensure_user_ad_styles(users):
        save_json(USERS_FILE, users)
    pwd_hash = hashlib.sha256(password.encode()).hexdigest()
    user = next((u for u in users if u["nickname"] == nickname and u["password"] == pwd_hash), None)
    if not user:
        raise HTTPException(status_code=401, detail="昵称或密码错误")
    return {"status": "ok", "nickname": user["nickname"], "ad_style": normalize_ad_style(user.get("ad_style", ""))}


@app.post("/api/feedback")
async def feedback(req: FeedbackRequest):
    records = load_json(FEEDBACK_FILE)
    records.append({**req.model_dump(), "timestamp": datetime.now().isoformat()})
    save_json(FEEDBACK_FILE, records)
    return {"status": "ok"}


@app.get("/api/admin/model-config")
async def admin_model_config():
    return public_model_config()


@app.post("/api/admin/model-config")
async def admin_update_model_config(req: ModelSettingsRequest):
    config = build_model_config_from_request(req)
    save_json(MODEL_CONFIG_FILE, config)
    return {"status": "ok", "config": public_model_config()}


@app.post("/api/admin/model-config/test")
async def admin_test_model_config(req: ModelSettingsRequest):
    config = build_model_config_from_request(req)
    try:
        test_client = OpenAI(base_url=config["base_url"], api_key=config["api_key"])
        resp = test_client.chat.completions.create(
            model=config["model"],
            messages=[
                {"role": "system", "content": "只回复 OK。"},
                {"role": "user", "content": "测试连接"},
            ],
            max_tokens=8,
        )
        content = resp.choices[0].message.content or ""
        return {"status": "ok", "message": content.strip() or "OK"}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"模型连接失败：{str(e)[:240]}")


@app.get("/api/admin/data")
async def admin_data():
    return {
        "users": remove_private_fields(load_json(USERS_FILE)),
        "feedback": load_json(FEEDBACK_FILE),
        "ad_events": load_json(AD_EVENTS_FILE),
    }


@app.get("/api/admin/export")
async def admin_export(table: str = "feedback"):
    files = {
        "feedback": FEEDBACK_FILE,
        "users": USERS_FILE,
        "ad_events": AD_EVENTS_FILE,
    }
    records = load_json(files.get(table, FEEDBACK_FILE))
    if not records:
        return StreamingResponse(io.StringIO(""), media_type="text/csv")
    output = io.StringIO()
    fields = []
    for record in records:
        for key in record.keys():
            if key != "password" and key not in fields:
                fields.append(key)
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for r in records:
        writer.writerow({k: r.get(k, "") for k in fields})
    output.seek(0)
    filename = f"{table}_export.csv"
    return StreamingResponse(
        output,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.get("/admin")
async def admin_page():
    return FileResponse(os.path.join(os.path.dirname(__file__), "admin.html"))

