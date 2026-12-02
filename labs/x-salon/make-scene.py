"""Original landscape for the offline demo. Requires Pillow and ffmpeg."""
import math, random, subprocess
from pathlib import Path
from PIL import Image, ImageDraw
out=Path(__file__).resolve().parent
w,h=480,300
rng=random.Random(17)
stars=[(rng.randrange(w),rng.randrange(125),rng.randrange(1,3)) for _ in range(80)]
enc=subprocess.Popen(['ffmpeg','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r','15','-i','-','-an','-c:v','libx264','-crf','26','-pix_fmt','yuv420p','-movflags','+faststart',str(out/'nuit.mp4')],stdin=subprocess.PIPE)
for i in range(90):
 im=Image.new('RGB',(w,h)); d=ImageDraw.Draw(im)
 for y in range(h):
  t=y/h; d.line((0,y,w,y),fill=(int(18+100*t),int(36+93*t),int(72+68*t)))
 for x,y,r in stars: d.ellipse((x,y,x+r,y+r),fill=(183,213,225))
 d.ellipse((311,60-i*.09,355,104-i*.09),fill=(255,217,165))
 for layer,level,color in [(0,146,(52,87,109)),(1,172,(31,64,79)),(2,198,(15,45,56))]:
  line=[(x,int(level+17*math.sin(x/44+layer*2+i*.001)+12*math.cos(x/25+layer))) for x in range(-2,w+3,3)]; d.polygon(line+[(w,h),(0,h)],fill=color)
 d.polygon([(0,215),(w,192),(w,h),(0,h)],fill=(39,79,97));
 for k in range(52):
  y=219+(k*19)%85; x=(k*53+i*(1+k%2))%(w+40)-20; d.line((x,y,x+7+k%18,y),fill=(67,108,120))
 for x in range(-20,w,15):
  y=int(285+12*math.sin(x/44)); ht=14+int(11*math.sin(x/12));d.polygon([(x-12,y+8),(x,y-ht),(x+11,y+8)],fill=(8,31,39));d.rectangle((x-12,min(h,y+8),x+12,h),fill=(8,31,39))
 if i==0: im.save(out/'nuit.jpg',quality=88)
 enc.stdin.write(im.tobytes())
enc.stdin.close();assert enc.wait()==0
