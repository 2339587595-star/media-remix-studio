'use strict';
let availableAIModels=[],aiPolicyVersion='20261015-astra-ultra';
function aiChoice(){return {model:document.getElementById('aiModel')?.value||'gpt-6-astra',effort:document.getElementById('aiEffort')?.value||'ultra'};}
function augmentAIRequest(path,body){
  if(!['/api/tasks','/api/codex-edit','/api/create-topic','/api/retry-task'].includes(path))return body;
  const choice=aiChoice();
  return path==='/api/tasks'?{...body,context:{...(body.context||{}),...choice}}:{...body,...choice};
}
function showAIPolicy(){const value=aiChoice();$('modelPolicy').textContent='AI：'+value.model.replace(/^gpt-/,'GPT-')+' · '+value.effort;$('modelPolicy').hidden=false;localStorage.setItem('remix_ai_choice',JSON.stringify({...value,policy_version:aiPolicyVersion}));}
function renderAIEfforts(preferred='high'){
  const row=availableAIModels.find(m=>m.model===$('aiModel').value),efforts=row?.supportedReasoningEfforts?.map(e=>e.reasoningEffort)||['high'];
  const names={low:'Low · 快速',medium:'Medium · 均衡',high:'High · 高',xhigh:'Extra High · 极高',max:'Max',ultra:'Ultra'};
  $('aiEffort').innerHTML=efforts.map(e=>`<option value="${esc(e)}">${esc(names[e]||e)}</option>`).join('');
  $('aiEffort').value=efforts.includes(preferred)?preferred:row?.defaultReasoningEffort||efforts[0];showAIPolicy();
}
async function initModelControls(policy){
  const data=await api('/api/models');availableAIModels=data.models;
  aiPolicyVersion=policy.policy_version||aiPolicyVersion;
  let preferred=policy;try{const saved=JSON.parse(localStorage.getItem('remix_ai_choice')||'{}');if(saved.policy_version===aiPolicyVersion)preferred={...policy,...saved};}catch{}
  $('aiModel').innerHTML=availableAIModels.map(m=>`<option value="${esc(m.model)}">${esc(m.displayName||m.model)}</option>`).join('');
  $('aiModel').value=availableAIModels.some(m=>m.model===preferred.model)?preferred.model:policy.model;
  renderAIEfforts(preferred.effort);
  $('aiModel').onchange=()=>renderAIEfforts($('aiEffort').value);$('aiEffort').onchange=showAIPolicy;
}
