import json
from bridge import chatcut
from config import DATA

saved=json.loads((DATA/'native_probe.json').read_text(encoding='utf-8'))
base={'type':'video','assetId':saved['assets']['results'][0]['assetId'],'trackId':saved['project']['trackId'],'startFrame':0,'durationFrames':120,'sourceIn':7000000,'muted':True,'fit':'contain'}
results={}
with chatcut() as rpc:
    rpc.tool('get_active_project')
    rpc.tool('target_project', {'projectId':saved['project']['projectId']})
    for field in ['speed','playbackRate','playbackSpeed','rate']:
        try:
            results[field]=rpc.tool('edit_item',{'adds':[{**base,field:.75}],'validateOnly':True})
        except Exception as ex:
            results[field]={'error':str(ex)}
    added=rpc.tool('edit_item',{'adds':[base]})
    results['added']=added
    (DATA/'speed_probe.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(results,ensure_ascii=False))
