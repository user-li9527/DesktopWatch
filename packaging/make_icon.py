"""Draw the Windows icon at high resolution and export the shell's standard sizes."""
from pathlib import Path

from PIL import Image, ImageDraw


size = 768
tile = Image.new("RGBA", (size, size))
pixels = tile.load()
for y in range(size):
    for x in range(size):
        light = max(0, 1 - (x + 1.3*y)/(size*1.55))
        pixels[x,y] = (round(12+22*light), round(25+39*light),
                       round(33+54*light), 255)
mask = Image.new("L", tile.size)
ImageDraw.Draw(mask).rounded_rectangle((37, 37, 730, 730), radius=160, fill=255)
tile.putalpha(mask)
draw = ImageDraw.Draw(tile)
draw.rounded_rectangle((40, 40, 727, 727), radius=157, outline="#365263", width=6)

shield = [(384, 132), (566, 201), (566, 370), (550, 442), (515, 508),
          (457, 568), (384, 613), (311, 568), (253, 508), (218, 442),
          (202, 370), (202, 201)]
draw.polygon(shield,fill="#112932")
draw.line(shield+[shield[0]],fill="#73e4c2",width=24,joint="curve")
draw.arc((207, 271, 561, 487), 220, 320, fill="#e6fff8", width=19)
draw.arc((207, 131, 561, 347), 40, 140, fill="#e6fff8", width=19)
draw.ellipse((352, 276, 416, 340),fill="#73e4c2")
draw.ellipse((363, 286, 384, 307),fill="#f0fff9")

output = Path(__file__).with_name("DesktopWatch.ico")
tile.save(output,sizes=[(s,s) for s in (16,24,32,48,64,128,256)])
