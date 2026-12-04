import { createRequire } from 'node:module'; import { spawn } from 'node:child_process'; import path from 'node:path';
const require=createRequire('/opt/node-tools/node_modules/'); const { chromium }=require('playwright');
const [,, out, secs='31', fps='30']=process.argv;
const N=Math.round(Number(secs)*Number(fps));
const ff=spawn('ffmpeg',['-y','-loglevel','error','-f','image2pipe','-framerate',fps,'-c:v','mjpeg','-i','-','-c:v','libx264','-preset','slow','-crf','18','-pix_fmt','yuv420p','-r',fps,out],{stdio:['pipe','inherit','inherit']});
const b=await chromium.launch(); const p=await b.newPage({viewport:{width:1080,height:1920}});
await p.goto('file://'+path.resolve(path.dirname(new URL(import.meta.url).pathname),'cm.html'));
await p.evaluate(()=>document.fonts.ready); await p.waitForTimeout(800);
for(let i=0;i<N;i++){
  await p.evaluate((t)=>window.seek(t), i/Number(fps));
  const buf=await p.screenshot({type:'jpeg',quality:95});
  if(!ff.stdin.write(buf)) await new Promise(r=>ff.stdin.once('drain',r));
  if(i%150===0) process.stdout.write(`  ${i}/${N}\n`);
}
ff.stdin.end(); await b.close(); await new Promise(r=>ff.on('close',r));
