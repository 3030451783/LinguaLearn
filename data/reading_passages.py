# -*- coding: utf-8 -*-
"""阅读文章库 —— 按题材分类，含阅读理解题"""

READING_PASSAGES = [
    # ---------- 科技 ----------
    {
        "id": "ai_future",
        "language": "en",
        "title": "The Future of Artificial Intelligence",
        "category": "科技",
        "level": "CET-6",
        "content": (
            "Artificial intelligence has become one of the most transformative technologies of our time. "
            "From smart personal assistants to self-driving cars, AI is reshaping industries and changing how we live and work.\n\n"
            "Experts predict that AI will continue to evolve at an unprecedented pace over the next decade. "
            "Machine learning algorithms are becoming increasingly sophisticated, capable of processing vast amounts of data and identifying patterns that humans might miss. "
            "Deep learning, a subset of AI that uses neural networks, has revolutionized fields ranging from medical diagnosis to financial forecasting.\n\n"
            "However, the rapid advancement of AI also raises important ethical questions. "
            "Concerns about job displacement, privacy violations, and the potential for misuse have prompted governments worldwide to develop regulations. "
            "As we look to the future, the key challenge will be to harness the power of AI while ensuring it serves the greater good."
        ),
        "questions": [
            {"q": "What is the main topic of the passage?",
             "options": ["AI applications in daily life", "The development and challenges of AI", "Ethical concerns about AI", "AI regulation worldwide"],
             "answer": 1},
            {"q": "According to the passage, what is deep learning?",
             "options": ["A type of traditional AI", "A subset of AI using neural networks", "A medical diagnostic tool", "A financial forecasting method"],
             "answer": 1},
            {"q": "What does the word 'harness' most probably mean?",
             "options": ["control and use", "destroy", "ignore", "measure"],
             "answer": 0},
            {"q": "What is the author's attitude towards AI?",
             "options": ["completely negative", "cautiously optimistic", "indifferent", "enthusiastically uncritical"],
             "answer": 1},
        ],
    },
    {
        "id": "digital_privacy",
        "language": "en",
        "title": "Digital Privacy in the Modern Age",
        "category": "科技",
        "level": "CET-6",
        "content": (
            "Every time we browse the internet, our personal data is being collected. "
            "Search engines record our queries, social media platforms track our interactions, and mobile apps monitor our locations. "
            "While this data helps companies deliver personalized services, it also creates serious privacy risks.\n\n"
            "Recent scandals have revealed how personal information can be misused. "
            "Data breaches expose millions of records, and targeted advertising often crosses the line into manipulation. "
            "Consumers are increasingly aware that free services are rarely truly free.\n\n"
            "Governments have responded with stricter regulations. "
            "The European Union's General Data Protection Regulation, for example, requires companies to obtain explicit consent before collecting personal data. "
            "Yet enforcement remains uneven, and many users still click 'agree' without reading the terms. "
            "Ultimately, protecting privacy requires both stronger laws and greater digital literacy among ordinary citizens."
        ),
        "questions": [
            {"q": "What does the passage mainly discuss?",
             "options": ["The benefits of social media", "Privacy risks in the digital age", "How to build mobile apps", "European politics"],
             "answer": 1},
            {"q": "Why are 'free services are rarely truly free'?",
             "options": ["They charge hidden fees", "Users pay with personal data", "They are low quality", "They require subscriptions"],
             "answer": 1},
            {"q": "What does GDPR require companies to do?",
             "options": ["Stop collecting data", "Obtain explicit consent", "Pay users for data", "Publish all data"],
             "answer": 1},
        ],
    },

    # ---------- 教育 ----------
    {
        "id": "lifelong_learning",
        "language": "en",
        "title": "The Power of Lifelong Learning",
        "category": "教育",
        "level": "CET-6",
        "content": (
            "In today's rapidly changing world, the concept of lifelong learning has never been more important. "
            "Gone are the days when education was something you completed once in youth before entering the workforce. "
            "Today's professionals must continually update their skills to remain competitive.\n\n"
            "The reasons are clear. Technological advancement is accelerating, with new tools and methodologies emerging constantly. "
            "The job market itself is evolving, with entire industries transforming or disappearing while new ones emerge. "
            "What was considered a solid career path twenty years ago may now require completely different skills.\n\n"
            "Fortunately, opportunities for learning have never been more accessible. "
            "Online courses, professional certifications, and community programs make it possible for anyone to acquire new skills at any age. "
            "Beyond career benefits, lifelong learning enriches personal life by keeping the mind active and opening doors to new interests."
        ),
        "questions": [
            {"q": "What is the main idea of the passage?",
             "options": ["Online courses are popular", "Education is only for youth", "Lifelong learning is essential", "Technological change is harmful"],
             "answer": 2},
            {"q": "Why must professionals keep learning?",
             "options": ["To get promotions only", "To remain competitive", "To please employers", "To pass exams"],
             "answer": 1},
            {"q": "What benefits does lifelong learning bring beyond career?",
             "options": ["Higher salary", "Personal enrichment", "More friends", "Better health insurance"],
             "answer": 1},
        ],
    },

    # ---------- 环境 ----------
    {
        "id": "climate_action",
        "language": "en",
        "title": "Climate Change and Collective Action",
        "category": "环境",
        "level": "CET-6",
        "content": (
            "Climate change is one of the most pressing challenges facing humanity. "
            "Rising global temperatures have already caused more frequent extreme weather events, from devastating floods to prolonged droughts.\n\n"
            "Scientists warn that without immediate action, we could see irreversible damage to our planet by the end of this century. "
            "The burning of fossil fuels releases carbon dioxide, trapping heat in the atmosphere. "
            "Melting ice sheets raise sea levels, threatening coastal cities and island nations.\n\n"
            "Yet there is reason for hope. Renewable energy sources such as solar and wind power are becoming cheaper and more efficient. "
            "Many countries have committed to ambitious emission reduction targets. "
            "However, individual actions alone are insufficient; systemic change requires coordinated international cooperation. "
            "The choices we make today will determine the future of our planet for generations to come."
        ),
        "questions": [
            {"q": "What is the primary cause of climate change mentioned?",
             "options": ["Volcanic eruptions", "Burning fossil fuels", "Ocean currents", "Solar activity"],
             "answer": 1},
            {"q": "Which of the following is cited as a reason for hope?",
             "options": ["Cheaper renewable energy", "Falling sea levels", "Colder winters", "Fewer storms"],
             "answer": 0},
            {"q": "What does the author imply about individual actions?",
             "options": ["They are useless", "They are sufficient alone", "They are necessary but not sufficient", "They cause harm"],
             "answer": 2},
            {"q": "What is the tone of the final paragraph?",
             "options": ["hopeless", "cautiously hopeful", "angry", "humorous"],
             "answer": 1},
        ],
    },

    # ---------- 经济 ----------
    {
        "id": "gig_economy",
        "language": "en",
        "title": "The Rise of the Gig Economy",
        "category": "经济",
        "level": "CET-6",
        "content": (
            "The gig economy has transformed the nature of work. "
            "Instead of holding a single permanent job, millions of people now earn income through short-term contracts, freelance projects, and platform-based services such as ride-hailing and food delivery.\n\n"
            "Supporters argue that gig work offers flexibility and independence. "
            "Workers can choose when and where to work, and digital platforms reduce the cost of finding customers. "
            "For students, caregivers, and retirees, such arrangements provide valuable opportunities.\n\n"
            "Critics, however, point to serious drawbacks. "
            "Gig workers typically lack benefits such as health insurance, paid leave, and retirement contributions. "
            "Income can be unpredictable, and algorithmic management often leaves workers with little bargaining power. "
            "As the debate continues, policymakers face the difficult task of protecting workers without stifling innovation."
        ),
        "questions": [
            {"q": "What is the gig economy?",
             "options": ["Permanent full-time jobs", "Short-term and freelance work", "Government employment", "Agricultural labor"],
             "answer": 1},
            {"q": "What advantage do supporters emphasize?",
             "options": ["Higher salaries", "Flexibility and independence", "Job security", "Better benefits"],
             "answer": 1},
            {"q": "What is a key criticism of gig work?",
             "options": ["Too much regulation", "Lack of benefits and stability", "High taxes", "Limited technology"],
             "answer": 1},
        ],
    },

    # ---------- 社会 ----------
    {
        "id": "urban_challenge",
        "language": "en",
        "title": "Urbanization and Its Challenges",
        "category": "社会",
        "level": "CET-6",
        "content": (
            "The world is experiencing an unprecedented wave of urbanization. "
            "According to the United Nations, more than half of the global population now lives in cities, a figure expected to reach nearly 70 percent by 2050.\n\n"
            "One of the most pressing issues is housing affordability. "
            "As cities grow, demand for housing outpaces supply, driving up prices and creating problems of homelessness and informal settlements. "
            "Infrastructure struggles to keep pace with population growth, leading to traffic congestion and strained water systems.\n\n"
            "Environmental challenges are equally daunting. "
            "Cities consume about 78 percent of the world's energy and produce more than 60 percent of global carbon emissions. "
            "Despite these challenges, cities remain centers of innovation. "
            "Sustainable urban planning and smart city initiatives offer promising paths forward, enabling cities to become more inclusive and resilient."
        ),
        "questions": [
            {"q": "What percentage of the world's population will live in cities by 2050?",
             "options": ["About 50%", "About 60%", "Nearly 70%", "Over 90%"],
             "answer": 2},
            {"q": "Which problem is NOT mentioned in the passage?",
             "options": ["Housing affordability", "Traffic congestion", "Water shortages", "Declining literacy"],
             "answer": 3},
            {"q": "What share of global carbon emissions do cities produce?",
             "options": ["About 40%", "More than 60%", "About 20%", "Nearly 100%"],
             "answer": 1},
            {"q": "What is the author's overall view of cities?",
             "options": ["They should be abandoned", "They are hopeless", "They can be improved through planning", "They cause only problems"],
             "answer": 2},
        ],
    },

    # ---------- 心理 ----------
    {
        "id": "habit_formation",
        "language": "en",
        "title": "The Science of Habit Formation",
        "category": "心理",
        "level": "CET-6",
        "content": (
            "Habits shape much of our daily behavior. "
            "Research suggests that nearly half of our actions are performed automatically, triggered by cues in our environment rather than conscious decisions.\n\n"
            "Scientists describe habit formation as a loop involving three elements: a cue, a routine, and a reward. "
            "When a behavior is repeated in response to a consistent cue and followed by a satisfying reward, the brain begins to automate it. "
            "Over time, the behavior requires less mental effort, which frees cognitive resources for other tasks.\n\n"
            "This understanding has practical implications. "
            "To build a new habit, one should start with a small, specific action and attach it to an existing routine. "
            "To break a bad habit, it helps to remove the triggering cue or replace the routine with a healthier alternative. "
            "Consistency, rather than intensity, is the key to lasting change."
        ),
        "questions": [
            {"q": "According to research, roughly what proportion of daily actions are automatic?",
             "options": ["About one quarter", "Nearly half", "About 80 percent", "Almost all"],
             "answer": 1},
            {"q": "What are the three elements of the habit loop?",
             "options": ["Cue, routine, reward", "Plan, action, review", "Thought, feeling, behavior", "Goal, effort, result"],
             "answer": 0},
            {"q": "What is the key to lasting change according to the passage?",
             "options": ["Intensity", "Consistency", "Motivation", "Punishment"],
             "answer": 1},
        ],
    },

    # ---------- 健康 ----------
    {
        "id": "sleep_health",
        "language": "en",
        "title": "Why Sleep Matters More Than We Think",
        "category": "健康",
        "level": "CET-6",
        "content": (
            "Sleep is often treated as optional, yet it is fundamental to physical and mental health. "
            "During sleep, the brain consolidates memories, clears metabolic waste, and regulates hormones that control appetite and stress.\n\n"
            "Chronic sleep deprivation has serious consequences. "
            "It impairs attention and decision-making, weakens the immune system, and increases the risk of conditions such as obesity, diabetes, and depression. "
            "Despite these risks, many people routinely sacrifice sleep to meet the demands of work and modern life.\n\n"
            "Experts recommend seven to nine hours of sleep for most adults. "
            "Good sleep hygiene includes keeping a consistent schedule, limiting screen exposure before bedtime, and creating a cool, dark sleeping environment. "
            "Rather than viewing sleep as wasted time, we should recognize it as an essential investment in our health and productivity."
        ),
        "questions": [
            {"q": "What does the brain do during sleep?",
             "options": ["Nothing important", "Consolidate memories and clear waste", "Only dream", "Stop working entirely"],
             "answer": 1},
            {"q": "Which is NOT mentioned as a consequence of sleep deprivation?",
             "options": ["Impaired attention", "Weakened immunity", "Increased obesity risk", "Improved creativity"],
             "answer": 3},
            {"q": "How many hours of sleep do experts recommend for adults?",
             "options": ["Four to five", "Five to six", "Seven to nine", "Ten to twelve"],
             "answer": 2},
            {"q": "What is the author's main point about sleep?",
             "options": ["It wastes time", "It is an essential health investment", "It causes obesity", "It should be reduced"],
             "answer": 1},
        ],
    },

    # ==================== 日语文章 ====================
    {
        "id": "ja_watashi_no_ichinichi",
        "language": "ja",
        "title": "わたしの一日（我的一天）",
        "category": "日常",
        "level": "JLPT N5",
        "content": (
            "わたしは学生です。毎朝六時半に起きます。"
            "朝ごはんを食べてから、八時に家を出ます。"
            "学校まで電車で三十分かかります。\n\n"
            "午前中は日本語を勉強します。"
            "昼休みに友だちと食堂で昼ごはんを食べます。"
            "午後は図書館で宿題をします。\n\n"
            "夜は家族と一緒に晩ごはんを食べます。"
            "それから、少しテレビを見て、十一時に寝ます。"
        ),
        "questions": [
            {"q": "この人は毎朝何時に起きますか？",
             "options": ["六時", "六時半", "七時", "八時"],
             "answer": 1},
            {"q": "学校まで何で行きますか？",
             "options": ["バス", "自転車", "電車", "歩いて"],
             "answer": 2},
            {"q": "午後はどこで宿題をしますか？",
             "options": ["教室", "図書館", "食堂", "家"],
             "answer": 1},
        ],
    },
    {
        "id": "ja_haru",
        "language": "ja",
        "title": "日本の春と花見（日本的春天与赏花）",
        "category": "文化",
        "level": "JLPT N4",
        "content": (
            "日本の春は三月から五月までです。"
            "この季節になると、桜の花が咲きます。"
            "人々は家族や友だちと公園へ行って、花見をします。\n\n"
            "花見では、木の下にシートを敷いて、お弁当を食べながらおしゃべりをします。"
            "夜の桜もとてもきれいなので、仕事の後で見に行く人も多いです。\n\n"
            "桜が咲いている時間は一週間ぐらいしかありません。"
            "だから、日本人は短い春を大切にしています。"
        ),
        "questions": [
            {"q": "日本的春天大约从几月到几月？",
             "options": ["一月到三月", "三月到五月", "五月到七月", "九月到十一月"],
             "answer": 1},
            {"q": "赏花时人们通常做什么？",
             "options": ["在树下吃便当聊天", "爬山", "游泳", "看电影"],
             "answer": 0},
            {"q": "为什么日本人珍惜短暂的春天？",
             "options": ["因为樱花花期很短", "因为春天很冷", "因为没有假期", "因为花很少"],
             "answer": 0},
        ],
    },
    {
        "id": "ja_smartphone",
        "language": "ja",
        "title": "スマートフォンと私たちの生活（手机与生活）",
        "category": "社会",
        "level": "JLPT N3",
        "content": (
            "今、スマートフォンは私たちの生活に欠かせないものになりました。"
            "連絡を取ったり、地図を調べたり、買い物をしたり、ほとんどのことが一台でできます。\n\n"
            "しかし、便利になった一方で、問題も増えています。"
            "電車の中や食事のときにも画面を見ている人が多く、人との会話が少なくなったと言われています。"
            "また、長時間使うことで、目が疲れたり、睡眠が浅くなったりすることもあります。\n\n"
            "大切なのは、使う時間と場所を自分で決めることです。"
            "便利な道具に振り回されず、上手に付き合っていきたいものです。"
        ),
        "questions": [
            {"q": "文章说智能手机给生活带来了什么？",
             "options": ["只带来麻烦", "便利，但也带来问题", "完全没有影响", "只用于工作"],
             "answer": 1},
            {"q": "长时间使用手机可能导致什么？",
             "options": ["眼睛疲劳、睡眠变浅", "食欲增加", "记忆力提高", "视力变好"],
             "answer": 0},
            {"q": "作者认为最重要的是什么？",
             "options": ["不用手机", "自己决定使用的时间和场合", "买更贵的手机", "每天多充电"],
             "answer": 1},
        ],
    },
]

# ---------- 扩充题库（分包合并） ----------
from data.reading_pack1 import READING_PACK1
from data.reading_pack2 import READING_PACK2
from data.reading_pack3 import READING_PACK3
from data.reading_pack4 import READING_PACK4

READING_PASSAGES = (
    READING_PASSAGES
    + READING_PACK1
    + READING_PACK2
    + READING_PACK3
    + READING_PACK4
)


def _passage_word_count(p):
    """英语按词计数，日语按字符计数"""
    content = p["content"]
    if p.get("language", "en") == "ja":
        return len([c for c in content if not c.isspace()])
    return len(content.split())


def get_passage_list(language=None):
    """返回文章列表（不含正文与题目，减少传输，按语言过滤）"""
    from models.database import get_language
    lang = language or get_language()
    return [
        {
            "id": p["id"],
            "title": p["title"],
            "category": p["category"],
            "level": p["level"],
            "word_count": _passage_word_count(p),
            "question_count": len(p["questions"]),
            "preview": p["content"][:90] + "...",
        }
        for p in READING_PASSAGES
        if p.get("language", "en") == lang
    ]


def get_passage(pid, language=None):
    """返回单篇文章详情（限定当前语言）"""
    from models.database import get_language
    lang = language or get_language()
    for p in READING_PASSAGES:
        if p["id"] == pid and p.get("language", "en") == lang:
            return p
    return None
