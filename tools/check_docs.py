"""Validate local Markdown links/anchors and generated SVG structure without network access."""
import json,re,xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote
root=Path(__file__).resolve().parents[1]
files=sorted(set(root.glob('*.md'))|set((root/'docs').rglob('*.md'))|{root/'app/public_tls/README.md'})
problems=[];links=0

def slug(text):
 text=re.sub(r'<[^>]+>','',text).lower().strip()
 return ''.join(char for char in text if char.isalnum() or char in '-_ ').replace(' ','-')
for path in files:
 text=path.read_text(encoding='utf-8-sig');text=re.sub(r'```.*?```','',text,flags=re.S)
 for match in re.finditer(r'!?\[[^\]\n]*\]\(([^\s)]+)\)',text):
  destination=unquote(match[1]).strip('<>')
  if re.match(r'[a-zA-Z]+:',destination):continue
  name,_,anchor=destination.partition('#');target=(path.parent/name).resolve() if name else path
  links+=1
  if not target.exists():problems.append({'file':str(path.relative_to(root)),'reason':'missing_target','target':destination});continue
  if anchor and target.suffix=='.md':
   headings={slug(value) for _,value in re.findall(r'(?m)^(#{1,6})\s+(.+)$',target.read_text(encoding='utf-8-sig'))}
   if anchor not in headings:problems.append({'file':str(path.relative_to(root)),'reason':'missing_heading','target':destination})
svgs=list((root/'docs/assets').glob('*.svg'))
for path in svgs:
 try:ET.parse(path)
 except ET.ParseError:problems.append({'file':str(path.relative_to(root)),'reason':'invalid_svg'})
print(json.dumps({'documents':len(files),'local_links':links,'svg_files':len(svgs),'errors':problems}))
raise SystemExit(bool(problems))
