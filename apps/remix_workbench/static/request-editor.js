'use strict';
const requestFields={revision:'revisionPrompt',assets:'assetPrompt',dialogue:'dialoguePrompt',music:'musicPrompt',references:'referencePrompt',effects:'effectPrompt',cover:'coverPrompt'};
const submittedFullTasks=new Set(),handledFullTasks=new Set();
let shotPreviewIntent=null,shotPreviewAutoplay=null,previewDisplayVersion=null,shotPreviewSubmitting=false,previewPreviousMuted=null;
function shotResult(task){try{const value=JSON.parse(task.result);return value?.file&&value.shots_only?value:null;}catch{return null;}}
function samePicture(){return JSON.stringify([state.fps,state.resolution,state.clips,state.effects])===JSON.stringify([base.snapshot.fps,base.snapshot.resolution,base.snapshot.clips,base.snapshot.effects]);}
function syncShotPreview(){
  if(!base||!project)return;
  const list=tasks.filter(t=>t.role==='镜头预览'&&t.project_id===project.id&&t.version_id===base.id);
  const ready=list.find(t=>t.status==='completed'&&shotResult(t)),latest=list[0];
  const running=latest&&['queued','running'].includes(latest.status)&&!ready&&samePicture();
  $('renderShots').disabled=!state.clips.length||shotPreviewSubmitting||Boolean(running);
  $('renderShots').textContent=running?'镜头预览生成中…':'生成镜头预览';
  if(previewDisplayVersion!==base.id||(!shotPreviewIntent&&base.status==='ready'))return;
  const player=$('preview');
  if(ready){
    const src='/api/task-video?id='+encodeURIComponent(ready.id);
    if(player.dataset.previewKind!=='shots')previewPreviousMuted=player.muted;
    player.dataset.previewKind='shots';player.muted=true;
    if(player.getAttribute('src')!==src){player.src=src;player.load();}
    player.hidden=false;$('pendingPreview').hidden=true;
    $('previewLabel').textContent='镜头预览 · 无声 · '+base.label+(samePicture()?'':' · 镜头已有新修改，请重新生成预览');
    if(shotPreviewAutoplay===base.id){shotPreviewAutoplay=null;player.currentTime=0;player.play().catch(()=>{});}
  }else if(latest){
    player.pause();player.removeAttribute('src');player.load();player.hidden=true;$('pendingPreview').hidden=false;
    const failed=['failed','cancelled'].includes(latest.status);
    $('pendingPreview').querySelector('b').textContent=failed?'镜头预览未完成':'正在生成镜头预览';
    $('pendingPreview').querySelector('p').textContent=failed?(latest.error||latest.phase):(latest.status==='queued'?'已进入导出队列，完成后会自动显示在这里。':latest.phase+'；完成后会自动显示在这里。');
    $('previewLabel').textContent=failed?'镜头预览未完成，可重新生成':'镜头预览 · '+(latest.status==='queued'?'等待导出':'生成中');
  }
}
async function startShotPreview(){
  if(shotPreviewSubmitting)return;
  shotPreviewSubmitting=true;$('renderShots').disabled=true;
  try{
    const id=await preparedVersion();shotPreviewIntent=id;shotPreviewAutoplay=id;
    const current=await api('/api/tasks');tasks=current.tasks;
    const matching=tasks.filter(t=>t.project_id===project.id&&t.version_id===id&&t.role==='镜头预览');
    const reusable=matching.find(t=>t.status==='completed'&&shotResult(t))||matching.find(t=>['queued','running'].includes(t.status));
    if(!reusable)await api('/api/shot-preview',{version_id:id});
    toast(reusable?.status==='completed'?'镜头预览已在主播放器打开（无声）':'镜头预览生成中，完成后会自动显示在主播放器');
    await pollTasks();
  }finally{shotPreviewSubmitting=false;syncShotPreview();}
}
function collectRequestFields(){state.instruction_notes??={};for(const [key,id] of Object.entries(requestFields))state.instruction_notes[key]=$(id).value;state.effect_references=[...effectRefs];state.requirements=brief();if(clip()){state.clip_instructions??={};state.clip_instructions[selected]=$('clipRequest').value;}dirtyMark();}
function restoreRequestFields(){effectRefs=[...(state.effect_references||[])];for(const [key,id] of Object.entries(requestFields))$(id).value=state.instruction_notes?.[key]||'';if(project.legacy_request&&!state.instruction_notes?.revision){$('revisionPrompt').value=project.legacy_request;$('legacyRequestNotice').hidden=false;}else $('legacyRequestNotice').hidden=true;$('clipRequest').value=state.clip_instructions?.[selected]||'';}
async function preparedVersion(){collectRequestFields();if(dirty||!base.parent_id)await save();return base.id;}
async function startFullVideo(){const id=await preparedVersion();const result=await api('/api/codex-edit',{version_id:id});submittedFullTasks.add(result.task_id);toast('全部镜头与要求已一次性交给 Codex；正在处理对白、BGM与卡点');await pollTasks();return result;}
async function startTopicCreation(){
  const requirements=brief(),instruction_notes={};
  for(const [key,id] of Object.entries(requestFields))if(key!=='revision')instruction_notes[key]=$(id).value;
  const revised=$('revisionPrompt').value.trim();
  if(revised&&revised!==(base.snapshot.instruction_notes?.revision||'').trim()&&revised!==(project.legacy_request||'').trim())instruction_notes.revision=revised;
  $('createTopic').disabled=true;
  try {
    const result=await api('/api/create-topic',{source_version:base.id,requirements,instruction_notes,bgm_asset_id:$('musicSelect').value||state.bgm?.asset_id,references:state.references||[],effect_references:[...effectRefs]});
    const option=document.createElement('option');option.value=result.project_id;option.textContent=result.name||requirements.character+' · 新方案';$('projectSelect').append(option);
    submittedFullTasks.add(result.task_id);await loadProject(result.project_id);
    toast('新主题已一次性交给Codex：自动找素材、排镜头、配对白与BGM，原作品保留');await pollTasks();return result;
  }finally{$('createTopic').disabled=false;}
}
async function showExecutionPrompt(){collectRequestFields();const bundle=await api('/api/compile-request',{version_id:base.id,state});modal('最终镜头与全部要求 · 执行提示词',`<p class="notice">保存只保留编辑；生成完整视频会把这份完整要求一次性交给Codex。共 ${bundle.state.clips.length} 镜，${bundle.requirements.length} 项文字要求。</p><textarea id="compiledRequest" readonly>${esc(bundle.prompt)}</textarea>`,[{label:'复制提示词',run:async()=>{await navigator.clipboard.writeText($('compiledRequest').value);toast('完整执行提示词已复制');}},{label:'交给 Codex 生成完整视频',run:async()=>{$('modal').close();await startFullVideo();}}]);}
function initRequestEditor(){
  const show=showPreview;showPreview=(version=base)=>{if($('preview').dataset.previewKind==='shots'){$('preview').muted=previewPreviousMuted??false;delete $('preview').dataset.previewKind;}shotPreviewIntent=null;shotPreviewAutoplay=null;previewDisplayVersion=version.id;$('pendingPreview').querySelector('b').textContent='这一版还没有生成视频';$('pendingPreview').querySelector('p').textContent='调整镜头后可点击「生成镜头预览」；台词和BGM等要求可交给「Codex生成完整视频」。';show(version);syncShotPreview();};
  const load=loadProject;loadProject=async(...args)=>{await load(...args);restoreRequestFields();};
  const render=renderEditor;renderEditor=()=>{render();for(const id of ['saveVersion','renderVersion','renderShots','compileRequest','branchVersion'])$(id).disabled=!state.clips.length;if($('clipRequest'))$('clipRequest').value=state.clip_instructions?.[selected]||'';syncShotPreview();};
  const saveBefore=save;save=async(...args)=>{collectRequestFields();return saveBefore(...args);};
  for(const [key,id] of Object.entries(requestFields))$(id).addEventListener('input',()=>{state.instruction_notes??={};state.instruction_notes[key]=$(id).value;dirtyMark();});
  for(const id of ['themePrompt','character','characterMode','targetDuration','targetStyle'])$(id).addEventListener('input',()=>{try{state.requirements=brief();dirtyMark();}catch{}});
  $('clipRequest').oninput=()=>{state.clip_instructions??={};state.clip_instructions[selected]=$('clipRequest').value;dirtyMark();};
  $('compileRequest').onclick=safely(showExecutionPrompt);$('renderVersion').onclick=safely(startFullVideo);
  $('createTopic').onclick=safely(startTopicCreation);
  $('renderShots').onclick=safely(startShotPreview);
  $('assetTask').onclick=safely(()=>submitTask('素材助理',$('assetPrompt').value));$('musicTask').onclick=safely(()=>submitTask('声音与音乐',$('musicPrompt').value));
  const oldPoll=pollTasks;pollTasks=async()=>{await oldPoll();for(const t of tasks){if(!['Codex 完整视频','Codex 主题粗剪'].includes(t.role)||t.status!=='completed'||!submittedFullTasks.has(t.id)||handledFullTasks.has(t.id))continue;handledFullTasks.add(t.id);const output=JSON.parse(t.result);if(!dirty&&base.id===t.version_id){try{await api('/api/select-version',{version_id:output.version_id,expected_current:base.id});await loadProject(project.id,selected);toast('完整视频已生成：对白、音乐和修改结果可查看');}catch{toast('完整视频已保存为独立版本，当前编辑保留');}}else toast('完整视频已保存为独立版本，当前编辑保留');}syncShotPreview();};
  const oldTask=showTask;showTask=t=>{
    if(['镜头预览','Codex 完整视频','Codex 主题粗剪'].includes(t.role)){
      let value;try{value=JSON.parse(t.result)}catch{value={};}
      const report=value.execution_report||{},actions=[];
      if(value.file&&['Codex 完整视频','Codex 主题粗剪'].includes(t.role))actions.push({label:'打开完整视频版本',run:async()=>{if(dirty)throw Error('先保存当前编辑，再打开结果版本');await api('/api/select-version',{version_id:value.version_id});$('modal').close();const p=await api('/api/version?id='+encodeURIComponent(value.version_id));await loadProject(p.project_id);}});
      modal(t.role+(value.file?' · 实际输出':' · 未完成'),`${value.file?`<video controls autoplay src="/api/task-video?id=${encodeURIComponent(t.id)}"></video>`:''}<p class="notice">${value.shots_only?'镜头结构预览为无声视频；完整声音要求尚未执行。':esc(t.error||report.summary||'完整执行结果')}</p>${report.requirements?`<ul>${report.requirements.map(r=>`<li>${esc(r.id)}：${esc(r.detail)}（${esc(r.status)}）</li>`).join('')}</ul>`:''}${value.unresolved?.length?`<p>${esc(value.unresolved.join('；'))}</p>`:''}<p class="muted tiny">输入版本 ${esc(t.version_id)} · 完整要求和执行方案已随任务保留。</p>`,actions);return;
    }
    if(['素材助理','选镜'].includes(t.role)){
      let value;try{value=JSON.parse(t.result.slice(t.result.indexOf('{'),t.result.lastIndexOf('}')+1));}catch{}
      if(value?.candidates?.length){modal('AI 素材助理 · 有依据的候选',`<pre>${esc(t.result.slice(0,t.result.indexOf('{')))}</pre>${(value.identities||[]).map(i=>`<p class="notice">${esc(i.name)} · ${esc(i.certainty)}<br>${esc(i.evidence)}</p>`).join('')}<div id="aiCandidates">${value.candidates.map((c,i)=>`<div class="task"><b>${esc(c.name)}</b><p>${esc(c.reason)} · ${c.source_in}s—${c.source_out}s</p><button data-ai-watch="${i}">看原片候选</button> <button data-ai-add="${i}">加入镜头草稿</button></div>`).join('')}</div>`);
        for(const button of $('aiCandidates').querySelectorAll('button'))button.onclick=safely(async()=>{const i=Number(button.dataset.aiWatch??button.dataset.aiAdd),asset=await api('/api/candidate-asset',value.candidates[i]);if(button.dataset.aiWatch!==undefined){$('modal').close();playAsset(asset,asset.payload.source_in,asset.payload.source_out);}else{await addAsset(asset);toast('AI候选已加入草稿，保存后统一生成');}});return;}
    }
    oldTask(t);
  };
}
