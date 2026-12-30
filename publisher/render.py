import html
import io
import os
import re
import uuid
import warnings
from pathlib import Path

from bs4 import BeautifulSoup
from fastapi import APIRouter, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from markdown_it import MarkdownIt
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from . import db
from .writing import Article

router = APIRouter(prefix="/api")
THEMES = {
    "松石": ("#087F70", "#EAF8F3", "#0D3D3C"),
    "海蓝": ("#2662CF", "#EFF5FF", "#102E67"),
    "琥珀": ("#BA500E", "#FFF4E6", "#692B05"),
}
IMG = r"/api/images/([a-f0-9]{32})"
markdown = MarkdownIt("commonmark", {"html": False, "breaks": True}).enable("table")


def image_path(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise HTTPException(404, "找不到图片")
    return db.DATA / "images" / (key + ".jpg")


def image_bytes(im):
    out = io.BytesIO()
    im.convert("RGB").save(out, format="JPEG", quality=89, optimize=True)
    return out.getvalue()


@router.post("/images")
def upload(file: UploadFile):
    raw = file.file.read(8_000_001)
    if len(raw) > 8_000_000:
        raise HTTPException(400, "请选择小于 8 MB 的图片")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            im = Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "WEBP"))
            if im.width * im.height > 24_000_000:
                raise ValueError()
            im.thumbnail((1600, 1600))
            im = ImageOps.exif_transpose(im).convert("RGBA")
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=im.getchannel("A"))
            key = uuid.uuid4().hex
            image_path(key).write_bytes(image_bytes(bg))
            return {"key": key}
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise HTTPException(400, "请选择有效的 PNG、JPEG 或 WebP，最大 2400 万像素")


@router.get("/images/{key}")
def image(key: str):
    path = image_path(key)
    if not path.exists():
        raise HTTPException(404, "本地图片已丢失")
    return FileResponse(path, media_type="image/jpeg")


def font(size, bold=False):
    path = os.getenv("CJK_FONT") or str(
        Path(os.getenv("WINDIR", r"C:\Windows")) / "Fonts" / ("msyhbd.ttc" if bold else "msyh.ttc")
    )
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        raise HTTPException(400, "未找到微软雅黑字体，请安装中文字体或上传自定义封面")


def cover(a):
    if a.cover:
        if not image_path(a.cover).exists():
            raise HTTPException(400, "自定义封面缺失")
        return image_bytes(ImageOps.fit(Image.open(image_path(a.cover)), (1080, 460)))
    accent, pale, dark = THEMES[a.theme]
    im = Image.new("RGB", (1080, 460), dark)
    draw = ImageDraw.Draw(im)
    for i in range(19):
        draw.ellipse((720 + i * 10, 32 - i * 12, 1390 - i * 10, 702 - i * 12), outline=accent, width=3)
    draw.rounded_rectangle((66, 49, 81, 77), radius=5, fill=pale)
    draw.text((100, 43), a.category[:14], font=font(27, True), fill=pale)
    text = (a.title.strip() or "一篇新的 AI 文章").replace("\n", " ")[:42]
    for size in (74, 68, 60, 54, 48, 44, 39):
        f = font(size, True)
        lines = [""]
        for ch in text:
            if draw.textlength(lines[-1] + ch, font=f) > 866:
                lines.append("")
            lines[-1] += ch
        if len(lines) <= 3:
            break
    y = 225 - len(lines) * (size + 16) / 2
    for line in lines:
        draw.text((61, y), line, font=f, fill="white")
        y += size + 16
    draw.text((66, 380), a.author.strip()[:16] or "AI    /    编辑精选", font=font(23), fill=pale)
    return image_bytes(im)


@router.post("/cover")
def cover_preview(a: Article):
    return Response(cover(a), media_type="image/jpeg")


def layout(a):
    accent, pale, dark = THEMES[a.theme]
    soup = BeautifulSoup(markdown.render(a.text), "html.parser")
    errors = []
    warnings_list = []
    styles = {
        "p": "margin:12px 0 19px;line-height:1.9;word-break:break-word",
        "strong": f"font-weight:700;color:{accent}",
        "blockquote": f"margin:18px 0;background:{pale};padding:2px 16px;border-left:4px solid {accent}",
        "pre": "background:#142336;color:#edf4ff;padding:14px;border-radius:8px;white-space:pre-wrap;word-break:break-all",
        "code": "font-size:14px;font-family:Consolas,monospace;overflow-wrap:anywhere",
        "a": f"color:{accent};text-decoration:underline;word-break:break-all",
        "img": "max-width:100%;display:block;margin:14px auto;border-radius:6px",
        "table": "border-collapse:collapse;width:100%;table-layout:fixed;font-size:14px",
        "th": f"background:{pale};padding:7px;border:1px solid #dce3e9;word-break:break-all",
        "td": "padding:7px;border:1px solid #dce3e9;word-break:break-all",
        "li": "margin:6px 0",
        "ol": "padding-left:23px",
        "ul": "padding-left:23px",
    }
    for tag in soup.find_all():
        if tag.name == "img":
            match = re.fullmatch(IMG, tag.get("src", ""))
            if not match or not image_path(match[1]).is_file():
                errors.append("请用上传配图功能替换外部或丢失的图片")
                tag.decompose()
                continue
        if tag.name == "a":
            if not re.match("^https?://", tag.get("href", "")):
                tag.unwrap()
                continue
            tag["target"] = "_blank"
            tag["rel"] = "noopener noreferrer"
        if tag.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            tag["style"] = (
                f"font-size:20px;line-height:1.55;margin:28px 0 15px;color:{dark};border-left:4px solid {accent};padding-left:10px"
            )
        elif tag.name in styles:
            tag["style"] = styles[tag.name]
    output = f'<section style="font-size:16px;line-height:1.85;color:#263345;letter-spacing:0.4px;word-break:break-word">{soup}'
    if a.refs:
        output += f'<p style="margin:36px 0 8px;color:{accent};font-weight:bold">参考资料</p>'
        for i, r in enumerate(a.refs):
            output += f'<p style="font-size:13px;line-height:1.7;color:#718096;word-break:break-all">[{i + 1}] {html.escape(r.title)}<br/>{html.escape(r.url)}</p>'
    if a.footer:
        output += '<p style="font-size:14px;color:#64748b">' + html.escape(a.footer) + "</p>"
    if a.assisted:
        output += '<p style="font-size:13px;color:#77838b">本文使用 AI 辅助创作。</p>'
    output += "</section>"
    if not 1 <= len(a.title.strip()) <= 32:
        errors.append("标题需要 1 至 32 字")
    if len(a.author) > 16:
        errors.append("作者名最多 16 字")
    if len(a.digest) > 120:
        errors.append("摘要最多 120 字")
    if not a.text.strip():
        errors.append("正文为空")
    if re.search("【待(?:补充|核验|确认).*?】", a.text + a.digest):
        errors.append("尚有待补充或待核验的内容")
    if len(output) >= 20000 or len(output.encode()) >= 1000000:
        errors.append("排版后的正文超过微信长度限制")
    if len(a.refs) < 2:
        warnings_list.append("建议交叉核对多个来源")
    if re.search("永久免费|无限免费|完全免费|亲测|不限量", a.title + a.text):
        warnings_list.append("请核实绝对化表述及亲测记录")
    if a.assisted:
        warnings_list.append("发表时请在微信后台核对 AI 声明和标识")
    if not a.verified:
        errors.append("需要作者确认内容和使用权限")
    return {"html": output, "errors": list(dict.fromkeys(errors)), "warnings": warnings_list}


@router.post("/preview")
def preview(a: Article):
    return layout(a)
