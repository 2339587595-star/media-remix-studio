const {chromium}=require('../../../work/ac_rework_20261013/node_modules/playwright');
const assert=require('assert'),fs=require('fs'),path=require('path');
const output=path.resolve(__dirname,'../.local/source-editor-tests');fs.mkdirSync(output,{recursive:true});
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:13214',{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>window.workbench?.state?.clips?.length);
  await page.evaluate(()=>window.workbench.loadProject('lanxiang_r06'));
  await page.locator('#timeline [data-id="lx_S02"]').click();
  await page.waitForFunction(()=>!document.querySelector('#sourceOut').disabled&&Number(document.querySelector('#sourceIn').value)>400);
  // The live project may already contain the user's saved edits. Keep that
  // version untouched; restore only this headless browser's temporary draft.
  const loaded=await page.evaluate(()=>({a:Number(document.querySelector('#sourceIn').value),b:Number(document.querySelector('#sourceOut').value),version:window.workbench.version.id}));
  const originalLabel=await page.locator('#originalSourceRange').innerText();
  assert(originalLabel.includes('487.000—489.200'));
  if(Math.abs(loaded.a-487)>.00001||Math.abs(loaded.b-489.2)>.00001){
    await page.locator('#resetOriginalSource').click();
    await page.waitForFunction(()=>!document.querySelector('#sourceOut').disabled&&Math.abs(Number(document.querySelector('#sourceIn').value)-487)<.00001&&Math.abs(Number(document.querySelector('#sourceOut').value)-489.2)<.00001);
  }
  const initial=await page.evaluate(()=>({a:Number(document.querySelector('#sourceIn').value),b:Number(document.querySelector('#sourceOut').value),order:window.workbench.state.clips.map(c=>c.id),next:structuredClone(window.workbench.state.clips[2]),mix:window.workbench.state.mix_asset}));
  assert.equal(initial.a,487);
  const scale=await page.locator('#sourceEndSlider').evaluate(el=>[el.min,el.max]);
  await page.locator('#extendSourceEnd').click();
  await page.waitForFunction(()=>window.workbench.state.clips.find(c=>c.id==='lx_S02').asset_id==='lx_S02_original');
  await page.waitForFunction(()=>!document.querySelector('#sourceOut').disabled&&Math.abs(Number(document.querySelector('#sourceOut').value)-489.7)<.01);
  await page.waitForFunction(()=>{const v=document.querySelector('#selectedSourcePreview');return v.readyState>=2&&!v.seeking&&v.currentTime>=487&&v.currentTime<489.7;},{timeout:20000});
  const changed=await page.evaluate(()=>({clip:window.workbench.state.clips.find(c=>c.id==='lx_S02'),order:window.workbench.state.clips.map(c=>c.id),next:window.workbench.state.clips[2],mix:window.workbench.state.mix_asset,preview:document.querySelector('#selectedSourcePreview').getAttribute('src')}));
  assert.equal(changed.clip.source_in,487);assert(Math.abs(changed.clip.source_out-489.7)<1e-5);assert.deepEqual(changed.order,initial.order);assert.equal(changed.next.asset_id,initial.next.asset_id);assert.equal(changed.next.source_in,initial.next.source_in);assert.equal(changed.mix,initial.mix);assert(changed.preview.includes('lx_S02_original'));
  await page.locator('#sourceIn').fill('486.5');await page.locator('#sourceIn').press('Tab');
  await page.waitForFunction(()=>window.workbench.state.clips.find(c=>c.id==='lx_S02').source_in===486.5);
  await page.waitForFunction(()=>!document.querySelector('#sourceIn').disabled);
  await page.waitForFunction(()=>{const v=document.querySelector('#selectedSourcePreview');return !v.seeking&&v.currentTime>=486.5&&v.currentTime<489.7;});
  await page.evaluate(()=>{const el=document.querySelector('#sourceEndSlider');el.value='490.2';el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));});
  await page.waitForFunction(()=>Math.abs(window.workbench.state.clips.find(c=>c.id==='lx_S02').source_out-490.2)<.001);
  await page.waitForFunction(()=>!document.querySelector('#sourceEndSlider').disabled);
  await page.waitForFunction(()=>['sourceStartThumb','sourceEndThumb'].every(id=>{const img=document.getElementById(id);return img.complete&&img.naturalWidth>0;}));
  assert.equal(await page.locator('#originalSourceRange').innerText(),originalLabel);
  assert.deepEqual(await page.locator('#sourceEndSlider').evaluate(el=>[el.min,el.max]),scale);
  assert((await page.locator('#sourceRangeChanges').innerText()).includes('开头提前0.50秒；结尾多取1.00秒'));
  await page.locator('#previewOriginalSource').click();
  await page.waitForFunction(()=>{const v=document.querySelector('#selectedSourcePreview');return v.dataset.start==='487'&&v.dataset.end==='489.2'&&!v.seeking;});
  assert(Math.abs(await page.evaluate(()=>window.workbench.state.clips.find(c=>c.id==='lx_S02').source_out)-490.2)<.001);
  await page.locator('#previewSource').click();
  await page.waitForFunction(()=>document.querySelector('#selectedSourcePreview').dataset.end==='490.2');
  await page.locator('#selectedSourcePreview').evaluate(v=>{v.currentTime=Number(v.dataset.end)-.1;});
  await page.waitForFunction(()=>document.querySelector('#selectedSourcePreview').paused,{timeout:10000});
  await page.locator('.inspector').screenshot({path:path.join(output,'original-source-inspector.png')});
  const neighborBefore=await page.evaluate(()=>{const c=window.workbench.state.clips.find(c=>c.id==='lx_S03');return {id:c.id,asset_id:c.asset_id,source_in:c.source_in,source_out:c.source_out,speeds:c.speeds};});
  await page.locator('#resetOriginalSource').click();
  await page.waitForFunction(()=>{const c=window.workbench.state.clips.find(c=>c.id==='lx_S02');return c.source_in===487&&Math.abs(c.source_out-489.2)<.00001;});
  await page.waitForFunction(()=>!document.querySelector('#sourceOut').disabled&&document.querySelector('#sourceRangeChanges').textContent.includes('开头未改；结尾未改'));
  assert.deepEqual(await page.evaluate(()=>{const c=window.workbench.state.clips.find(c=>c.id==='lx_S03');return {id:c.id,asset_id:c.asset_id,source_in:c.source_in,source_out:c.source_out,speeds:c.speeds};}),neighborBefore);
  assert((await page.locator('#sourceRangeChanges').innerText()).includes('开头未改；结尾未改'));
  await page.locator('#undo').click();
  await page.waitForFunction(()=>Math.abs(window.workbench.state.clips.find(c=>c.id==='lx_S02').source_out-490.2)<.001);
  await page.waitForFunction(()=>!document.querySelector('#sourceOut').disabled);
  assert.equal(await page.locator('#originalSourceRange').innerText(),originalLabel);
  await page.setViewportSize({width:390,height:844});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await page.locator('.inspector').screenshot({path:path.join(output,'mobile-original-source.png')});
  const liveProject=await page.request.get('http://127.0.0.1:13214/api/project?id=lanxiang_r06').then(r=>r.json());
  assert.equal(liveProject.current_version,loaded.version);
  assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(output,'receipt.json'),JSON.stringify({passed:true,cases:['same original episode source','end extension .5s','inpoint edit .5s','slider extension','preview new range and automatic stop','start/end actual thumbnails','fixed original range and stable slider scale','original preview does not change edits','single clip reset and undo','neighbor order and mix preserved','mobile layout'],errors},null,2));
  console.log(JSON.stringify({passed:true,output}));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
