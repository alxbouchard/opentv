"""Pack the original media into one HTML attachment."""
import base64, sys
from pathlib import Path
root=Path(__file__).resolve().parent
s=(root/'index.html').read_text()
for name, mime in [('nuit.jpg','image/jpeg'),('nuit.mp4','video/mp4')]:
    key='"'+name+'"'
    assert s.count(key)==1
    s=s.replace(key,'"data:'+mime+';base64,'+base64.b64encode((root/name).read_bytes()).decode()+'"')
Path(sys.argv[1]).write_text(s)
