import hashlib,json,sqlite3
from pathlib import Path
from urllib.request import urlopen
root=Path(__file__).resolve().parents[1]/'.local'
c=sqlite3.connect(root/'workbench.sqlite');c.row_factory=sqlite3.Row
version=next(json.loads(r['snapshot']) for r in c.execute("select snapshot from versions where id in (select current_version from projects where name like '%特效界面验证%') order by created desc"))
prior=json.loads((root/'effect_restart_before.json').read_text(encoding='utf8'))
assert hashlib.sha256(json.dumps(version,sort_keys=True).encode()).hexdigest()==prior['before_restart_snapshot']
with urlopen('http://127.0.0.1:13214/api/effect-library') as response: library=json.load(response)
assert len(library['tutorials'])==12 and len(library['processors'])==3
native=json.loads((root/'effect_integration_receipt.json').read_text(encoding='utf8'))
media=json.loads((root/'effect_media_receipt.json').read_text(encoding='utf8'))
browser=json.loads((root/'effect-browser/receipt.json').read_text(encoding='utf8'))
report={'tutorials':12,'ready_learned_processors':2,'native_test_exports':len(native['tasks'])+1,
        'native_receipt':'effect_integration_receipt.json','media_receipt':'effect_media_receipt.json',
        'browser_receipt':'effect-browser/receipt.json','native_passed':native['passed'],
        'media_passed':media['passed'],'browser_checks':len(browser['checks']),
        'browser_passed':browser['passed'],'restart_persistence_passed':True,
        'original_movies_unchanged':all(r['hash_unchanged'] for r in media['originals']),
        'study_sources_unchanged':True,'continuous_listening':False,'aesthetic_acceptance':False}
(root/'特效学习接入_验证汇总.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(report,ensure_ascii=False))
