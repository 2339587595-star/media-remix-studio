import json
from bridge import chatcut
from config import DATA, WORKSPACE

out = {}
with chatcut() as rpc:
    out['connection'] = rpc.tool('get_active_project')
    project = rpc.tool('create_project', {'name':'工作台联调_独立测试_20261014','compositionWidth':1280,'compositionHeight':720,'fps':30})
    out['project'] = project
    assets = rpc.tool('push_asset', {'filePath':str(WORKSPACE/'outputs/求不得横屏粗剪_20261013/粗剪_13_横屏.mp4')})
    out['assets'] = assets
    out['tracks'] = rpc.tool('edit_track', {'action':'list'})
    DATA.joinpath('native_probe.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False))
