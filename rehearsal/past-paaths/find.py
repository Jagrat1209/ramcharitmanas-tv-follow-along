import re,json,sys
from pathlib import Path
book=sorted(json.loads(Path('passages.json').read_text('utf8'))['passages'],key=lambda x:x['order'])
def show(i):
 s=book[i]
 print(i,s["id"],s["form"]," ".join(s["lines"]))
for a in sys.argv[1:]:
 if a[0].isdigit():
  lo,*hi=map(int,a.split("-"))
  for i in range(lo,(hi or [lo])[0]+1): show(i)
 else:
  for i,s in enumerate(book):
   if re.search(a,"".join("".join(s['lines']).split())): show(i)
