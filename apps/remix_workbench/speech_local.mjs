// Run the installed ChatCut speech processor locally, independently of the editor export queue.
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
const {loadFluxNativeAddon,describeFluxNativeLoadError}=await import(pathToFileURL(input.sdk).href);
const loaded=loadFluxNativeAddon({artifactsDir:input.artifacts,storageRoot:input.storage});
if(!loaded.ok)throw new Error(describeFluxNativeLoadError(loaded.error));
const native=loaded.value;
try{
  for(const job of input.jobs){
    await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(new Error('本地演员原声净化超时')),180000);
      native.processing.setEventCallback(event=>{
        if(event.kind==='mossformer2-ready'){clearTimeout(timer);resolve(event);}
        else if(event.kind==='task-failed'){clearTimeout(timer);reject(new Error(event.error?.message||'本地演员原声净化失败'));}
      });
      try{native.processing.requestMossFormer2(job.source,job.output,input.model,{startSample:job.start,endSample:job.end});}
      catch(error){clearTimeout(timer);reject(error);}
    });
    console.log(JSON.stringify({processed:job.output}));
  }
  native.processing.setEventCallback(null);
  process.exit(0);
}catch(error){console.error(error.stack||String(error));process.exit(1);}
