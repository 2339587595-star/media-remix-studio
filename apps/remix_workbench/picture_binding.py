"""Expose exactly the source sequence consumed by the renderer as editable clips."""
import copy
import storage as db

def materialize(state):
    state=copy.deepcopy(state)
    if not any(c.get('render_fragments') for c in state.get('clips',[])): return state
    fps=state['fps'];output=[];groups={};used={c['id'] for c in state['clips']}
    for clip in state['clips']:
        fragments=clip.get('render_fragments')
        if not fragments:
            output.append(clip);continue
        runs=[]
        for fragment in fragments:
            if runs and runs[-1][-1]['asset_id']==fragment['asset_id'] and abs(runs[-1][-1]['source_out']-fragment['source_in'])<1e-7:
                runs[-1].append(fragment)
            else:runs.append([fragment])
        members=[];offset=0
        for index,run in enumerate(runs):
            first,last=run[0],run[-1];asset=db.asset(first['asset_id']);payload=asset['payload'];item=copy.deepcopy(clip)
            for key in ('render_fragments','composition_frames','parts','original_asset','original_range','source_mapping'):item.pop(key,None)
            if index:
                suffix=index+1;ident=clip['id']+'__part'+str(suffix)
                while ident in used:suffix+=1;ident=clip['id']+'__part'+str(suffix)
                item['id']=ident;used.add(ident)
            changed_source=clip['asset_id']!=first['asset_id']
            item.update(asset_id=first['asset_id'],source_in=first['source_in'],source_out=last['source_out'],
                source_duration=payload.get('duration',last['source_out']),episode=payload.get('episode'),
                initial_source_range=[first['source_in'],last['source_out']],source_mode='original' if payload.get('original') else 'registered',
                binding_origin={'clip_id':clip['id'],'asset_id':clip['asset_id'],'range':[clip['source_in'],clip['source_out']],'name':clip['name']},
                speeds=[{'start':f['source_in']-first['source_in'],'end':f['source_out']-first['source_in'],'rate':f['rate']} for f in run])
            if changed_source:
                item['name']='替换镜头 · 第'+str(payload.get('episode',''))+'集'
                item['note']='实际使用的替换片段；原镜头资料保留在上一版本。'
            if len(runs)>1:item['name']+=' · 片段'+str(index+1)
            frames=sum(round((f['source_out']-f['source_in'])/f['rate']*fps) for f in run)
            members.append((item['id'],offset,frames));offset+=frames;output.append(item)
            if index and clip['id'] in state.get('clip_instructions',{}):state['clip_instructions'][item['id']]=state['clip_instructions'][clip['id']]
        if offset!=clip['duration_frames']:raise ValueError('替换片段与已生成视频帧数不一致')
        groups[clip['id']]=members
    for field in ('voices','markers'):
        for row in state.get(field,[]):
            members=groups.get(row.get('clip_id'))
            if not members:continue
            at=float(row['offset'])*fps
            member=next((m for m in members if at<m[1]+m[2]),members[-1])
            row['clip_id']=member[0];row['offset']=(at-member[1])/fps
    effects=[]
    for effect in state.get('effects',[]):
        members=groups.get(effect['clip_id'])
        if not members or len(members)==1:effects.append(effect);continue
        if effect['effect_id']!='fade':raise ValueError('多片段效果须保留整组，不能隐式拆分')
        values=effect.get('properties',{})
        if values.get('fade_in',0)>members[0][2]/fps or values.get('fade_out',0)>members[-1][2]/fps:
            raise ValueError('淡入淡出跨多个片段，不能隐式拆分')
        for member,key in ((members[0],'fade_in'),(members[-1],'fade_out')):
            if values.get(key,0):effects.append({**effect,'clip_id':member[0],'properties':{'fade_in':0,'fade_out':0,key:values[key]}})
    state['effects']=effects;state['clips']=output
    return state
