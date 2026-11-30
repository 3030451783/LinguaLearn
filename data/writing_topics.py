# -*- coding: utf-8 -*-
"""写作训练题库

字段：
  id          唯一标识
  language    en / ja
  category    议论文 / 说明文 / 应用文 / 书信 / 图表作文 ...
  level       CET-4 / CET-6 / IELTS / TOEFL / JLPT N3 ...
  title       中文（或日文）题目
  content     题目要求（考试指令原文）
  target_words 目标词数
  target_time  建议分钟数
  sample      范文或参考提纲
"""

from data.writing_pack1 import WRITING_PACK1
from data.writing_pack2 import WRITING_PACK2
from data.writing_pack3 import WRITING_PACK3
from data.writing_pack4 import WRITING_PACK4

BASE_TOPICS = [
    {
        "id": "en_private_cars",
        "language": "en",
        "category": "议论文",
        "level": "CET-6",
        "title": "议论文: 是否应该限制私家车？",
        "content": "Directions: For this part, you are allowed 30 minutes to write a short essay on whether private cars should be limited. You should write at least 150 words but no more than 200 words.",
        "target_words": 150,
        "target_time": 30,
        "sample": """Should Private Cars Be Limited?

There is a growing awareness that private cars should be limited in large cities. The reasons are manifold.

For one thing, the sheer number of private cars has led to severe traffic congestion, which wastes valuable time and energy of city dwellers. A case in point is Beijing, where commuters spend an average of two hours daily stuck in traffic jams.

For another, excessive car use contributes significantly to air pollution and greenhouse gas emissions. Environmental protection is an urgent issue that demands immediate action from all sectors of society.

Nevertheless, it is undeniable that private cars offer unparalleled convenience. A balanced approach might be to promote public transportation while implementing measures such as carpooling and vehicle purchase restrictions.

In light of the above discussion, limiting private cars in urban areas is a necessary step toward building sustainable and livable cities.""",
    },
    {
        "id": "en_online_learning",
        "language": "en",
        "category": "说明文",
        "level": "CET-6",
        "title": "说明文: 线上学习的利弊",
        "content": "Directions: For this part, you are allowed 30 minutes to write a short essay on the advantages and disadvantages of online learning. You should write at least 150 words.",
        "target_words": 150,
        "target_time": 30,
        "sample": """Online Learning: Pros and Cons

It is widely acknowledged that online learning has transformed education in remarkable ways. Both advantages and disadvantages deserve careful consideration.

On the plus side, online courses offer unparalleled accessibility and flexibility. Students can learn at their own pace, from anywhere with internet access. This has democratized education, making quality courses available to learners worldwide.

On the flip side, however, online learning lacks face-to-face interaction, which is crucial for deep understanding and motivation. Many students struggle with self-discipline in a virtual environment. Technical issues and limited hands-on experience further compound these challenges.

To summarize, taking all factors into consideration, online learning is a valuable complement to traditional education rather than a replacement. The optimal approach combines the best of both worlds.""",
    },
    {
        "id": "en_library_letter",
        "language": "en",
        "category": "应用文",
        "level": "CET-6",
        "title": "应用文: 给校长的建议信",
        "content": "Directions: For this part, you are allowed 25 minutes to write a letter to your university president, suggesting improvements to the campus library. You should write at least 120 words.",
        "target_words": 120,
        "target_time": 25,
        "sample": """Dear President,

I am writing to suggest several improvements to our campus library, which would greatly enhance the learning experience for all students.

First, I would recommend extending the library's operating hours during exam weeks. Currently closing at 10 PM, many students find it inconvenient during peak study periods. Second, the library could benefit from adding more group study rooms equipped with projectors and whiteboards, as group projects are increasingly common in our curriculum. Finally, updating the digital resources and providing free access to academic journals would significantly support research activities.

I believe these changes would make our library a more valuable resource for the entire university community.

Yours sincerely,
A Concerned Student""",
    },
    {
        "id": "ja_my_day",
        "language": "ja",
        "category": "作文",
        "level": "JLPT N4",
        "title": "作文: 私の一日",
        "content": "あなたの一日について、200字ぐらいの日本語で書きなさい。朝起きてから夜寝るまでのことを、時間の順番に書いてください。",
        "target_words": 200,
        "target_time": 30,
        "sample": """私の一日

私は毎朝七時に起きます。顔を洗って、朝ごはんを食べます。朝ごはんはパンと卵です。

八時に家を出て、電車で学校へ行きます。学校まで三十分かかります。午前中は日本語を勉強します。昼休みに友だちと食堂で昼ごはんを食べます。

午後は図書館で宿題をします。五時に家へ帰ります。夜は家族と晩ごはんを食べて、少しテレビを見ます。十一時に寝ます。

毎日忙しいですが、とても楽しいです。""",
    },
    {
        "id": "ja_smartphone",
        "language": "ja",
        "category": "说明文",
        "level": "JLPT N3",
        "title": "説明文: スマートフォンと生活",
        "content": "スマートフォンが私たちの生活に与えた影響について、300字ぐらいの日本語で説明しなさい。よい点と問題点の両方を書いてください。",
        "target_words": 300,
        "target_time": 30,
        "sample": """スマートフォンと私たちの生活

今、スマートフォンは私たちの生活に欠かせないものになりました。連絡を取ったり、地図を調べたり、買い物をしたり、ほとんどのことが一台でできます。

しかし、便利になった一方で、問題も増えています。電車の中や食事のときにも画面を見ている人が多く、人との会話が少なくなりました。また、長時間使うと、目が疲れたり、睡眠が浅くなったりします。

大切なのは、使う時間と場所を自分で決めることです。便利な道具に振り回されず、上手に付き合っていきたいと思います。""",
    },
    {
        "id": "ja_hanami_letter",
        "language": "ja",
        "category": "手紙",
        "level": "JLPT N4",
        "title": "手紙: 友だちへの招待状",
        "content": "友だちに手紙を書いて、週末の花見に招待してください。200字ぐらいの日本語で、日時と場所を書いてください。",
        "target_words": 200,
        "target_time": 25,
        "sample": """田中さんへ

お元気ですか。だんだん暖かくなってきましたね。

今度の日曜日に、みんなで公園へ花見に行きます。午前十時に駅の前で会いましょう。お弁当とお茶は私が用意します。天気がよければ、夕方までゆっくり楽しみたいと思います。

田中さんもぜひ一緒に行きませんか。返事を待っています。

山田より""",
    },
]

WRITING_TOPICS = (
    BASE_TOPICS + WRITING_PACK1 + WRITING_PACK2 + WRITING_PACK3 + WRITING_PACK4
)


def get_writing_topics(language=None):
    """按语言返回写作题目列表"""
    from models.database import get_language
    lang = language or get_language()
    result = []
    for t in WRITING_TOPICS:
        if t.get("language", "en") != lang:
            continue
        result.append({
            "id": t["id"],
            "category": t.get("category", ""),
            "level": t.get("level", ""),
            "title": t["title"],
            "content": t["content"],
            "target_words": t.get("target_words", 150),
            "target_time": t.get("target_time", 30),
            "sample": t.get("sample", ""),
        })
    return result
