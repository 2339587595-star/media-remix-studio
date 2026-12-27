'use strict';
let csrf = '', signature = '';
const $ = s => document.querySelector(s);
const notice = message => { $('#notice').textContent = message; };
const names = {reference:'已有作品 · 仅供参考',draft:'待准备',preparing:'正在准备发布包',ready:'发布包就绪 · 尚未上传发表',scheduled:'已审核 · 等待计划时间',publishing:'正在后台上传与提交',submitted:'已提交 · 审核状态待核实',uncertain:'结果待核实 · 禁止重发',failed:'未完成',blocked:'已停止',cancelled:'已取消'};
async function post(path, data) {
  const response = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json','X-CSRF':csrf},body:JSON.stringify(data)});
  const result = await response.json();
  if (!response.ok) throw Error(result.error || '请求未完成');
  return result;
}
function node(tag, text, cls) {const n = document.createElement(tag); if(text)n.textContent=text;if(cls)n.className=cls;return n;}
async function action(button, callback) {
  button.disabled=true;
  try {await callback();await refresh();} catch(error) {notice(error.message);} finally {button.disabled=false;}
}
function renderJob(job) {
  const box=node('article', '', 'job'), m=job.manifest;
  box.append(node('h3',`${m.platform==='wx'?'视频号':'抖音'} · ${m.title}`),node('strong',names[job.state]||job.state),node('p',job.message));
  if(job.run_at)box.append(node('p',`开始执行时间（洛杉矶）：${new Date(job.run_at*1000).toLocaleString('zh-CN',{timeZone:'America/Los_Angeles'})}`));
  const media=node('div','','preview');
  const video=node('video');video.controls=true;video.preload='none';video.src=`/preview/${job.id}/video`;
  const cover=node('img');cover.src=`/preview/${job.id}/cover`;cover.alt='本次指定封面';
  media.append(video,cover);box.append(media,node('div',m.description,'caption'));
  box.append(node('p',`合集：${m.collection||'不添加'} · 不参与活动`));
  box.append(node('p',m.original_declaration?'原创声明：有可用入口则开启，没有则跳过':'原创声明：本条未请求'));
  if(['draft','failed'].includes(job.state)) {
    const upload=node('button','准备发布包');upload.onclick=()=>action(upload,()=>post('/api/jobs/prepare',{id:job.id}));box.append(upload);
  }
  if(job.state==='ready') {
    const approval=node('label'), check=node('input');check.type='checkbox';check.style.width='auto';check.style.display='inline-block';
    approval.append(check,document.createTextNode(' 我已看过视频、封面和说明，授权发布这条作品'));box.append(approval);
    const label=node('label','开始执行时间（洛杉矶时间；留空立即开始上传）'), time=node('input','','schedule');time.type='datetime-local';label.append(time);box.append(label);
    const publish=node('button','按审核内容发布');publish.onclick=()=>action(publish,async()=>{
      if(!check.checked)throw Error('请先审核本条作品并勾选授权');
      await post('/api/jobs/approve',{id:job.id,run_at:time.value?losAngelesEpoch(time.value):0});notice('这条作品已进入发布计划。');
    });box.append(publish);
  }
  if(['ready','scheduled','draft','failed'].includes(job.state)){
    const cancel=node('button','取消任务','secondary');cancel.onclick=()=>action(cancel,()=>post('/api/jobs/cancel',{id:job.id}));box.append(cancel);
  }
  return box;
}
async function refresh(){
  const response=await fetch('/api/state');if(!response.ok)throw Error('本机服务未响应');
  const state=await response.json();csrf=state.csrf;
  signature=JSON.stringify(state.jobs.map(j=>[j.id,j.state,j.message]));
  renderConnections(state.connections);
  $('#jobs').replaceChildren(...state.jobs.map(renderJob));
}
function form(id,path,done){$(id).onsubmit=event=>{event.preventDefault();const f=event.currentTarget,b=f.querySelector('button');action(b,async()=>{const r=await post(path,Object.fromEntries(new FormData(f)));f.reset();notice(done);return r;});};}
form('#jobForm','/api/jobs','已保存任务，原视频及封面保留。');
function renderConnections(connections){
  for(const platform of ['wx','dy']){
    const c=connections[platform], busy=['starting','waiting'].includes(c.login);
    $(`#${platform}Status`).textContent=c.connected?'已扫码连接':'尚未连接';
    $(`#${platform}Message`).textContent=c.message||(!c.runtime_ready?'后台运行环境正在安装':'');
    $(`#${platform}Login`).disabled=busy||!c.runtime_ready;
    const img=$(`#${platform}Qr`);img.hidden=!c.qrcode;
    if(c.qrcode&&img.getAttribute('src')!==c.qrcode)img.src=c.qrcode;
    if(!c.qrcode)img.removeAttribute('src');
  }
}
for(const platform of ['wx','dy'])$(`#${platform}Login`).onclick=()=>action($(`#${platform}Login`),()=>post('/api/login',{platform}));
function losAngelesEpoch(value){
  const [date,time]=value.split('T'),[y,m,d]=date.split('-').map(Number),[h,n]=time.split(':').map(Number);
  const wall=Date.UTC(y,m-1,d,h,n), format=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Los_Angeles',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  let candidate=wall;
  for(let i=0;i<3;i++){const p=Object.fromEntries(format.formatToParts(candidate).map(x=>[x.type,x.value]));const observed=Date.UTC(+p.year,+p.month-1,+p.day,+p.hour,+p.minute);candidate+=wall-observed;}
  const p=Object.fromEntries(format.formatToParts(candidate).map(x=>[x.type,x.value]));
  if(+p.hour!==h||+p.day!==d)throw Error('该洛杉矶时间因夏令时切换不存在，请另选时间');
  return candidate/1000;
}
$('#refresh').onclick=()=>action($('#refresh'),refresh);
refresh().catch(e=>notice(e.message));
// Status polling only; it never retries uploads or creates publications.
setInterval(async()=>{try{const r=await fetch('/api/state');if(!r.ok)return;const s=await r.json();renderConnections(s.connections);if(signature!==JSON.stringify(s.jobs.map(j=>[j.id,j.state,j.message])))await refresh();}catch{}},2500);
