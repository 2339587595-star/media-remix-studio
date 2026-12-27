export default function mount({root,input,props,viewport}){
 const canvas=root.querySelector('canvas');canvas.width=viewport.width;canvas.height=viewport.height;
 const ctx=canvas.getContext('2d');if(!ctx)throw new Error('Canvas 2D unavailable');let config=props||{};
 return {
  update({props}){config=props||{};},
  render({timeSeconds}){
   const w=canvas.width,h=canvas.height;const top=h*.04;const dh=h*.60;const dw=dh*(input.naturalWidth/input.naturalHeight);const left=(w-dw)/2;const line=top+dh;
   ctx.resetTransform();ctx.clearRect(0,0,w,h);ctx.fillStyle='#080b11';ctx.fillRect(0,0,w,h);ctx.drawImage(input,left,top,dw,dh);
   const amplitude=Math.max(0,Math.min(20,Number(config.ripplePixels??4)));const strip=3;
   for(let y=line;y<h;y+=strip){const depth=(y-line)/(h-line);const sourceY=input.naturalHeight-(y-line)*input.naturalHeight/dh;
    if(sourceY<=0)break;const sourceHeight=Math.min(strip*input.naturalHeight/dh,sourceY);const shift=amplitude*depth*Math.sin(y*.095-timeSeconds*4.8);
    ctx.save();ctx.globalAlpha=.58*(1-depth*.86);ctx.translate(left+shift,y+strip);ctx.scale(1,-1);ctx.drawImage(input,0,sourceY-sourceHeight,input.naturalWidth,sourceHeight,0,0,dw,strip);ctx.restore();
   }
   const shade=ctx.createLinearGradient(0,line,0,h);shade.addColorStop(0,'rgba(4,10,18,0)');shade.addColorStop(1,'rgba(4,10,18,.78)');ctx.fillStyle=shade;ctx.fillRect(0,line,w,h-line);
  },
  dispose(){canvas.remove();}
 };
}
