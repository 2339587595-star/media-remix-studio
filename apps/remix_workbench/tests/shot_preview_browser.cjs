const {chromium}=require('../../../work/ac_rework_20261013/node_modules/playwright');
const assert=require('node:assert/strict');
(async()=>{
  const origin='http://127.0.0.1:13214',projectId='project_60f453cccdda40f4',versionId='v_d9551097f4974d68';
  const project=await fetch(origin+'/api/project?id='+projectId).then(r=>r.json());
  const version=await fetch(origin+'/api/version?id='+versionId).then(r=>r.json());
  const all=await fetch(origin+'/api/tasks').then(r=>r.json());
  const ready=all.tasks.find(t=>t.role==='镜头预览'&&t.version_id===versionId&&t.status==='completed');
  assert(ready,'A real existing shot preview is required; no new render is launched.');
  project.current_version=versionId;project.version=version;
  const browser=await chromium.launch({channel:'msedge',headless:true});
  try{
    const page=await browser.newPage(),errors=[],writes=[];let phase='completed';
    page.on('pageerror',e=>errors.push(e.message));
    await page.addInitScript(id=>localStorage.setItem('remix_active_project',id),projectId);
    // Read-only fixture uses the user's actual saved pending version and real exported MP4.
    await page.route('**/api/project?id='+projectId,r=>r.fulfill({json:project}));
    await page.route('**/api/tasks',r=>r.request().method()==='GET'?r.fulfill({json:{tasks:[{...ready,status:phase,result:phase==='completed'?ready.result:null,phase:phase==='running'?'正在导出镜头预览':'预览导出失败',error:phase==='failed'?'模拟导出错误，用于界面确认':null}]}}):r.abort());
    await page.route('**/api/**',async r=>{if(r.request().method()==='POST'){writes.push(r.request().url());if(!r.request().url().endsWith('/api/original-source'))return r.abort();}return r.fallback();});
    await page.goto(origin);await page.waitForFunction(()=>window.workbench?.version?.id==='v_d9551097f4974d68'&&!document.getElementById('preview').hidden);
    const video=page.locator('#preview');await page.waitForFunction(()=>document.getElementById('preview').readyState>=1);
    assert((await video.getAttribute('src')).includes(ready.id));
    assert((await page.locator('#previewLabel').textContent()).includes('无声'));
    assert.equal(await page.locator('#pendingPreview').isHidden(),true);
    assert.equal(await page.evaluate(()=>window.workbench.version.status),'pending');
    await video.evaluate(async v=>{v.muted=true;await v.play();});
    await page.waitForFunction(()=>document.getElementById('preview').currentTime>0.1);await video.evaluate(v=>v.pause());
    await page.click('#renderShots');await page.waitForFunction(()=>document.getElementById('preview').currentTime>0);
    assert(writes.every(url=>url.endsWith('/api/original-source')),'Preview reuse must not save, render or invoke AI');
    phase='running';await page.evaluate(()=>window.workbench.pollTasks());
    await page.waitForFunction(()=>document.getElementById('pendingPreview').textContent.includes('正在导出镜头预览'),{},{timeout:6000});
    phase='failed';await page.evaluate(()=>window.workbench.pollTasks());
    await page.waitForFunction(()=>document.getElementById('pendingPreview').textContent.includes('模拟导出错误'),{},{timeout:6000});
    assert.equal(await page.locator('#renderShots').isDisabled(),false);
    phase='completed';await page.reload();await page.waitForFunction(()=>window.workbench?.version?.id==='v_d9551097f4974d68'&&!document.getElementById('preview').hidden);
    await page.evaluate(()=>window.workbench.loadProject('lanxiang_r06'));
    assert(!(await video.getAttribute('src')||'').includes(ready.id),'An old preview must not cross project boundaries');
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({passed:true,real_preview:ready.id,checks:['automatic main-player display','real playback','reuse without generation','progress and errors','refresh restoration','project isolation'],ai_calls:0,new_renders:0}));
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
