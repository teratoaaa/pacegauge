"""Renders scenes.json to out.mp4.  Usage: python3 render.py

Each scene: title, say (narration), seconds (scene length), color, motion.
motion: "none"  = still card
        "drift" = a disc moves across the card
        "rays"  = short waves spread out from the disc, one after another
"""
import json, math, subprocess, tempfile, os
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 640, 360, 20
FONT = "/System/Library/Fonts/Helvetica.ttc"
font = ImageFont.truetype(FONT, 40)


def frame(scene, t):
    im = Image.new("RGB", (W, H), scene["color"])
    d = ImageDraw.Draw(im)
    p = t / scene["seconds"]
    x = 120 + (400 * p if scene["motion"] == "drift" else 0)
    d.ellipse([x - 50, 90, x + 50, 190], fill="#fff4c9")
    if scene["motion"] == "rays":
        for k in range(6):
            r = 60 + (t * 90 + k * 80) % 480
            d.arc([x - r, 140 - r, x + r, 140 + r], -50, 50, fill="#ffffff", width=8)
    d.text((40, 225), scene["title"], font=font, fill="white")
    return im.tobytes()


scenes = json.load(open("scenes.json"))
with tempfile.TemporaryDirectory() as tmp:
    parts = []
    for i, s in enumerate(scenes):
        voice, part = f"{tmp}/{i}.aiff", f"{tmp}/{i}.mp4"
        subprocess.run(["say", "-v", "Samantha", "-o", voice, s["say"]], check=True)
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                              "-r", str(FPS), "-i", "-", "-i", voice, "-af", "apad", "-t", str(s["seconds"]),
                              "-pix_fmt", "yuv420p", "-ar", "44100", "-ac", "1", part], stdin=subprocess.PIPE)
        for n in range(math.ceil(s["seconds"] * FPS)):
            p.stdin.write(frame(s, n / FPS))
        p.stdin.close()
        if p.wait():
            raise SystemExit("ffmpeg failed")
        parts.append(part)
    with open(f"{tmp}/list.txt", "w") as fh:
        fh.writelines(f"file '{p}'\n" for p in parts)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", f"{tmp}/list.txt",
                    "-c:v", "copy", "-c:a", "aac", "out.mp4"], check=True)
print("wrote out.mp4")
