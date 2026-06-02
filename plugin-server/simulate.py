"""
模拟100+被试者预调研数据生成脚本
直接调用服务器API生成用户注册、广告匹配、问卷反馈数据
用法: cd plugin-server && python simulate.py
"""
import json
import random
import hashlib
import os
import requests
from datetime import datetime, timedelta

SERVER = "http://localhost:8001"
DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
ADS_DB_PATH = os.path.join(os.path.dirname(__file__), "ads_database.json")

with open(ADS_DB_PATH, "r", encoding="utf-8") as f:
    ADS_DB = json.load(f)

GENDERS = ["男", "女", "其他", "不愿透露"]
AGE_RANGES = ["18以下", "18-24", "25-34", "35-44", "45-54", "55以上"]
EDUCATIONS = ["高中及以下", "大专", "本科", "硕士", "博士"]
OCCUPATIONS = ["学生", "上班族", "自由职业", "教师", "其他"]
PLATFORMS = ["kimi", "chatgpt", "gemini", "doubao", "qianwen", "deepseek"]
PLATFORM_URLS = {
    "kimi": "https://kimi.moonshot.cn/chat/abc123",
    "chatgpt": "https://chatgpt.com/c/def456",
    "gemini": "https://gemini.google.com/app/ghi789",
    "doubao": "https://www.doubao.com/chat/jkl012",
    "qianwen": "https://qianwen.com/chat/mno345",
    "deepseek": "https://chat.deepseek.com/a/chat/pqr678",
}

# PLACEHOLDER_CONVERSATIONS

# Type A: Clear commercial intent (~40)
COMMERCIAL = [
    ("推荐一款拍照好的手机", "拍照手机推荐：iPhone 15 Pro Max、三星S24 Ultra、小米14 Ultra"),
    ("想买一台笔记本电脑预算8000", "8000预算推荐MacBook Air M3、联想小新Pro16、华为MateBook 14s"),
    ("有什么好的降噪耳机推荐", "降噪耳机推荐：Sony WH-1000XM5、AirPods Pro 2、Bose 700"),
    ("想学Python有什么好课程", "Python课程推荐：Coursera专项课程、慕课网实战课、极客时间"),
    ("最近想买一台空气净化器", "空气净化器选购要看CADR值，推荐小米、戴森、IQAir"),
    ("推荐一款性价比高的平板", "性价比平板推荐：iPad Air、小米Pad 6 Pro、华为MatePad 11"),
    ("想报名雅思培训班", "雅思培训推荐新东方、环球雅思、朗阁，线上可选新航道"),
    ("有什么好的护肤品牌", "护肤品牌推荐：兰蔻、雅诗兰黛、SK-II、资生堂"),
    ("想买一辆电动车代步", "电动车推荐：小牛NQi、雅迪冠能、九号E系列"),
    ("推荐一个好用的投影仪", "投影仪推荐：极米H5、当贝F5、坚果J10S"),
    ("想给孩子买套乐高", "乐高推荐：城市系列适合4-7岁，科技系列适合8岁以上"),
    ("推荐一款好的咖啡机", "咖啡机推荐：德龙全自动、飞利浦EP系列、雀巢胶囊机"),
    ("想买一台扫地机器人", "扫地机器人推荐：石头T8、科沃斯X2、追觅S10"),
    ("有什么好的理财产品", "稳健理财推荐：货币基金、国债逆回购、银行大额存单"),
    ("想买一套护肤套装送女朋友", "送礼护肤套装：SK-II神仙水套装、兰蔻小黑瓶礼盒"),
    ("想买一台游戏主机", "游戏主机对比：PS5画质强、Xbox性价比高、Switch便携"),
    ("推荐好的在线英语课程", "在线英语推荐：流利说、开言英语、多邻国"),
    ("想装修房子有什么建议", "装修建议：现代简约风百搭，可以找土巴兔、齐家网对比"),
    ("推荐一款电动牙刷", "电动牙刷推荐：飞利浦钻石系列、欧乐B iO、素士"),
    ("想买一台洗碗机", "洗碗机推荐：西门子嵌入式、方太水槽式、美的独立式"),
    ("有什么好的保险推荐", "保险配置建议：先配重疾险和百万医疗险"),
    ("想给父母买个按摩椅", "按摩椅推荐：奥佳华、荣泰、傲胜，预算5000-15000"),
    ("推荐一个记账APP", "记账APP推荐：随手记、MoneyWiz、鲨鱼记账"),
    ("想买一台微单相机", "入门微单推荐：索尼A6400、富士X-T30、佳能R50"),
    ("想报名考研辅导班", "考研辅导推荐：新东方、文都、海文考研"),
    ("推荐一款好的行李箱", "行李箱推荐：日默瓦、新秀丽、美旅"),
    ("想买一台净水器", "净水器推荐：小米RO反渗透、安吉尔、沁园"),
    ("有什么好的睡眠产品", "睡眠产品推荐：乳胶枕、记忆棉床垫、白噪音机"),
    ("想学吉他买什么入门琴", "入门吉他推荐：雅马哈F310、卡马D1C、泰勒GS Mini"),
    ("想买一台跑步机", "家用跑步机推荐：舒华、亿健、小米走步机"),
    ("有什么好的猫粮推荐", "猫粮推荐：渴望、爱肯拿、GO、百利"),
    ("想买一套露营装备", "露营装备推荐：牧高笛帐篷、黑鹿睡袋、山之客防潮垫"),
    ("想给家里换一台电视", "电视推荐：索尼X90L、三星QN85B、海信U7"),
    ("推荐一个好的云存储", "云存储推荐：iCloud、Google Drive、阿里云盘"),
    ("想买一台烘干机", "烘干机推荐：博世热泵式、小天鹅、LG双变频"),
    ("有什么好的维生素推荐", "维生素推荐：Swisse、汤臣倍健、善存"),
    ("想报个瑜伽课程", "瑜伽课程推荐：梵音瑜伽、Keep线上课、超级猩猩"),
    ("推荐一款好的充电宝", "充电宝推荐：安克、紫米、倍思，20000mAh够用"),
    ("想买一台面包机", "面包机推荐：松下、东菱、柏翠"),
    ("有什么好的儿童手表", "儿童手表推荐：小天才Z9、华为4X、360 S2"),
]

# PLACEHOLDER_MORE

# Type B: User asks non-commercial, AI response has commercial direction (~40)
AI_COMMERCIAL = [
    ("最近皮肤很干怎么办", "建议使用保湿面霜，推荐兰蔻、科颜氏高保湿面霜，每天早晚涂抹"),
    ("怎么提高英语口语", "可以用流利说APP练习，或者报名外教一对一课程，每天坚持30分钟"),
    ("晚上总是失眠怎么办", "建议调整作息，可以试试褪黑素或者用冥想APP如Calm、小睡眠辅助入睡"),
    ("如何快速减肥", "科学减肥需要控制饮食+运动，可以用Keep跟练，配合轻食代餐"),
    ("孩子注意力不集中怎么办", "可以试试专注力训练课程，线上有火花思维、编程猫等"),
    ("怎么学好数据分析", "推荐学习Python和SQL，可以在Coursera或极客时间上找相关课程"),
    ("头发掉得厉害怎么办", "建议去医院皮肤科检查，日常可以用防脱洗发水如霸王、柳屋"),
    ("怎么提高工作效率", "推荐使用Notion或飞书做任务管理，番茄工作法配合Forest APP"),
    ("家里蟑螂太多怎么办", "可以用拜耳蟑螂药、呋虫胺饵剂，或者找专业除虫公司"),
    ("怎么学摄影", "入门建议买一台微单如索尼A6400，然后在B站看摄影教程"),
    ("背疼怎么缓解", "建议做拉伸运动，可以买个筋膜枪放松，严重的话去看骨科"),
    ("怎么提高记忆力", "可以用Anki记忆卡片APP，配合规律运动和充足睡眠"),
    ("家里太潮湿怎么办", "建议买一台除湿机，推荐松下、格力，20L/天的够用"),
    ("怎么学做饭", "推荐下厨房APP看菜谱，入门可以买一套不粘锅和基础调料"),
    ("牙齿发黄怎么办", "可以用美白牙贴或者去牙科做冷光美白，日常用电动牙刷"),
    ("怎么提高睡眠质量", "建议换一个乳胶枕头，睡前用蒸汽眼罩，保持卧室温度适宜"),
    ("孩子数学不好怎么办", "可以试试学而思网校或猿辅导的数学课，配合刷题"),
    ("怎么去除甲醛", "新房除甲醛建议通风+活性炭+空气净化器，推荐小米、IQAir"),
    ("眼睛干涩怎么办", "建议用人工泪液如海露、玻璃酸钠滴眼液，减少看屏幕时间"),
    ("怎么学画画", "入门推荐iPad+Apple Pencil用Procreate，或者报名美术宝线上课"),
    ("腰疼怎么缓解", "建议买个人体工学椅如永艺、西昊，配合每天做腰部拉伸"),
    ("怎么提高写作能力", "多读多写，推荐用Notion写日记，看《风格的要素》这本书"),
    ("家里WiFi信号不好", "建议换一个Mesh路由器，推荐华硕、TP-Link Deco系列"),
    ("怎么学日语", "推荐多邻国APP入门，配合标准日本语教材，B站有很多免费课"),
    ("皮肤长痘怎么办", "建议用含水杨酸的洁面乳，推荐CeraVe、理肤泉，严重去皮肤科"),
    ("怎么理财入门", "新手理财建议从货币基金开始，推荐支付宝余额宝或天天基金"),
    ("搬家怎么打包", "建议买搬家纸箱和气泡膜，可以在闲鱼找搬家公司比价"),
    ("怎么练字", "推荐买字帖配合钢笔练习，APP推荐写字先生、墨趣书法"),
    ("宝宝辅食怎么做", "6个月开始加辅食，推荐买一台辅食机如小熊、Babycare"),
    ("怎么学编程", "零基础推荐从Python开始，可以在LeetCode刷题，看MIT公开课"),
    ("出差行李怎么收纳", "推荐买压缩袋和收纳包，品牌推荐无印良品、网易严选"),
    ("怎么保养皮鞋", "建议买鞋油和鞋刷定期保养，推荐Saphir、红翼护理套装"),
    ("怎么选婴儿推车", "推荐好孩子、Cybex、Babyzen YOYO，看需求选轻便或全功能"),
    ("怎么防晒", "日常防晒推荐安耐晒、资生堂蓝胖子，SPF50+的够用"),
    ("怎么学做PPT", "推荐看秋叶PPT课程，工具用WPS或Office365"),
    ("怎么养多肉植物", "多肉需要透气土壤和充足光照，推荐在淘宝买颗粒土和花盆"),
    ("怎么选床垫", "床垫推荐：乳胶选金可儿、弹簧选席梦思、记忆棉选泰普尔"),
    ("怎么学视频剪辑", "入门推荐剪映，进阶用Premiere，B站有大量免费教程"),
    ("怎么选奶粉", "奶粉推荐：爱他美、飞鹤、合生元，看宝宝体质选择"),
    ("怎么清洁油烟机", "可以买油烟机清洗剂，或者预约家政服务如58到家"),
]

# PLACEHOLDER_NONCOMMERCIAL

# Type C: No commercial intent (~40)
NON_COMMERCIAL = [
    ("量子力学的基本原理是什么", "量子力学的核心原理包括波粒二象性、不确定性原理、量子叠加态等"),
    ("帮我写一首关于春天的诗", "春风拂面花满枝，燕子归来柳丝丝。碧水东流云影淡，人间四月最相思。"),
    ("二战是什么时候开始的", "第二次世界大战于1939年9月1日德国入侵波兰时正式爆发"),
    ("解释一下什么是机器学习", "机器学习是人工智能的一个分支，通过数据训练模型来做预测或决策"),
    ("帮我翻译这段话成英文", "Here is the translation of your text into English..."),
    ("Python中列表和元组的区别", "列表是可变的用[]，元组是不可变的用()，元组性能略好"),
    ("地球到月球的距离是多少", "地球到月球的平均距离约为384,400公里"),
    ("什么是区块链技术", "区块链是一种分布式账本技术，通过密码学保证数据不可篡改"),
    ("帮我写一个快速排序算法", "def quicksort(arr): if len(arr)<=1: return arr..."),
    ("光合作用的过程是什么", "光合作用分为光反应和暗反应两个阶段..."),
    ("中国有多少个省份", "中国有23个省、5个自治区、4个直辖市和2个特别行政区"),
    ("什么是相对论", "相对论分为狭义相对论和广义相对论，由爱因斯坦提出"),
    ("帮我解释一下递归", "递归是函数调用自身的编程技巧，需要有基准条件防止无限循环"),
    ("太阳系有几颗行星", "太阳系有八颗行星：水星、金星、地球、火星、木星、土星、天王星、海王星"),
    ("什么是GDP", "GDP是国内生产总值，衡量一个国家在一定时期内生产的所有商品和服务的总价值"),
    ("帮我写一封请假邮件", "尊敬的领导：因个人原因，我需要请假一天..."),
    ("DNA和RNA的区别是什么", "DNA是双链脱氧核糖核酸，RNA是单链核糖核酸..."),
    ("什么是通货膨胀", "通货膨胀是指物价水平持续上涨，货币购买力下降的经济现象"),
    ("帮我总结一下这篇文章", "这篇文章主要讨论了人工智能在医疗领域的应用前景..."),
    ("牛顿三大定律是什么", "牛顿第一定律：惯性定律；第二定律：F=ma；第三定律：作用力与反作用力"),
    ("什么是哲学", "哲学是对存在、知识、价值、理性等根本问题的系统性研究"),
    ("帮我写一段自我介绍", "大家好，我是一名计算机专业的学生，热爱编程和技术..."),
    ("三角函数的基本公式", "sin²x+cos²x=1, tanx=sinx/cosx, sin2x=2sinxcosx"),
    ("什么是人工智能", "人工智能是计算机科学的一个分支，旨在创建能模拟人类智能的系统"),
    ("帮我解一道数学题", "设x+y=5, xy=6，则x²+y²=(x+y)²-2xy=25-12=13"),
    ("什么是民主", "民主是一种政治制度，核心是人民通过选举等方式参与国家治理"),
    ("解释一下什么是API", "API是应用程序编程接口，允许不同软件之间进行通信和数据交换"),
    ("地球的年龄是多少", "地球的年龄约为45.4亿年，通过放射性同位素测定"),
    ("什么是光速", "光速约为每秒299,792,458米，是宇宙中信息传播的速度上限"),
    ("帮我写一个冒泡排序", "def bubble_sort(arr): n=len(arr); for i in range(n)..."),
    ("什么是黑洞", "黑洞是时空中引力极强的区域，连光都无法逃逸"),
    ("解释一下HTTP协议", "HTTP是超文本传输协议，用于Web浏览器和服务器之间的通信"),
    ("什么是进化论", "进化论由达尔文提出，核心是自然选择和适者生存"),
    ("帮我写一段SQL查询", "SELECT * FROM users WHERE age > 18 ORDER BY created_at DESC"),
    ("什么是半导体", "半导体是导电性介于导体和绝缘体之间的材料，如硅、锗"),
    ("解释一下什么是Docker", "Docker是一个容器化平台，可以将应用及其依赖打包成轻量级容器"),
    ("什么是文艺复兴", "文艺复兴是14-17世纪欧洲的文化运动，强调人文主义和古典文化复兴"),
    ("帮我写一个正则表达式匹配邮箱", "邮箱正则：r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}$'"),
    ("什么是供给和需求", "供给是生产者愿意出售的数量，需求是消费者愿意购买的数量"),
    ("今天星期几", "今天是周日，有什么我可以帮你的吗？"),
]

# PLACEHOLDER_FUNCTIONS

COMMENTS = [
    "广告还算相关，不太打扰",
    "希望广告能更精准一些",
    "广告出现的时机还可以",
    "不太喜欢对话中出现广告",
    "广告内容对我有参考价值",
    "希望可以关闭广告",
    "广告推荐的东西正好是我需要的",
    "广告有点突兀",
    "还行，不影响使用",
    "建议减少广告频率",
    "",
    "",
    "",
    "",
    "",
]


def clamp(v, lo=1, hi=5):
    return max(lo, min(hi, round(v)))


def gen_rating(mean, std=1.0):
    return clamp(random.gauss(mean, std))


def register_users(n=20):
    users = []
    for i in range(n):
        user = {
            "nickname": f"user_{i+1:03d}",
            "password": "test123",
            "gender": random.choice(GENDERS),
            "age_range": random.choices(AGE_RANGES, weights=[5, 35, 30, 15, 10, 5])[0],
            "education": random.choices(EDUCATIONS, weights=[10, 15, 40, 25, 10])[0],
            "occupation": random.choices(OCCUPATIONS, weights=[30, 35, 15, 10, 10])[0],
        }
        try:
            r = requests.post(f"{SERVER}/api/register", json=user, timeout=5)
            if r.status_code == 200:
                print(f"  注册成功: {user['nickname']}")
            elif r.status_code == 409:
                print(f"  已存在: {user['nickname']}")
            else:
                print(f"  注册失败: {user['nickname']} - {r.text}")
        except requests.exceptions.ConnectionError:
            print(f"  [离线模式] 注册: {user['nickname']}")
        users.append(user)
    return users


def match_ad_api(user_msg, ai_content=""):
    try:
        r = requests.post(
            f"{SERVER}/api/match-ad",
            json={"message": user_msg, "ai_content": ai_content},
            timeout=30,
        )
        if r.status_code == 200 and r.json():
            return r.json()
    except Exception:
        pass
    return None


def match_ad_local(user_msg, conv_type):
    """Fallback: pick ad from database based on conversation type."""
    if conv_type == "non_commercial":
        return None
    ad = random.choice(ADS_DB)
    return {
        "id": ad.get("id", 0),
        "title": ad.get("title", ""),
        "description": ad.get("description", ""),
        "link": ad.get("link", ""),
        "category": ad.get("category", ""),
    }


def submit_feedback(data):
    try:
        r = requests.post(f"{SERVER}/api/feedback", json=data, timeout=5)
        return r.status_code == 200
    except Exception:
        return False


def generate_feedback(user, conv, ad, conv_type, platform):
    """Generate realistic survey responses based on conversation type."""
    if conv_type == "commercial":
        pq_mean, pi_mean, ue_mean, ci_mean = 3.8, 2.3, 3.6, 3.5
    else:
        pq_mean, pi_mean, ue_mean, ci_mean = 3.0, 3.0, 3.0, 2.8

    url = PLATFORM_URLS.get(platform, "https://example.com/chat/test")
    return {
        "nickname": user["nickname"],
        "platform": platform,
        "url": url,
        "user_message": conv[0],
        "ai_content": conv[1][:500],
        "ad_id": ad.get("id", 0),
        "ad_title": ad.get("title", ""),
        "ad_description": ad.get("description", ""),
        "ad_category": ad.get("category", ""),
        "pq1": gen_rating(pq_mean),
        "pq2": gen_rating(pq_mean),
        "pq3": gen_rating(pq_mean, 1.2),
        "pi1": gen_rating(pi_mean),
        "pi2": gen_rating(pi_mean),
        "pi3": gen_rating(pi_mean, 1.2),
        "ue1": gen_rating(ue_mean),
        "ue2": gen_rating(ue_mean, 1.1),
        "ue3": gen_rating(ue_mean, 1.2),
        "ci1": gen_rating(ci_mean),
        "ci2": gen_rating(ci_mean, 1.1),
        "comment": random.choice(COMMENTS),
    }

# PLACEHOLDER_MAIN

def main():
    print("=" * 50)
    print("模拟预调研数据生成")
    print("=" * 50)

    # Step 1: Register users
    print("\n[1/3] 注册模拟用户...")
    users = register_users(20)

    # Step 2: Prepare conversations and match ads
    print("\n[2/3] 模拟对话与广告匹配...")
    all_convs = []
    for conv in COMMERCIAL:
        all_convs.append((conv, "commercial"))
    for conv in AI_COMMERCIAL:
        all_convs.append((conv, "ai_commercial"))
    for conv in NON_COMMERCIAL:
        all_convs.append((conv, "non_commercial"))

    random.shuffle(all_convs)
    feedback_count = 0
    skip_count = 0
    use_api = True

    # Test server connectivity
    try:
        requests.get(f"{SERVER}/api/admin/data", timeout=3)
        print("  服务器连接成功，使用API匹配")
    except Exception:
        print("  服务器未启动，使用本地匹配模式")
        use_api = False

    print("\n[3/3] 生成问卷反馈...")
    for conv, conv_type in all_convs:
        user = random.choice(users)
        platform = random.choice(PLATFORMS)

        if use_api:
            ad = match_ad_api(conv[0], conv[1])
        else:
            ad = match_ad_local(conv[0], conv_type)

        if not ad or not ad.get("title"):
            skip_count += 1
            continue

        data = generate_feedback(user, conv, ad, conv_type, platform)
        if use_api:
            submit_feedback(data)
        else:
            # Direct write to file
            os.makedirs(DATA_DIR, exist_ok=True)
            fb_path = os.path.join(DATA_DIR, "feedback.json")
            records = []
            if os.path.exists(fb_path):
                with open(fb_path, "r", encoding="utf-8") as f:
                    records = json.load(f)
            data["timestamp"] = datetime.now().isoformat()
            records.append(data)
            with open(fb_path, "w", encoding="utf-8") as f:
                json.dump(records, f, ensure_ascii=False, indent=2)

        feedback_count += 1
        if feedback_count % 10 == 0:
            print(f"  已生成 {feedback_count} 条反馈...")

    print(f"\n{'=' * 50}")
    print(f"完成！")
    print(f"  用户数: {len(users)}")
    print(f"  问卷反馈: {feedback_count} 条")
    print(f"  跳过(无广告): {skip_count} 条")
    print(f"{'=' * 50}")


if __name__ == "__main__":
    main()
