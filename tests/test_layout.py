import io
from PIL import Image


def test_cover(client):
    a = {
        "title": "测试我的免费 AI 接口",
        "verified": True,
        "text": "## 第一章\n\n**正文** <script>alert(2)</script>\n\n![xx](https://example.com/x)",
    }
    r = client.post("/api/preview", json=a).json()
    assert "<script>" not in r["html"] and "<strong" in r["html"] and r["errors"]
    data = client.post("/api/cover", json=a).content
    im = Image.open(io.BytesIO(data))
    assert im.size == (1080, 460) and len(set(im.crop((50, 130, 600, 320)).getdata())) > 10
    key = client.post("/api/images", files={"file": ("abc.jpg", data)}).json()["key"]
    a["text"] = f"![内部图片](/api/images/{key})"
    assert client.post("/api/preview", json=a).json()["errors"] == []
    assert client.get("/api/images/" + key).content
