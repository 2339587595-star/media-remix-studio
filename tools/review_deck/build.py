# 用法：python build.py   读取 items.json，生成 index.html（用户只看这一个页面）
import json,html,pathlib
root=pathlib.Path(__file__).parent
items=json.load(open(root/"items.json",encoding="utf-8"))
order={"待你看":0,"制作中":1,"退回修改":2,"已看过":3}
items.sort(key=lambda x:order.get(x["status"],9))
def link(label,p):
    if not p: return ""
    u=pathlib.Path(p).as_uri()
    return f'<a href="{html.escape(u)}">{html.escape(label)}</a>'
rows=[]
for it in items:
    cls={"待你看":"ok","制作中":"wip","退回修改":"back","已看过":"done"}.get(it["status"],"")
    rows.append(f'<div class="card {cls}"><div class="t">{html.escape(it["title"])}<span class="s">{html.escape(it["status"])}</span></div>'
      f'<div class="n">{html.escape(it.get("note",""))}</div>'
      f'<div class="l">{link("▶ 成片",it.get("final"))} {link("▶ 对标原片",it.get("ref"))} {link("▶ 并排对照",it.get("side"))} {link("编排板",it.get("board"))}</div></div>')
open(root/"index.html","w",encoding="utf-8").write(f"""<!doctype html><meta charset="utf-8"><title>看片台</title>
<style>body{{font:15px/1.5 system-ui,"Microsoft YaHei";max-width:860px;margin:24px auto;padding:0 16px;background:#fafafa;color:#222}}
h1{{font-size:20px}}.card{{background:#fff;border:1px solid #ddd;border-left:6px solid #bbb;border-radius:6px;padding:10px 14px;margin:10px 0}}
.ok{{border-left-color:#2a9d4a}}.wip{{border-left-color:#3b82f6}}.back{{border-left-color:#d98a00}}.done{{border-left-color:#999;opacity:.75}}
.t{{font-weight:600}}.s{{margin-left:10px;font-size:12px;padding:1px 8px;border-radius:10px;background:#eee}}.n{{color:#555;margin:4px 0}}
.l a{{margin-right:14px}}</style><h1>看片台（只放总管审过的精品；你只需要看“待你看”）</h1>{''.join(rows)}""")
print("ok",len(items))
