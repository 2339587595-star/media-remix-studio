"""Register existing published media as read-only references, never upload them."""
from pathlib import Path
from service import Service

root = Path(__file__).resolve().parents[2]
media = root / 'outputs' / '发布适配' / '赵星棠_戏文说' / '完整版v02_38秒半' / '竖屏v01'
service = Service()
description = '初听只当戏，再听曲中意。\n从听曲的看客，到故事中的人。\n《兰香如故》赵星棠人物混剪。\n配乐：《戏文说》\n\n#兰香如故 #赵星棠 #影视剪辑 #戏文说'
cover = media / '视频号' / '封面_戏文说_原片实帧.png'
for platform, folder in [('wx', '视频号'), ('dy', '抖音')]:
    if any(j['manifest']['platform'] == platform and j['state'] == 'reference' for j in service.jobs()):
        continue
    video = media / folder / f'赵星棠_戏文说_完整版v02_{folder}竖屏v01_38秒半.mp4'
    if not video.is_file() or not cover.is_file():
        raise RuntimeError('参考成片或带字封面不存在，未生成替代素材')
    service.create({'platform': platform, 'video': str(video), 'cover': str(cover),
                    'title': '赵星棠 初听只当戏 再听曲中意', 'description': description,
                    'collection': '兰香如故', 'reference_only': True})
print('Existing work registered as reference only; no platform requests sent.')
