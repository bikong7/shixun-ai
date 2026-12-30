"""Choose practical article ideas from the public information in a topic."""

import math
import re

from . import db, sources

LIMIT = 10
HOSTING = re.compile(
    r"(?<![a-z])vps(?![a-z])|云(?:服务器|主机|电脑)|虚拟(?:机|主机)|云端实例|免费服务器|cloud (?:server|vm|instance)|virtual private server|虚拟专用服务器",
    re.IGNORECASE,
)
HOW = re.compile(
    r"教程|手把手|如何用|如何在|怎么用|保姆级|实操|实战|步[骤搭]|步搞定|一键部署|从零|指南|how to |step[- ]by[- ]step|tutorial|^build |^deploy ",
    re.IGNORECASE,
)
SKILL = re.compile(
    r"(?<![a-z])skills?(?![a-z])|技能包|智能体技能|插件|扩展程序|(?:browser|chrome|code) extension|\bmcp (?:server|tool)\b|add-on",
    re.IGNORECASE,
)
TOOL = re.compile(
    r"开源|工具|软件|客户端|桌面版|应用程序|下载|安装|小程序|编辑器|转换器|助手|自动化|show hn:|open.source|desktop|self.host|\bcli\b|\bapp\b|\btool\b",
    re.IGNORECASE,
)
DO = re.compile(
    r"转换|转为|转成|导出|提取|抓取|生成|备份|转写|转录|翻译|压缩|搭建|部署|安装|下载|配置|批量|自动|识别|整理|剪辑|抠图|总结|去除|同步|创建|搭出|构建|实现|录制|可视化|问答|搜索|申请|领取|注册|速查|一键|索引|推理|对话|上手|^\s*(?:build|deploy) |(?:\b(?:convert|build|generate|install|summarize|download|extract|transcribe|create|track|chat|deploy|translate|compare|run|search|record|turn|automate|export|rewind|organize|backup|self.host|edit|operate|watch|control|manage|host|sync|reduce)s?\b)|\b(?:automation|transcription|inference|editor|searchable)\b",
    re.IGNORECASE,
)
SKIP = re.compile(
    r"jailbreak|uncensored|破甲|越狱|绕过限制|refusal retry|账号交易|中转站|破解|绕过审核|跨区解锁|投融资|融资|业绩|股价|财报|收购|裁员|漏洞|遭攻击|泄露|被盗|被曝|暴涨|停止服务|不再免费|免费.*(?:取消|终止)|(?:取消|结束)免费|已过期|已失效|跑路|chatgpt.trading|解锁.*限制|如何看待|为什么|求推荐|求助",
    re.IGNORECASE,
)
SALES = re.compile(
    r"排行榜|盘点|哪家强|评选|年度榜单|最新消息|行业趋势|市场规模|峰会|开幕|大会|正式官宣|炒作|how .+ (?:became|helped) ",
    re.IGNORECASE,
)
# Capability labels describe the task to check, never claim it has been tested.
CAPABILITIES = [
    (r"video to markdown|video-to-markdown", "把视频转成 Markdown 笔记"),
    (r"video.{0,15}(?:qa|question answering)|视频问答", "通过问答定位视频片段"),
    (r"voice .{0,6}screen agent|voice control", "用语音操作电脑"),
    (r"knowledge graph|知识图谱", "从资料构建知识图谱"),
    (r"phone agent|手机自动化", "让手机自动执行重复操作"),
    (r"offline voice|离线语音", "实现离线语音对话"),
    (r"(?=.*(?:pdf|文档))(?=.*(?:markdown|转成 md))", "把文档转换为 Markdown"),
    (r"speech.to.text|transcrib|语音转文字", "把语音转成文字"),
    (r"background remov|自动抠图", "自动去除图片背景"),
    (r"backup|备份", "备份数据"),
    (r"vector graphics editor", "编辑矢量图形"),
    (r"compare answers", "对比多个模型的回答"),
    (r"desktop agent.*rewind", "撤回桌面助手执行的操作"),
    (r"local llm inference|本地推理|llm inference.*apple silicon", "在本机运行大模型"),
    (r"searchable knowledge|知识库问答", "建立可检索的知识库"),
    (r"code2video", "用代码生成视频"),
    (r"ontology with provenance", "把多种资料整理成可追溯的知识模型"),
    (r"(?=.*(?:subtitle|字幕))(?=.*(?:translat|翻译))", "翻译视频字幕"),
    (r"search papers|论文检索|检索论文", "检索论文并核对原文"),
    (r"screen record|录屏", "录制屏幕操作"),
    (r"ocr\b|文字识别", "从图片中提取文字"),
    (r"file sync|文件同步", "同步多台设备上的文件"),
    (r"批量重命名|batch rename", "批量重命名文件"),
    (r"web scraping|网页抓取", "从网页提取结构化数据"),
    (r"markdown.{0,12}(?:to|转成|导出为) (?:docx|word)", "把 Markdown 导出为 Word 文档"),
    (r"workflow automation|自动化工作流", "配置自动化工作流"),
    (r"video edit|视频剪辑", "剪辑视频"),
    (r"image generat|text.to.image|文生图", "用文字生成图片"),
    (r"pdf.{0,8}(?:merg|合并)|合并.*pdf", "合并多份 PDF 文件"),
    (r"(?=.*(?:rag|知识库))(?=.*(?:部署|搭建|build|deploy))", "搭建可查询的知识库"),
]
CAPABILITIES = [(re.compile(k, re.IGNORECASE), v) for k, v in CAPABILITIES]


def classify(item, hot):
    title = item["title"]
    github = item["source"] == "GitHub"
    text = title + " " + item["excerpt"][:320]
    if SKIP.search(text) or SALES.search(title) or sources.NOISE.search(title):
        return
    material = text if github else title
    if item["source"] == "Google 资讯":
        material = title.rsplit(" - ", 1)[0]
    cap = next((label for rule, label in CAPABILITIES if rule.search(material)), "")
    free = bool(
        re.search(
            r"免费|限免|试用|赠送|白嫖|零成本|0元|免付费|(?<![-a-z])free\b|\btrial\b",
            material,
            re.IGNORECASE,
        )
    )
    task = bool(cap or DO.search(material))
    if free and HOSTING.search(material) and not github:
        return "免费 VPS", cap
    if (
        free
        and re.search(r"API|接口|额度|算力|云存储|GPU", material, re.IGNORECASE)
        and re.search(r"试用|申请|领取|注册|赠送|额度|credits|trial", material, re.IGNORECASE)
    ):
        return "免费资源", cap
    if SKILL.search(material) and task and (not github or item["excerpt"]):
        return "Skill / 插件", cap
    if HOW.search(title) and task and not github:
        return "实战教程", cap
    if github and item["excerpt"] and (task or hot):
        return "GitHub 项目", cap
    if not github and TOOL.search(title) and task:
        return "实用软件", cap


def evaluate(item, source_count, now, activity):
    github = item["source"] == "GitHub"
    obs = activity.get(item["url"], {}) if github else {}
    created = item["published"] or item["seen"]
    age = max(0, now - max(created, obs.get("pushed", 0)))
    growth = obs.get("change") if now - (obs.get("since") or 0) <= 7 * 86400 else None
    stars = item["heat"] if github else 0
    hot = github and ((growth or 0) >= 100 or (stars >= 1000 and now - created <= 30 * 86400))
    if age > 30 * 86400 and not hot:
        return
    match = classify(item, hot)
    if not match:
        return
    kind, task = match
    if kind in ("免费资源", "免费 VPS") and age > 7 * 86400:
        return
    title = item["title"]
    name = title.rsplit("/", 1)[-1] if github else title
    if github and task:
        headline = f"{name} 上手：{task}"
    elif github:
        purpose = re.split(r"[。！!|]|\.\s|https?://", item["excerpt"])[0].strip()[:68]
        if not purpose:
            return
        headline = f"{name} 上手：{purpose}"
    elif task and not re.search("[一-龥]", title):
        tool = re.split(r"\s+[–—-]\s+", re.sub(r"^Show HN:\s*", "", title, flags=re.IGNORECASE))[0]
        headline = f"{tool} 上手：{task}" if len(tool) <= 30 else task + "：从准备到验证"
    else:
        headline = re.sub(r"^Show HN:\s*", "", title, flags=re.IGNORECASE)
        if item["source"] == "Google 资讯":
            headline = headline.rsplit(" - ", 1)[0]
    if kind in ("免费 VPS", "免费资源"):
        plan = [
            "找到官方申请入口，核对地区和新用户资格",
            "记录领取步骤、额度、有效期和绑卡要求",
            "验证可用范围，说明到期计费和关闭服务的方法",
        ]
    elif kind == "Skill / 插件":
        plan = [
            "核对仓库、适用客户端和所需权限",
            "按文档安装，在空白项目里启用",
            "用同一条指令对照安装前后的结果",
        ]
    elif github:
        plan = [
            "查阅 README、许可证及系统要求",
            "按项目文档安装，记录依赖和配置",
            "跑通一个最小示例，对照实际输出和限制",
        ]
    else:
        plan = [
            "明确读者要解决的问题和准备条件",
            "逐步记录操作入口、输入样例和关键设置",
            "展示结果，补充常见错误和解决办法",
        ]
    if task and kind not in ("免费资源", "免费 VPS"):
        plan[-1] = f"演示「{task}」，对照输入和实际结果，记录限制"
    pref = {
        "免费 VPS": 30,
        "Skill / 插件": 27,
        "实战教程": 30,
        "实用软件": 28,
        "GitHub 项目": 22,
        "免费资源": 27,
    }
    detail = {
        "选题匹配": pref[kind],
        "可操作性": 25 if task or kind in ("免费 VPS", "实战教程") else (21 if not github else 14),
        "热度": min(
            20,
            (round(math.log10(stars + 1) * 3) + 5 * hot + min(5, max(0, growth or 0) // 50))
            if github
            else round(math.log10(item["heat"] + 1) * 5),
        ),
        "时效": max(0, 15 - int(age / 172800)),
        "资料": min(
            10,
            4
            + 3 * bool(item["excerpt"])
            + 3 * (source_count > 1 or github or item["source"] in sources.OFFICIAL),
        ),
    }
    return {
        "category": kind,
        "headline": headline,
        "plan": plan,
        "detail": detail,
        "score": sum(detail.values()),
        "stars": stars,
        "growth": growth,
        "since": obs.get("since"),
        "hot": hot,
        "primary": item["id"],
        "capability": task if github else "",
    }


def select(groups, batch=None, activity=None):
    now = db.now()
    ranked = []
    for t in groups:
        items = t["items"]
        count = len({i["source"] for i in items})
        choices = [x for i in items if (x := evaluate(i, count, now, activity or {}))]
        if not choices:
            continue
        best = max(choices, key=lambda x: x["score"])
        t.update(best)
        items.sort(key=lambda i: i["id"] != t["primary"])
        if t["mark"] != "ignored" and (batch is None or t["id"] in batch):
            ranked.append(t)
    ranked.sort(key=lambda t: (t["score"], t["newest"], t["id"]), reverse=True)
    seen = set()
    selected = []
    for t in ranked:
        angle = t["capability"]
        if angle and angle in seen:
            continue
        seen.add(angle)
        selected.append(t["id"])
        t["rank"] = len(selected)
        if len(selected) == LIMIT:
            break
    return selected
