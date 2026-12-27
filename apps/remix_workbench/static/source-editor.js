'use strict';
let sourceEdit=null,sourceRequestKey='',sourceRequestEpoch=0,sourceAutoplay=false,sourceRangeTimer=null,sourceCommitKey=null;
const sourceWindows=new Map();
const sourceTime=t=>(t>=0?'+':'')+t.toFixed(2)+' 秒';

async function refreshSourceEditor(c){
  const key=JSON.stringify([project.id,c.id,c.asset_id,c.original_asset,c.source_in,c.source_out,c.speeds]);
  if(key===sourceRequestKey)return;
  sourceRequestKey=key;const epoch=++sourceRequestEpoch;
  $('sourceNote').textContent='正在读取这个镜头的原剧来源…';
  for(const id of ['sourceIn','sourceOut','sourceStartSlider','sourceEndSlider','extendSourceStart','extendSourceEnd','previewSource','previewOriginalSource','resetOriginalSource'])$(id).disabled=true;
  try{
    const data=await api('/api/original-source',{clip:clone(c)});
    if(epoch!==sourceRequestEpoch||selected!==c.id)return;
    sourceEdit={...data,id:c.id};
    const a=data.clip.source_in,b=data.clip.source_out;
    $('sourceIn').value=a.toFixed(6);$('sourceOut').value=b.toFixed(6);
    $('sourceIn').max=data.duration;$('sourceOut').max=data.duration;
    const episode=data.clip.episode?'EP'+String(data.clip.episode).padStart(2,'0')+' · ':'';
    $('sourceNote').textContent=data.is_original?episode+'直接从原剧选取当前镜头的前后动作，镜头顺序保持。':'当前素材没有原剧来源，选段范围以此素材为准。';
    $('traceOriginal').disabled=!data.is_original;
    const [initialStart,initialEnd]=data.original_range;
    $('originalSourceRange').textContent=`${episode}${initialStart.toFixed(3)}—${initialEnd.toFixed(3)} 秒 · 原来选取 ${(initialEnd-initialStart).toFixed(3)} 秒`;
    renderSourceSpeeds(data.clip);
    for(const id of ['sourceIn','sourceOut','sourceStartSlider','sourceEndSlider','extendSourceStart','extendSourceEnd','previewSource','previewOriginalSource','resetOriginalSource'])$(id).disabled=false;
    updateSourceRange(a,b);
    syncSelectedSourcePreview(sourceAutoplay);sourceAutoplay=false;
  }catch(error){if(epoch===sourceRequestEpoch){sourceRequestKey='';$('sourceNote').textContent=error.message;throw error;}}
}

function renderSourceSpeeds(c){
  $('speedSegments').innerHTML=c.speeds.map((s,i)=>`<div class="speed-row"><label>起点 s<input aria-label="区间 ${i+1} 起点" type="number" step=".033333" value="${s.start}" data-index="${i}" data-field="start"></label><label>终点 s<input aria-label="区间 ${i+1} 终点" type="number" step=".033333" value="${s.end}" data-index="${i}" data-field="end"></label><label>倍速<input aria-label="区间 ${i+1} 倍速" type="number" min=".1" max="8" step=".05" value="${s.rate}" data-index="${i}" data-field="rate"></label><button aria-label="合并区间 ${i+1}" data-remove="${i}">×</button></div>`).join('');
  $('speedSegments').querySelectorAll('input').forEach(el=>el.onchange=safely(()=>mutateSource(c=>{c.speeds[Number(el.dataset.index)][el.dataset.field]=Number(el.value);}))); 
  $('speedSegments').querySelectorAll('[data-remove]').forEach(el=>el.onclick=safely(()=>mutateSource(c=>{const speeds=c.speeds,i=Number(el.dataset.remove);if(speeds.length===1)return;if(i===0){speeds[1].start=0;speeds.shift();}else{speeds[i-1].end=speeds[i].end;speeds.splice(i,1);}})));
}

async function mutateSource(change,play=false){
  if(!sourceEdit||sourceEdit.id!==selected)throw Error('原剧来源尚未加载');
  const editable=clone(sourceEdit.clip),id=selected;
  change(editable);delete editable.render_fragments;sourceAutoplay=play;
  await mutate(s=>{const target=s.clips.find(c=>c.id===id);Object.assign(target,editable);});
}

function updateSourceRange(a,b){
  const [initialStart,initialEnd]=sourceEdit.original_range;
  const key=JSON.stringify([project.id,sourceEdit.id,sourceEdit.asset.id,sourceEdit.original_range]);
  const previous=sourceWindows.get(key)||[Math.max(0,initialStart-5),Math.min(sourceEdit.duration,initialEnd+5)];
  const min=Math.max(0,Math.min(previous[0],a)),max=Math.min(sourceEdit.duration,Math.max(previous[1],b));
  sourceWindows.set(key,[min,max]);
  sourceEdit.window=[min,max];
  for(const id of ['sourceStartSlider','sourceEndSlider']){const el=$(id);el.min=min;el.max=max;el.step=1/30;}
  $('sourceStartSlider').value=a;$('sourceEndSlider').value=b;
  $('sourceWindowLabel').textContent='灰色范围固定为原来选段；上下滑块分别调整开头和结尾。';
  $('sourceOriginalFill').style.left=((initialStart-min)/(max-min)*100)+'%';$('sourceOriginalFill').style.width=((initialEnd-initialStart)/(max-min)*100)+'%';
  $('sourceOriginalStartMark').style.left=((initialStart-min)/(max-min)*100)+'%';$('sourceOriginalEndMark').style.left=((initialEnd-min)/(max-min)*100)+'%';
  displaySourceSelection(a,b);
  for(const [id,time] of [['sourceStartThumb',a],['sourceEndThumb',Math.max(a,b-1/30)]])$(id).src='/api/thumbnail?id='+encodeURIComponent(sourceEdit.asset.id)+'&t='+time.toFixed(6);
}

function displaySourceSelection(a,b){
  const [initialStart,initialEnd]=sourceEdit.original_range,[min,max]=sourceEdit.window;
  const startChange=a-initialStart,endChange=b-initialEnd;
  $('sourceStartValue').textContent=sourceTime(startChange);$('sourceEndValue').textContent=sourceTime(endChange);
  $('sourceSelectionFill').style.left=((a-min)/(max-min)*100)+'%';$('sourceSelectionFill').style.width=((b-a)/(max-min)*100)+'%';
  $('selectedSourceRange').textContent=`当前选段 ${a.toFixed(3)}—${b.toFixed(3)} 秒 · ${(b-a).toFixed(3)} 秒`;
  const describe=(delta,negative,positive)=>Math.abs(delta)<.0005?'未改':(delta<0?negative:positive)+Math.abs(delta).toFixed(2)+'秒';
  $('sourceRangeChanges').textContent='与原来相比：开头'+describe(startChange,'提前','后移')+'；结尾'+describe(endChange,'少取','多取');
}

async function commitSourceRange(){
  clearTimeout(sourceRangeTimer);
  if(!sourceEdit||sourceEdit.id!==selected)return;
  const a=Number($('sourceIn').value),b=Number($('sourceOut').value);
  if(!Number.isFinite(a)||!Number.isFinite(b)||a<0||b<=a||b>sourceEdit.duration){$('selectedSourceRange').textContent='请选择有效范围：入点小于出点，且不超出原剧长度。';return;}
  const key=JSON.stringify([selected,a,b]);
  if(sourceCommitKey===key)return;
  if(Math.abs(sourceEdit.clip.source_in-a)<1e-7&&Math.abs(sourceEdit.clip.source_out-b)<1e-7)return;
  sourceCommitKey=key;
  try{await mutateSource(c=>{c.source_in=a;c.source_out=b;c.speeds=[{start:0,end:b-a,rate:1}];},true);}
  finally{if(sourceCommitKey===key)sourceCommitKey=null;}
}

function syncSelectedSourcePreview(play=false,original=false){
  if(!sourceEdit)return;
  const v=$('selectedSourcePreview'),c=original?sourceEdit.original_clip:sourceEdit.clip,src='/api/media?id='+encodeURIComponent(sourceEdit.asset.id);
  $('sourcePreviewLabel').textContent=original?'正在看原始选段（未修改）':'正在看当前选段';
  v.pause();v.muted=true;v.playbackRate=1;
  v.dataset.start=c.source_in;v.dataset.end=c.source_out;
  const seek=()=>{if(!sourceEdit||sourceEdit.id!==selected)return;v.currentTime=Number(v.dataset.start);if(play)v.play().catch(()=>{});};
  v.onloadedmetadata=seek;
  v.ontimeupdate=()=>{const end=Number(v.dataset.end);$('sourcePlaybackTime').textContent=`原剧 ${v.currentTime.toFixed(2)} 秒 · 本段 ${(v.currentTime-Number(v.dataset.start)).toFixed(2)} 秒`;if(v.currentTime>=end){v.pause();v.currentTime=Math.max(Number(v.dataset.start),end-1/30);}};
  v.onseeking=()=>{const start=Number(v.dataset.start),end=Number(v.dataset.end);if(v.currentTime<start-.02)v.currentTime=start;else if(v.currentTime>end+.02)v.currentTime=Math.max(start,end-1/30);};
  v.onplay=()=>{if(v.currentTime>=Number(v.dataset.end)-1/30-.01)v.currentTime=Number(v.dataset.start);};
  if(v.getAttribute('src')!==src){v.src=src;v.load();}else if(v.readyState>=1)seek();
}

function initSourceEditor(){
  for(const id of ['sourceIn','sourceOut']){$(id).oninput=()=>{clearTimeout(sourceRangeTimer);sourceRangeTimer=setTimeout(safely(commitSourceRange),350);};$(id).onchange=safely(commitSourceRange);}
  for(const [id,field] of [['sourceStartSlider','sourceIn'],['sourceEndSlider','sourceOut']]){
    $(id).oninput=()=>{if(!sourceEdit)return;$(field).value=Number($(id).value).toFixed(6);const a=Number($('sourceIn').value),b=Number($('sourceOut').value);if(a<b)displaySourceSelection(a,b);clearTimeout(sourceRangeTimer);sourceRangeTimer=setTimeout(safely(commitSourceRange),250);};
    $(id).onchange=safely(commitSourceRange);
  }
  $('extendSourceStart').onclick=safely(async()=>{$('sourceIn').value=Math.max(0,Number($('sourceIn').value)-.5).toFixed(6);await commitSourceRange();});
  $('extendSourceEnd').onclick=safely(async()=>{$('sourceOut').value=Math.min(sourceEdit.duration,Number($('sourceOut').value)+.5).toFixed(6);await commitSourceRange();});
  $('previewSource').onclick=()=>syncSelectedSourcePreview(true);
  $('previewOriginalSource').onclick=()=>syncSelectedSourcePreview(true,true);
  $('resetOriginalSource').onclick=safely(async()=>{
    clearTimeout(sourceRangeTimer);
    const initial=clone(sourceEdit.original_clip);
    await mutateSource(c=>{c.asset_id=initial.asset_id;c.source_in=initial.source_in;c.source_out=initial.source_out;c.source_duration=initial.source_duration;c.speeds=clone(initial.speeds);},true);
    toast('已恢复本镜头原始范围；可撤销，其他镜头保留当前修改');
  });
  $('traceOriginal').onclick=()=>{if(sourceEdit)playAsset(sourceEdit.asset,sourceEdit.clip.source_in,sourceEdit.clip.source_out);};
  $('addSpeed').onclick=safely(()=>mutateSource(c=>{const last=c.speeds.at(-1),mid=(last.start+last.end)/2;if(last.end-last.start<2/state.fps)throw Error('区间过短，无法继续拆分');c.speeds.push({start:mid,end:last.end,rate:last.rate});last.end=mid;}));
}
