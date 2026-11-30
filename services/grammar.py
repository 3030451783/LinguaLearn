# -*- coding: utf-8 -*-
"""写作语法检测引擎（规则驱动）

检测项：
1. 主谓一致
2. 冠词 a/an 误用
3. 中式英语 / 常见搭配错误
4. 重复词
5. 拼写错误
6. 非正式缩写（正式写作）
7. 标点后缺空格
8. 句子过长
9. 首字母未大写
10. 形容词/介词搭配错误
"""
import re


# ---------- 规则数据 ----------

# 主谓一致：第三人称单数 + 动词原形
THIRD_PERSON_VERBS = {
    "go": "goes", "do": "does", "have": "has", "make": "makes",
    "take": "takes", "come": "comes", "seem": "seems", "look": "looks",
    "feel": "feels", "want": "wants", "need": "needs", "think": "thinks",
    "know": "knows", "say": "says", "get": "gets", "give": "gives",
    "find": "finds", "tell": "tells", "work": "works", "call": "calls",
    "try": "tries", "ask": "asks", "play": "plays", "live": "lives",
    "like": "likes", "help": "helps", "show": "shows", "believe": "believes",
    "consider": "considers", "suggest": "suggests", "provide": "provides",
}

# 中式英语 / 搭配错误
CHINGLISH = {
    r"\blearn knowledge\b": ("acquire knowledge", "learn 不与 knowledge 搭配"),
    r"\bopen the light\b": ("turn on the light", "开灯应为 turn on"),
    r"\bclose the light\b": ("turn off the light", "关灯应为 turn off"),
    r"\bvery much like\b": ("like ... very much", "very much 位置不当"),
    r"\bhow to say\b": ("how do you say", "疑问句语序错误"),
    r"\baccording to my opinion\b": ("in my opinion", "固定表达"),
    r"\bwith the development of\b": ("with the development of", "可用，但注意后接名词"),
    r"\bmore and more people\b": ("a growing number of people", "表达可升级"),
    r"\bin modern society\b": ("in contemporary society", "表达可升级"),
    r"\bplay an important role in\b": ("play a vital role in", "表达可升级"),
    r"\bit is important for us to\b": ("it is crucial that we", "句式可升级"),
}

# 形容词/介词固定搭配错误
COLLOCATION = {
    r"\binterested on\b": "interested in",
    r"\bgood in\b": "good at",
    r"\bdepend of\b": "depend on",
    r"\bconsist in\b": "consist of",
    r"\bafraid from\b": "afraid of",
    r"\bsimilar with\b": "similar to",
    r"\bdifferent with\b": "different from",
    r"\bcapable to\b": "capable of",
    r"\bresponsible of\b": "responsible for",
    r"\bfocus in\b": "focus on",
    r"\bsucceed to\b": "succeed in",
    r"\bapologize for to\b": "apologize to",
}

# 常见拼写错误
SPELLING = {
    "recieve": "receive", "recieved": "received", "definately": "definitely",
    "seperate": "separate", "occured": "occurred", "untill": "until",
    "wich": "which", "teh": "the", "becuase": "because", "thier": "their",
    "accomodate": "accommodate", "comming": "coming", "begining": "beginning",
    "sucess": "success", "enviroment": "environment", "goverment": "government",
    "neccessary": "necessary", "occurrance": "occurrence", "priviledge": "privilege",
    "recomend": "recommend", "tommorow": "tomorrow", "wierd": "weird",
    "adress": "address", "arguement": "argument", "beleive": "believe",
    "concious": "conscious", "existance": "existence", "maintainance": "maintenance",
}

# 正式写作应避免的缩写
INFORMAL = {
    "don't": "do not", "doesn't": "does not", "didn't": "did not",
    "can't": "cannot", "won't": "will not", "isn't": "is not",
    "aren't": "are not", "wasn't": "was not", "weren't": "were not",
    "it's": "it is", "I'm": "I am", "you're": "you are",
    "they're": "they are", "we're": "we are", "that's": "that is",
}

# 常见错误句式
WRONG_PATTERNS = [
    (r"\bI am agree\b", "I agree", "agree 是动词，不加 be"),
    (r"\bI am interesting in\b", "I am interested in", "人用 -ed，物用 -ing"),
    (r"\bI very like\b", "I like ... very much", "very 不能直接修饰动词"),
    (r"\bthere have\b", "there is / there are", "there be 结构不用 have"),
    (r"\balthough.*?\bbut\b", "although ... ,", "although 与 but 不能连用"),
    (r"\bbecause.*?\bso\b", "because ... ,", "because 与 so 不能连用"),
    (r"\bthe society\b", "society", "泛指社会时通常不加冠词"),
    (r"\bthe nature\b", "nature", "泛指自然时通常不加冠词"),
    (r"\bmost of people\b", "most people", "most 直接修饰名词"),
]

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _add(issues, itype, severity, message, suggestion="", matched=""):
    issues.append({
        "type": itype,
        "severity": severity,
        "message": message,
        "suggestion": suggestion,
        "matched": matched,
    })


def analyze(text):
    """分析英文作文，返回问题列表与语法分"""
    issues = []
    if not text or not text.strip():
        return {"issues": [], "score": 0, "word_count": 0,
                "sentence_count": 0, "summary": {}}

    raw = text.strip()

    # 1. 主谓一致
    for verb, correct in THIRD_PERSON_VERBS.items():
        pattern = rf"\b(he|she|it)\s+{verb}\b"
        for m in re.finditer(pattern, raw, re.IGNORECASE):
            _add(issues, "主谓一致", "high",
                 f"第三人称单数后用 {correct}，不是 {verb}",
                 f"{m.group(0)} -> {m.group(1)} {correct}", m.group(0))

    # 2. 冠词 a/an
    for m in re.finditer(r"\ba\s+([aeiouAEIOU]\w*)", raw):
        _add(issues, "冠词", "medium",
             f"元音音素开头的词前应用 an：{m.group(1)}",
             f"a {m.group(1)} -> an {m.group(1)}", m.group(0))
    for m in re.finditer(r"\ban\s+([bcdfghjklmnpqrstvwxyzBCDFGHJKLMNPQRSTVWXYZ]\w*)", raw):
        _add(issues, "冠词", "medium",
             f"辅音音素开头的词前应用 a：{m.group(1)}",
             f"an {m.group(1)} -> a {m.group(1)}", m.group(0))

    # 3. 中式英语
    for pattern, (better, reason) in CHINGLISH.items():
        for m in re.finditer(pattern, raw, re.IGNORECASE):
            _add(issues, "中式表达", "medium",
                 f"建议改为更地道的表达（{reason}）",
                 f"{m.group(0)} -> {better}", m.group(0))

    # 4. 固定搭配
    for pattern, better in COLLOCATION.items():
        for m in re.finditer(pattern, raw, re.IGNORECASE):
            _add(issues, "搭配错误", "high",
                 "介词搭配错误", f"{m.group(0)} -> {better}", m.group(0))

    # 5. 常见错误句式
    for pattern, better, reason in WRONG_PATTERNS:
        for m in re.finditer(pattern, raw, re.IGNORECASE):
            _add(issues, "句式错误", "high", reason,
                 f"{m.group(0)} -> {better}", m.group(0))

    # 6. 拼写错误
    for wrong, right in SPELLING.items():
        for m in re.finditer(rf"\b{wrong}\b", raw, re.IGNORECASE):
            _add(issues, "拼写", "medium",
                 f"疑似拼写错误：{wrong}", f"{wrong} -> {right}", m.group(0))

    # 7. 非正式缩写
    informal_found = []
    for short, full in INFORMAL.items():
        if re.search(rf"\b{re.escape(short)}\b", raw, re.IGNORECASE):
            informal_found.append(short)
    if informal_found:
        sample = ", ".join(informal_found[:4])
        _add(issues, "正式度", "low",
             f"正式写作建议避免缩写：{sample}",
             "改为完整形式，如 do not / it is", sample)

    # 8. 重复词
    for m in re.finditer(r"\b(\w+)\s+\1\b", raw, re.IGNORECASE):
        _add(issues, "重复", "medium",
             "单词重复出现", f"删除多余的 {m.group(1)}", m.group(0))

    # 9. 标点后缺空格
    punct_issues = 0
    for m in re.finditer(r"[,;:](?=[A-Za-z])", raw):
        punct_issues += 1
    if punct_issues:
        _add(issues, "标点", "low",
             f"有 {punct_issues} 处标点后缺少空格", "逗号、分号后应加一个空格", "")

    # 10. 句子过长
    sentences = [s.strip() for s in re.split(r"[.!?]+", raw) if s.strip()]
    long_sentences = [s for s in sentences if len(s.split()) > 40]
    if long_sentences:
        _add(issues, "句子长度", "low",
             f"有 {len(long_sentences)} 个句子超过 40 词，建议拆分",
             "长句拆成 2-3 个短句，逻辑更清晰", "")

    # 11. 首字母未大写
    if raw and raw[0].islower():
        _add(issues, "格式", "medium", "文章首字母未大写", raw[0].upper() + raw[1:3], raw[:3])

    # 12. 段落检查
    paragraphs = [p for p in raw.split("\n") if p.strip()]
    if len(paragraphs) == 1 and len(raw.split()) > 120:
        _add(issues, "结构", "low",
             "全文只有一个段落，建议分段", "按引入-论证-总结分为 3 段", "")

    # 统一排序：严重程度优先
    issues.sort(key=lambda i: SEVERITY_ORDER.get(i["severity"], 3))

    # 扣分：high 8分 / medium 4分 / low 2分，最多扣 40
    deduction = 0
    for i in issues:
        deduction += {"high": 8, "medium": 4, "low": 2}.get(i["severity"], 2)
    grammar_score = max(60, 100 - min(deduction, 40))

    words = len(raw.split())
    sentence_count = len(sentences)
    avg_len = round(words / sentence_count, 1) if sentence_count else 0

    return {
        "issues": issues,
        "score": grammar_score,
        "word_count": words,
        "sentence_count": sentence_count,
        "avg_sentence_length": avg_len,
        "summary": {
            "high": sum(1 for i in issues if i["severity"] == "high"),
            "medium": sum(1 for i in issues if i["severity"] == "medium"),
            "low": sum(1 for i in issues if i["severity"] == "low"),
        },
    }
