from pathlib import Path
import argparse
from PIL import Image, ImageDraw, ImageFont

parser=argparse.ArgumentParser();parser.add_argument('render');args=parser.parse_args()
root=Path(__file__).parent/'recent_progress_20261129'
render=Path(args.render).resolve()
assert render.is_relative_to(root.resolve())
images=sorted(render.glob('slide-*.png'))
assert len(images)==24
w,h,gap,label=400,225,12,26
im=Image.new('RGB',(4*w+5*gap,6*(h+label)+7*gap),'#E8EEF5')
draw=ImageDraw.Draw(im);font=ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',16)
for i,path in enumerate(images):
    x=gap+(i%4)*(w+gap);y=gap+(i//4)*(h+label+gap)
    tile=Image.open(path).convert('RGB');tile.thumbnail((w,h));im.paste(tile,(x,y))
    draw.text((x,y+h+4),f'{i+1:02} / 24',font=font,fill='#123A66')
out=root/'analysis/24页总览.png';im.save(out);print(out)
