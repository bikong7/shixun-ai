from PIL import Image, ImageDraw

im = Image.new("RGBA", (256, 256))
d = ImageDraw.Draw(im)
d.rounded_rectangle((0, 0, 255, 255), radius=59, fill="#087d69")
d.polygon([(128, 44), (219, 88), (128, 132), (37, 88)], fill="white")
for y in [130, 170]:
    d.line([(43, y), (128, y + 41), (213, y)], fill="#d8fff1", width=15, joint="curve")
im.save("Shixun.ico", sizes=[(x, x) for x in (16, 32, 48, 64, 128, 256)])
