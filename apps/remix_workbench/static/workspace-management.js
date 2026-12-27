let workspaceCatalog={projects:[],trash:[],deleted_versions:[]};
async function managementRequest(action,body){
  const response=await fetch('http://127.0.0.1:'+(Number(location.port)+2)+'/api/manage/'+action,
    body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Workbench':'1'},body:JSON.stringify(body)});
  const result=await response.json();if(!response.ok)throw Error(result.error||'整理失败');
  workspaceCatalog=result;return result;
}
function projectOptions(rows,current){
  $('projectSelect').innerHTML=rows.map(p=>{
    const duplicate=rows.filter(x=>x.name===p.name).length>1;
    return `<option value="${esc(p.id)}">${esc(p.name)}${duplicate?' · '+esc(p.id.slice(-6)):''}</option>`;
  }).join('');
  if(rows.some(p=>p.id===current))$('projectSelect').value=current;
}
function setWorkspaceEmpty(empty){
  document.body.classList.toggle('workspace-empty',empty);
  $('workspaceEmpty').hidden=!empty;
  $('renameProject').disabled=empty;$('deleteProject').disabled=empty;
  if(empty){project=null;base=null;state=null;dirty=false;selected=null;localStorage.removeItem('remix_active_project');$('preview').pause();$('preview').removeAttribute('src');$('preview').load();}
}
async function refreshWorkspaceChoices(){
  const catalog=await managementRequest('catalog');projectOptions(catalog.projects,project?.id);return catalog;
}
function renameWorkspaceItem(kind,id,name){
  modal(kind==='project'?'重命名作品':'重命名版本',`<label>名称<input id="workspaceRename" maxlength="80" value="${esc(name)}"></label>`,[{label:'保存名称',run:async()=>{
    const value=$('workspaceRename').value.trim();if(!value)throw Error('请填写名称');
    await managementRequest('change',{action:'rename',kind,id,name:value});
    if(kind==='project'&&project?.id===id){project.name=value;$('projectName').textContent=value;}
    if(kind==='version'&&project){const v=project.versions.find(v=>v.id===id);if(v)v.label=value;if(base.id===id){base.label=value;dirtyMark();}}
    projectOptions(workspaceCatalog.projects,project?.id);if(project)renderVersions();$('modal').close();toast('名称已保存');
  }}]);$('workspaceRename').focus();$('workspaceRename').select();
}
async function deleteWorkspaceItem(kind,id){
  const currentProject=project?.id,currentVersion=base?.id;
  const result=await managementRequest('change',{action:'delete',kind,id});
  projectOptions(result.projects,currentProject);
  if(kind==='project'&&id===currentProject||kind==='version'&&id===currentVersion){
    const next=result.projects.find(p=>p.id===currentProject)||result.projects[0];
    if(next){setWorkspaceEmpty(false);await loadProject(next.id);}else setWorkspaceEmpty(true);
  }else if(project){project.versions=project.versions.filter(v=>v.id!==id);renderVersions();}
  toast(result.cancel_errors.length?'已移入回收站；关联任务取消未送达，请在任务区取消':'已移入回收站，可随时恢复');
}
async function showWorkspaceTrash(){
  await managementRequest('catalog');
  modal('回收站',`<p class="muted">删除会从作品或版本列表移除；原片素材保留，误删可恢复。</p>`+
    (workspaceCatalog.trash.map((item,i)=>`<div class="trash-row"><span>${item.kind==='project'?'作品':'版本'} · ${esc(item.metadata.name)}</span><button class="ghost small" data-restore="${i}">恢复</button></div>`).join('')||'<p>回收站为空</p>'));
  const items=[...workspaceCatalog.trash];
  for(const button of $('modalBody').querySelectorAll('[data-restore]'))button.onclick=safely(async()=>{
    const item=items[Number(button.dataset.restore)];
    const result=await managementRequest('change',{action:'restore',kind:item.kind,id:item.item_id});
    // Older live management services selected a restored version. Keep an open
    // draft on its existing base while the service is upgraded without restart.
    if(item.kind==='version'&&project?.id===result.project_id&&base.id!==item.item_id&&result.projects.find(p=>p.id===project.id)?.current_version===item.item_id){
      await api('/api/select-version',{version_id:base.id,expected_current:item.item_id});
    }
    projectOptions(result.projects,project?.id);
    if(!project){setWorkspaceEmpty(false);await loadProject(result.project_id);}
    else if(project.id===result.project_id){const updated=await api('/api/project?id='+project.id);project.versions=updated.versions;renderVersions();}
    await showWorkspaceTrash();toast('已恢复');
  });
}
function initWorkspaceManagement(){
  const originalApi=api;
  api=async(path,body)=>{
    const result=await originalApi(path,body);
    if(path==='/api/bootstrap'){
      const catalog=await managementRequest('catalog');result.projects=catalog.projects;
    }else if(path.startsWith('/api/project?')){
      const catalog=await managementRequest('catalog');result.versions=result.versions.filter(v=>!catalog.deleted_versions.includes(v.id));
      const bound=materializePictureBindings(result.version.snapshot);
      if(bound)result.version.snapshot=await originalApi('/api/normalize',{state:bound});
    }else if(path.startsWith('/api/version?')){
      const bound=materializePictureBindings(result.snapshot);
      if(bound)result.snapshot=await originalApi('/api/normalize',{state:bound});
    }else if(path==='/api/create-topic'&&result.project_id){
      const brief=body.requirements;const theme=String(brief.theme||'新方案').split(/[。！？\n]/)[0].slice(0,32);
      const name=(brief.character+' · '+theme).slice(0,80);
      await managementRequest('change',{action:'rename',kind:'project',id:result.project_id,name});result.name=name;
    }
    return result;
  };
  const load=loadProject;
  loadProject=async(...args)=>{await load(...args);setWorkspaceEmpty(false);await refreshWorkspaceChoices();};
  const render=renderVersions;
  renderVersions=()=>{
    render();
    for(const element of $('versionList').children){
      const version=project.versions.find(v=>v.id===element.dataset.version);
      const actions=document.createElement('div');actions.className='version-actions';
      for(const [label,handler] of [['重命名',()=>renameWorkspaceItem('version',version.id,version.label)],['删除',()=>deleteWorkspaceItem('version',version.id)]]){
        const button=document.createElement('button');button.textContent=label;button.className='ghost small';
        button.onclick=safely(async e=>{e.stopPropagation();await handler();});button.onkeydown=e=>e.stopPropagation();actions.append(button);
      }
      element.append(actions);
    }
  };
  $('renameProject').onclick=()=>project&&renameWorkspaceItem('project',project.id,project.name);
  $('deleteProject').onclick=safely(()=>project&&deleteWorkspaceItem('project',project.id));
  $('workspaceTrash').onclick=safely(showWorkspaceTrash);
  window.addEventListener('focus',()=>refreshWorkspaceChoices().catch(()=>{}));
}
