"""Explicit, read-only import from the independent effect study's completed files."""
import hashlib
import json
import re
from config import ROOT, WORKSPACE

STUDY = WORKSPACE / 'outputs/特效学习_20261014'
SOURCES = WORKSPACE / 'work/effect-study-20261014/effects'
DEFINITIONS = {
    'color-reveal': {'name': '黑白转彩色', 'tutorial': '7484922072821550393',
        'use': '回忆进入现实、压抑转向希望；变化落在情绪转折或音乐重音。',
        'limit': '仅实现黑白转彩色拉幕，不包含教程其余三个蒙版玩法。',
        'properties': [{'key': 'edgeLine', 'label': '显示边界细线', 'type': 'boolean', 'defaultValue': True}]},
    'water-reflection': {'name': '水中倒影', 'tutorial': '7500879385257233716',
        'use': '梦境、思念、离别的视觉隐喻；先确认人物缩小后的构图仍成立。',
        'limit': '单输入倒影与水波，未实现教程中的多图轮播。',
        'properties': [{'key': 'ripplePixels', 'label': '水波幅度', 'type': 'number', 'defaultValue': 4, 'min': 0, 'max': 20, 'step': 1}]},
}

def sync():
    rows = json.loads((STUDY / '特效分类与复现路线.json').read_text(encoding='utf-8'))
    receipt = json.loads((STUDY / 'ChatCut原生复现回执.json').read_text(encoding='utf-8'))
    tutorials = []
    for row in rows:
        ident = row['id']
        tutorials.append({key: row.get(key) for key in ('id', 'effect', 'difficulty', 'author', 'source', 'steps', 'chatcutRoute', 'pitfall', 'replicationStatus')})
        tutorials[-1].update(path=str(STUDY / 'media' / (ident + '.mp4')),
                            still=str(STUDY / 'frames' / (ident + '.jpg')))
    processors = []
    for ident, definition in DEFINITIONS.items():
        original = (SOURCES / ident / 'effect.html').read_text(encoding='utf-8')
        module = re.search(r'<script type="module">\s*([\s\S]*?)\s*</script>', original).group(1)
        resource = ROOT / 'effects' / ident
        resource.mkdir(parents=True, exist_ok=True)
        (resource / 'original.js').write_text(module + '\n', encoding='utf-8')
        # The original study implementation is retained. Only its local clock is adapted
        # so subdivided speed segments and short previews match one whole-clip effect.
        adapter = '''<!doctype html><style>canvas{display:block;width:100%;height:100%;}</style><canvas></canvas>
<script type="module">
import originalMount from './original.js';
export default function mount(args) {
  let props = args.props || {};
  const controller = originalMount(args);
  return {
    update(update) { props = update.props || {}; controller.update?.(update); },
    render(frame) {
      controller.render({...frame,
        progress: Number(props.clipProgressStart ?? 0) + frame.progress * Number(props.clipProgressSpan ?? 1),
        timeSeconds: Number(props.clipTimeOffset ?? 0) + frame.timeSeconds});
    },
    dispose() { controller.dispose(); }
  };
}
</script>
'''
        (resource / 'effect.html').write_text(adapter, encoding='utf-8')
        processors.append({'id': ident, **definition, 'path': str(resource / 'effect.html'),
            'status': '基础实现已原生导出', 'original_source': str(SOURCES / ident / 'effect.html'),
            'original_sha256': hashlib.sha256(original.encode('utf-8')).hexdigest(),
            'study_project': receipt['projectId']})
    manifest = {'schema': 1, 'study_thread': '01a139e8-be52-7ac0-ad7a-4b9a85be006a',
        'study_dir': str(STUDY), 'sample': receipt['outputPath'], 'processors': processors,
        'tutorials': tutorials, 'guidance': '先看表达，再决定效果。对白与表演已有力量时保留原镜头；效果落在动作接点、音乐重音或情绪转折。',
        'guides': [{'name': '三条教程逐步操作', 'path': str(STUDY / '三条教程_逐步操作与ChatCut对应.txt')},
                   {'name': '学习结论与接续说明', 'path': str(STUDY / '学习结论与接续说明.txt')}]}
    (ROOT / 'fixtures' / 'effect_study.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'tutorials': len(tutorials), 'processors': len(processors), 'source_unchanged': True}, ensure_ascii=False))

if __name__ == '__main__':
    sync()
