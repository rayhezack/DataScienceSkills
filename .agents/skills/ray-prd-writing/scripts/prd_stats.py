"""PRD 篇幅检查：正文字数、各章节、每个步骤、重复句、残留占位符。
用法：python3 prd_stats.py 正文.xml（或 docs +fetch 存下来的 JSON）。字数 = 汉字 + 英文单词。只提醒，不拦截。"""
import collections,html,json,re,sys
BODY,STEP=3500,350
s=open(sys.argv[1],encoding='utf-8').read()
if s.lstrip().startswith('{'): s=json.loads(s)['data']['document']['content']
s=re.sub(r'<!--.*?-->','',s,flags=re.S)
txt=lambda x:html.unescape(re.sub('<[^>]+>','\n',re.sub(r'<img[^>]*?caption="([^"]*)"[^>]*>',r'\n\1\n',x)))
n=lambda x:len(re.findall(r'[\u4e00-\u9fff]',x))+len(re.findall(r"[A-Za-z0-9$%.,’'{}_]+",x))
parts=re.split(r'(<h[12][^>]*>.*?</h[12]>)',s,flags=re.S); ch=[('抬头',parts[0])]
for h,b in zip(parts[1::2],parts[2::2]): ch.append((txt(h).strip(),h+b))
copy=[c for c in ch if c[0].startswith('Localization')]; body=[c for c in ch if c not in copy]
total=sum(n(txt(b)) for _,b in body)
print(f'正文 {total} 字（不含文案表 {sum(n(txt(b)) for _,b in copy)} 字）'+(f'  ← 超过 {BODY}' if total>BODY else ''))
for h,b in ch: print(f'{n(txt(b)):6d}  {h}')
print('步骤：')
for t in re.findall(r'<table.*?</table>',s,flags=re.S):
    if 'Steps//' not in t: continue
    for r in re.findall(r'<tr.*?</tr>',t,flags=re.S)[1:]:
        k=n(txt(r)); print(f'{k:6d}  {next((l for l in txt(r).split(chr(10)) if l.strip()),"")[:40]}'+(f'  ← 超过 {STEP}' if k>STEP else ''))
c=collections.Counter(x.strip() for _,b in body for x in re.split(r'[。；\n]',txt(b)) if n(x)>=8)
print('重复句：',[f'{x[:50]} ×{k}' for x,k in c.items() if k>1] or '无')
print('占位符：',s.count('{{') or '无')
