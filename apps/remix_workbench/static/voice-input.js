/* Record only after an explicit microphone click; never submit editing jobs. */
(()=>{
  const endpoint='http://127.0.0.1:'+(Number(location.port)+3),entries=new Map();let active=null;
  const icon='<svg width="16" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/></svg>';
  const supported=()=>!!(navigator.mediaDevices?.getUserMedia&&window.MediaRecorder);
  const context=field=>JSON.stringify([window.workbench?.project?.id,window.workbench?.version?.id,field.id==='clipRequest'?document.querySelector('#timeline .clip.selected')?.dataset.id:null]);
  function say(entry,text){entry.status.textContent=text;}
  function refresh(){for(const [field,e] of entries){e.button.disabled=!!active&&active.entry!==e||field.disabled||field.readOnly;e.button.setAttribute('aria-pressed',String(active?.entry===e));}}
  function release(session){clearInterval(session.timer);session.stream?.getTracks().forEach(track=>track.stop());session.abort?.abort();if(active===session)active=null;session.entry.button.innerHTML=icon+'语音输入';session.entry.cancel.hidden=true;refresh();}
  function cancel(session){if(!session)return;session.cancelled=true;if(session.recorder?.state==='recording')session.recorder.stop();release(session);say(session.entry,'已取消，原文字保留');}
  function recover(entry,text){
    const box=document.createElement('textarea');box.readOnly=true;box.className='voice-recovery';box.value=text;box.setAttribute('aria-label','尚未填入的语音文字');
    const copy=document.createElement('button');copy.type='button';copy.className='ghost small';copy.textContent='复制文字';copy.onclick=async()=>{try{await navigator.clipboard.writeText(text);say(entry,'已复制，可粘贴到需要的位置');}catch{box.focus();box.select();say(entry,'请选择并复制下方文字');}};
    entry.recovery.replaceChildren(box,copy);say(entry,'输入位置或文字已变化；这段语音保留在下方，请自行粘贴');
  }
  async function finish(session){
    if(session.cancelled)return;
    clearInterval(session.timer);session.stream?.getTracks().forEach(t=>t.stop());session.entry.button.disabled=true;session.entry.button.textContent='正在转文字…';say(session.entry,'正在本机转写，请稍等');
    const blob=new Blob(session.chunks,{type:session.recorder.mimeType});session.abort=new AbortController();const timeout=setTimeout(()=>session.abort.abort(),180000);
    try{
      const response=await fetch(endpoint+'/transcribe',{method:'POST',headers:{'Content-Type':blob.type||'application/octet-stream','X-Workbench':'1'},body:blob,signal:session.abort.signal});
      const result=await response.json();if(!response.ok)throw Error(result.error||'转写失败');if(session.cancelled)return;
      const field=session.field,text=result.text;
      if(!text)throw Error('没有识别到语音，请再试一次');
      if(!field.isConnected||field.value!==session.before||context(field)!==session.context||field.readOnly||field.disabled){recover(session.entry,text);return;}
      field.focus();field.setSelectionRange(session.start,session.end);field.setRangeText(text,session.start,session.end,'end');
      field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));
      say(session.entry,'文字已填入，可修改后再提交');
    }catch(error){if(!session.cancelled)say(session.entry,error.name==='AbortError'?'转写超时，请缩短录音后重试':error.message==='Failed to fetch'?'语音服务未连接，请通过启动脚本重新打开工作台':error.message);}
    finally{clearTimeout(timeout);release(session);}
  }
  async function start(field,entry){
    if(active?.entry===entry){if(active.recorder?.state==='recording'){active.recorder.stop();}return;}
    if(active)return;
    if(!supported()){say(entry,'此窗口无法录音，请用 Edge 或 Chrome 打开工作台');return;}
    const session={field,entry,before:field.value,start:field.selectionStart??field.value.length,end:field.selectionEnd??field.value.length,context:context(field),chunks:[],cancelled:false};active=session;refresh();entry.cancel.hidden=false;entry.recovery.replaceChildren();say(entry,'请允许使用麦克风');
    try{
      const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
      if(session.cancelled){stream.getTracks().forEach(t=>t.stop());return;}session.stream=stream;
      document.querySelectorAll('video,audio').forEach(media=>media.pause());
      const type=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'].find(t=>MediaRecorder.isTypeSupported(t));
      session.recorder=new MediaRecorder(stream,type?{mimeType:type,audioBitsPerSecond:64000}:{});
      session.recorder.ondataavailable=e=>{if(e.data.size)session.chunks.push(e.data);};
      session.recorder.onstop=()=>finish(session);session.recorder.onerror=()=>{cancel(session);say(entry,'录音中断，请重新尝试');};
      session.recorder.start(1000);session.started=Date.now();entry.button.innerHTML=icon+'结束并转文字';
      const tick=()=>{const seconds=Math.floor((Date.now()-session.started)/1000);say(entry,'正在录音 '+Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')+' · 最长2分钟');if(seconds>=119&&session.recorder.state==='recording')session.recorder.stop();};
      tick();session.timer=setInterval(tick,500);
    }catch(error){release(session);say(entry,error.name==='NotAllowedError'?'麦克风未获允许，请在浏览器权限中开启':error.name==='NotFoundError'?'未检测到麦克风，请连接后重试':'无法开始录音：'+error.message);}
  }
  function attach(){
    const fields=document.querySelectorAll('textarea:not([readonly]):not(.voice-recovery),input#character,input#targetStyle,input#librarySearch,input#referenceSearch');
    for(const field of fields){
      if(entries.has(field))continue;
      const bar=document.createElement('div');bar.className='voice-input-bar';
      const button=document.createElement('button');button.type='button';button.className='voice-input-button ghost small';button.innerHTML=icon+'语音输入';button.setAttribute('aria-label','语音输入：'+(field.getAttribute('aria-label')||field.placeholder||'补充要求'));button.setAttribute('aria-pressed','false');button.dataset.voiceFor=field.id;
      const stop=document.createElement('button');stop.type='button';stop.className='ghost small';stop.textContent='取消';stop.hidden=true;
      const status=document.createElement('span');status.className='voice-input-status';status.setAttribute('role','status');status.textContent='说完转成文字，填入当前框';
      const recovery=document.createElement('div');recovery.className='voice-input-recovery';
      const entry={button,cancel:stop,status,recovery};entries.set(field,entry);button.onclick=()=>start(field,entry);stop.onclick=()=>cancel(active);bar.append(button,stop,status);field.insertAdjacentElement('afterend',bar);bar.insertAdjacentElement('afterend',recovery);
    }
    for(const [field,e] of entries)if(!field.isConnected){if(active?.field===field)cancel(active);entries.delete(field);}
  }
  let queued=false;const observer=new MutationObserver(()=>{if(queued)return;queued=true;queueMicrotask(()=>{queued=false;attach();});});
  attach();observer.observe(document.body,{childList:true,subtree:true});
  document.querySelector('#modal')?.addEventListener('close',()=>{if(active?.field.closest('#modal'))cancel(active);});
  window.addEventListener('pagehide',()=>cancel(active));
})();
