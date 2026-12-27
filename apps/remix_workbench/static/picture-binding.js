// Compatibility for already-running render workers and historical snapshots.
// The editable timeline must describe the same fragments as the exported movie.
function materializePictureBindings(input){
  if(!input?.clips?.some(c=>c.render_fragments?.length))return null;
  const s=structuredClone(input),fps=s.fps,output=[],groups=new Map(),used=new Set(s.clips.map(c=>c.id));
  for(const clip of s.clips){
    if(!clip.render_fragments?.length){output.push(clip);continue;}
    const runs=[];
    for(const f of clip.render_fragments){const run=runs.at(-1),last=run?.at(-1);if(last&&last.asset_id===f.asset_id&&Math.abs(last.source_out-f.source_in)<1e-7)run.push(f);else runs.push([f]);}
    const members=[];let offset=0;
    runs.forEach((run,index)=>{
      const first=run[0],last=run.at(-1),asset=assets.find(a=>a.id===first.asset_id);
      if(!asset)throw Error('替换片段的素材未加载，请刷新工作台');
      const item=structuredClone(clip),payload=asset.payload;
      for(const k of ['render_fragments','composition_frames','parts','original_asset','original_range','source_mapping'])delete item[k];
      if(index){let suffix=index+1;item.id=clip.id+'__part'+suffix;while(used.has(item.id))item.id=clip.id+'__part'+(++suffix);used.add(item.id);}
      Object.assign(item,{asset_id:first.asset_id,source_in:first.source_in,source_out:last.source_out,source_duration:payload.duration??last.source_out,
        episode:payload.episode,source_mode:payload.original?'original':'registered',initial_source_range:[first.source_in,last.source_out],
        binding_origin:{clip_id:clip.id,asset_id:clip.asset_id,range:[clip.source_in,clip.source_out],name:clip.name},
        speeds:run.map(f=>({start:f.source_in-first.source_in,end:f.source_out-first.source_in,rate:f.rate}))});
      if(clip.asset_id!==first.asset_id){item.name='替换镜头 · 第'+(payload.episode??'')+'集';item.note='实际使用的替换片段；原镜头资料保留在上一版本。';}
      if(runs.length>1)item.name+=' · 片段'+(index+1);
      const frames=run.reduce((n,f)=>n+Math.round((f.source_out-f.source_in)/f.rate*fps),0);
      members.push({id:item.id,start:offset,frames});offset+=frames;output.push(item);
      if(index&&s.clip_instructions?.[clip.id])s.clip_instructions[item.id]=s.clip_instructions[clip.id];
    });
    if(offset!==clip.duration_frames)throw Error('替换片段时长与该版视频不一致');groups.set(clip.id,members);
  }
  for(const field of ['voices','markers'])for(const row of s[field]||[]){const members=groups.get(row.clip_id);if(!members)continue;const at=row.offset*fps,m=members.find(m=>at<m.start+m.frames)||members.at(-1);row.clip_id=m.id;row.offset=(at-m.start)/fps;}
  s.effects=(s.effects||[]).flatMap(effect=>{
    const members=groups.get(effect.clip_id);if(!members||members.length===1)return [effect];
    if(effect.effect_id!=='fade')throw Error('此组特效需要保持整组，暂不能拆成单镜');
    const props=effect.properties||{};
    if((props.fade_in||0)>members[0].frames/fps||(props.fade_out||0)>members.at(-1).frames/fps)throw Error('此组淡入淡出跨多个片段，暂不能拆成单镜');
    return [[members[0],'fade_in'],[members.at(-1),'fade_out']].filter(([,key])=>props[key]).map(([member,key])=>({...effect,clip_id:member.id,properties:{fade_in:0,fade_out:0,[key]:props[key]}}));
  });s.clips=output;return s;
}
