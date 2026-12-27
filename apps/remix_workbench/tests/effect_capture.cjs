const {chromium}=require('../../../work/ac_rework_20261013/node_modules/playwright');
const path=require('path');
(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.goto('http://127.0.0.1:13214/#effectsLibrary');
    await page.waitForFunction(()=>window.workbench?.state&&document.querySelectorAll('.effect-card').length===12);
    await page.addStyleTag({content:'html{scroll-behavior:auto!important}'});
    if(await page.locator('#effectUpload').isVisible())throw Error('hidden file input remains visible');
    const out=path.resolve(__dirname,'../.local/effect-browser');
    await page.locator('#effectsLibrary').screenshot({path:path.join(out,'library-latest.png')});
    await page.selectOption('#effectSelect','water-reflection');
    await page.locator('#effectExperiment').screenshot({path:path.join(out,'parameters-latest.png')});
    await page.setViewportSize({width:390,height:844});
    await page.locator('#effectExperiment').screenshot({path:path.join(out,'mobile-latest.png')});
    if(errors.length)throw Error(errors.join('\n'));
    console.log('UI after restart: library, parameters and hidden upload input passed');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exit(1)});
