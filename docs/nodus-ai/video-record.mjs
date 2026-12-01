import { createRequire } from 'node:module'; const require=createRequire(import.meta.url); const { chromium } = require('playwright');
import fs from 'node:fs';
const DIR='/tmp/claude-0/nd/frames'; fs.rmSync(DIR,{recursive:true,force:true}); fs.mkdirSync(DIR);
const sleep=(ms)=>new Promise(r=>setTimeout(r,ms));
const b=await chromium.launch();
const ctx=await b.newContext({viewport:{width:1080,height:1920},deviceScaleFactor:1});
await ctx.addInitScript(()=>{try{
  sessionStorage.setItem('soegi-demo-pass','ためし');
  if(!sessionStorage.getItem('nodus-history')) sessionStorage.setItem('nodus-history',JSON.stringify([
    {skill:'job',title:'現場スタッフ求人案',text:'',result:{title:'',catch:'',sections:[],questions:[]}},
    {skill:'reply',title:'納期変更のお詫び文',text:'',result:{subject:'',body:'',checks:[]}}]));
}catch{}});
await ctx.route('http://127.0.0.1:8789/nodus/', async (r)=>{ const res=await r.fetch(); const h={...res.headers()}; delete h['content-security-policy']; await r.fulfill({response:res,headers:h}); });
await ctx.route('**/api/nodus', async (r)=>{ await sleep(1400); await r.continue(); });
const p=await ctx.newPage();
await p.goto('file:///tmp/claude-0/nd/stage.html'); await sleep(2500);
await p.frame({url:/nodus/}).evaluate(()=>{document.documentElement.style.zoom='1.15'; document.querySelector('.app').style.height='calc(100vh / 1.15)'; document.body.style.overflow='hidden';}); await sleep(300);
const app=p.frameLocator('#app');
const cdp=await ctx.newCDPSession(p);
const frames=[]; let i=0;
cdp.on('Page.screencastFrame', async (f)=>{ const name=`${DIR}/${String(i++).padStart(5,'0')}.jpg`; fs.writeFileSync(name,Buffer.from(f.data,'base64')); frames.push({name,t:f.metadata.timestamp}); try{await cdp.send('Page.screencastFrameAck',{sessionId:f.sessionId});}catch{} });
await cdp.send('Page.startScreencast',{format:'jpeg',quality:92,maxWidth:1080,maxHeight:1920,everyNthFrame:1});
const T0=Date.now();
await p.evaluate(()=>scene(0)); await sleep(3200);

async function run(n, key, text, after=4200){
  await p.evaluate((n)=>scene(n), n); await sleep(700);
  await app.locator(`#skills button[data-key="${key}"]`).click(); await sleep(400);
  await app.locator('#text').click();
  await app.locator('#text').pressSequentially(text,{delay:28});
  await sleep(400);
  await app.locator('#send').click();
  await sleep(after);
}
await run(1,'estimate','やまびこスーパーの田中です。冬のギフトフェア向けに、ラフランスジャム600個、りんごジャム400個、ジャム3本のギフト120箱の見積をお願いします。12月15日着希望です。',7000);
await app.locator('#new').click(); await sleep(500);
await run(2,'reply','送料と賞味期限を教えてください。まとめて頼むと安くなりますか？',5400);
await app.locator('#new').click(); await sleep(500);
await run(3,'rules','充填機でE-07が出た。どうする？',5200);
await app.locator('#new').click(); await sleep(500);
await run(4,'invoice','山形包材さんの11月分の請求書です。確認をお願いします。',5600);
await p.evaluate(()=>outro()); await sleep(4200);
await cdp.send('Page.stopScreencast'); await sleep(300);
fs.writeFileSync(`${DIR}/frames.json`,JSON.stringify(frames));
console.log('frames',frames.length,'secs',(Date.now()-T0)/1000);
await b.close();
