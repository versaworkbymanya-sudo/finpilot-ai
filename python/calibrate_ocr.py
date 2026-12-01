"""Synthetic ID-only calibration. No invoice or human data leaves the machine."""
import io
import json
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from documents import _ocr, document_lines


def run():
    rows = []
    for i in range(32):
        suffix = "QO" if (i//2)%3 == 0 else "73"
        expected = f"FP-{1700+i}-{suffix}"
        img = Image.new("L", (580, 78), 255)
        font = ImageFont.truetype("DejaVuSans.ttf", 30)
        ImageDraw.Draw(img).text((15, 10), "Invoice number: "+expected, font=font, fill=0)
        factor = [1, .76, .32, .21][(i//2)%4]
        small = img.resize((round(img.width*factor), round(img.height*factor)))
        buf = io.BytesIO()
        small.resize(img.size).filter(ImageFilter.GaussianBlur(0.3)).save(buf,"PNG")
        result = _ocr(buf.getvalue())
        record = document_lines([(1, result, "OCR")])
        score = record["evidence"].get("number", {}).get("ocr_score", 0)
        rows.append((i%2, score, record["fields"].get("number") == expected))
    dev = [r for r in rows if r[0]==0]
    def loss(t):
        return sum((4 if not good and score>=t else int(good and score<t)) for _,score,good in dev)
    cutoff = min(range(0,101), key=lambda t:(loss(t),-t))
    def stats(group):
        return {"examples":len(group),"recognized":sum(g for _,s,g in group),
                "incorrect_accepted":sum(not g and s>=cutoff for _,s,g in group),
                "correct_sent_to_review":sum(g and s<cutoff for _,s,g in group)}
    return {"threshold":cutoff,"development":stats(dev),"held_out":stats([r for r in rows if r[0]==1])}


if __name__ == "__main__":
    print(json.dumps(run(),indent=2))
