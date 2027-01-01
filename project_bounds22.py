"""Supplementary check for one explicit integer bound in the same scope."""
import re,json,unicodedata
from pathlib import Path
RULES=json.loads((Path(__file__).resolve().parent/"business/project_bounds22.json").read_text())
DIGITS="零一二三四五六七八九"
NUMBER=re.compile("[0-9零一二三四五六七八九两十百千万点.]+")
UNITS=sorted(RULES["units"],key=len,reverse=True)

def number(s):
    s=s.replace("两","二")
    if re.fullmatch("[0-9]{1,6}",s):return int(s)
    if len(s)==1 and s in DIGITS:return DIGITS.index(s)
    if re.fullmatch("[一二三四五六七八九]?十[一二三四五六七八九]?",s):
        a,b=s.split("十")
        return 10*(DIGITS.index(a) if a else 1)+(DIGITS.index(b) if b else 0)
    return None

def parse(text):
    hits=list(NUMBER.finditer(text))
    if len(hits)!=1:return
    m=hits[0]
    n=number(m.group())
    tail=text[m.end():]
    unit=next((u for u in UNITS if tail.startswith(u)),None)
    if n is None or not unit:return
    return n,unit,text[:m.start()],tail[len(unit):]

def violation(premise,claim):
    a,b=[unicodedata.normalize("NFKC",s).strip() for s in (premise,claim)]
    bounds=[(x,sign) for key,sign in (("upper",1),("lower",-1)) for x in RULES[key] if x in a]
    if len(bounds)!=1:return False
    bound,sign=bounds[0]
    if a.count(bound)!=1:return False
    subject,rest=a.split(bound)
    if not subject or not b.startswith(subject):return False
    if any(x in b for x in RULES["upper"]+RULES["lower"]):return False
    if any(x in subject+rest or x in b for x in RULES["exclude"]):return False
    c=b[len(subject):]
    if not any(x in c for x in RULES["permissions"]):return False
    for x in sorted(RULES["permissions"],key=len,reverse=True):c=c.replace(x,"")
    p,q=parse(rest),parse(c)
    if not p or not q or p[1:]!=q[1:]:return False
    return sign*(q[0]-p[0])>0
