export default function mount({root,input,props,viewport}){
 const canvas=root.querySelector('canvas');canvas.width=viewport.width;canvas.height=viewport.height;
 const ctx=canvas.getContext('2d');if(!ctx)throw new Error('Canvas 2D unavailable');
 let config=props||{};
 return {
  update({props}){config=props||{};},
  render({progress}){
   const w=canvas.width,h=canvas.height;const p=Math.min(1,Math.max(0,progress));const e=p*p*(3-2*p);
   ctx.resetTransform();ctx.clearRect(0,0,w,h);ctx.save();ctx.filter='grayscale(100%)';ctx.drawImage(input,0,0,w,h);ctx.restore();
   if(p===0)return;
   ctx.save();ctx.beginPath();ctx.rect(0,0,w*e,h);ctx.clip();ctx.clearRect(0,0,w,h);ctx.drawImage(input,0,0,w,h);ctx.restore();
   if(p>0&&p<1&&config.edgeLine!==false){ctx.fillStyle='rgba(255,255,255,.45)';ctx.fillRect(w*e-1,0,2,h);}
  },
  dispose(){canvas.remove();}
 };
}
