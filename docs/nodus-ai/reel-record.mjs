import { createRequire } from 'node:module'; const require=createRequire(import.meta.url); const { chromium } = require('playwright');
import fs from 'node:fs';
const DIR='/tmp/claude-0/nd/frames2'; fs.rmSync(DIR,{recursive:true,force:true}); fs.mkdirSync(DIR);
const sleep=(ms)=>new Promise(r=>setTimeout(r,ms));
const b=await chromium.launch();
const ctx=await b.newContext({viewport:{width:1080,height:1920},deviceScaleFactor:1});
await ctx.addInitScript(()=>{try{sessionStorage.setItem('soegi-demo-pass','ためし');
  if(!sessionStorage.getItem('nodus-history')) sessionStorage.setItem('nodus-history',JSON.stringify([{skill:'job',title:'現場スタッフ求人案',text:'',result:{title:'',catch:'',sections:[],questions:[]}},{skill:'reply',title:'納期変更のお詫び文',text:'',result:{subject:'',body:'',checks:[]}}]));}catch{}});
await ctx.route('http://127.0.0.1:8789/nodus/', async (r)=>{ const res=await r.fetch(); const h={...res.headers()}; delete h['content-security-policy']; await r.fulfill({response:res,headers:h}); });
await ctx.route('**/api/nodus', async (r)=>{ await sleep(700); await r.continue(); });
const p=await ctx.newPage();
await p.goto('file:///tmp/claude-0/nd/stage2.html'); await sleep(2500);
const fr=p.frame({url:/nodus/});
await fr.evaluate(()=>{const st=document.createElement('style');st.textContent='.thread .res,.msg-user{animation:none!important}';document.head.append(st)});
const rect=async(sel,i=0)=>fr.evaluate(([s,i])=>{const el=document.querySelectorAll(s)[i]; if(!el) return null; const r=el.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height};},[sel,i]);
const ev=(fn,arg)=>p.evaluate(fn,arg);
const cdp=await ctx.newCDPSession(p); const frames=[]; let n=0;
cdp.on('Page.screencastFrame', async (f)=>{ const name=`${DIR}/${String(n++).padStart(5,'0')}.jpg`; fs.writeFileSync(name,Buffer.from(f.data,'base64')); frames.push({name,t:f.metadata.timestamp}); try{await cdp.send('Page.screencastFrameAck',{sessionId:f.sessionId});}catch{} });
await cdp.send('Page.startScreencast',{format:'jpeg',quality:92,maxWidth:1080,maxHeight:1920});
await ev(()=>bar(31));
// hook
await sleep(1100); await ev(()=>{document.getElementById('big').classList.add('shake')}); await sleep(500);
await ev(()=>{document.getElementById('x').classList.add('cut')}); await sleep(350);
await ev(()=>{document.getElementById('ans').classList.add('on')}); await sleep(1200);
await ev(()=>show('hook',false));
const app=p.frameLocator('#app');
async function ask(key,text){
  await fr.evaluate((k)=>{document.getElementById('new').click(); document.querySelector(`#skills button[data-key="${k}"]`).click();},key);
  await ev(()=>{const e=document.getElementById('paste'); e.classList.add('on')}); await sleep(250);
  await app.locator('#text').fill(text); await sleep(450);
  await ev(()=>document.getElementById('paste').classList.remove('on'));
  await fr.evaluate(()=>document.getElementById('send').click()); await sleep(1500);
}
// 1 estimate
await ev(()=>cap('1')); await sleep(300);
const comp=await rect('#form'); await ev(([r])=>focus(r,1.35,420),[comp]); await sleep(700);
await ask('estimate','やまびこスーパーの田中です。冬のギフトフェア向けに、ラフランスジャム600個、りんごジャム400個、ジャム3本のギフト120箱の見積をお願いします。12月15日着希望です。');
await ev(()=>{camReset()}); await sleep(300);
let tot=await rect('.res .totals .grand'); await ev(()=>cap('1b'));
await ev(([r])=>focus(r,1.9,470),[tot]); await sleep(950); await ev(([r])=>ring(r,14),[tot]);
await ev(()=>stamp('⏱ 数秒で完成',560,1370,true)); await sleep(1700);
await ev(()=>{ringOff();stampOff();camReset()}); await sleep(450);
// 2 invoice
await ev(()=>cap('2'));
await ask('invoice','山形包材さんの11月分の請求書です。確認をお願いします。');
let bad=await rect('.res tr.bad'); await ev(([r])=>focus(r,2.2,430),[bad]); await sleep(950); await ev(([r])=>ring(r,12),[bad]);
await ev(()=>stamp('計算ミス発見！',300,1180)); await sleep(1800);
await ev(()=>{ringOff();stampOff();camReset()}); await sleep(450);
// 3 rules
await ev(()=>cap('3'));
await ask('rules','充填機でE-07が出た。どうする？');
let ans=await rect('.res .body'); await ev(([r])=>focus(r,1.45,470),[ans]); await sleep(1300);
await ev(()=>cap('3b')); let cite=await rect('.res .cite'); await ev(([r])=>focus(r,1.9,470),[cite]); await sleep(950); await ev(([r])=>ring(r,12),[cite]); await sleep(1400);
await ev(()=>{ringOff();camReset()}); await sleep(450);
// 4 reply
await ev(()=>cap('4'));
await ask('reply','送料と賞味期限を教えてください。まとめて頼むと安くなりますか？');
let body=await rect('.res .body'); await ev(([r])=>focus(r,1.5,470),[body]); await sleep(1700);
// montage
await ev(()=>{show('all',true);cap('')}); await sleep(300);
for(let i=0;i<5;i++){ await ev((i)=>document.querySelectorAll('.chips div')[i].classList.add('on'),i); await sleep(230); }
await sleep(1100);
await ev(()=>{show('cta',true)}); await sleep(3600);
await cdp.send('Page.stopScreencast'); await sleep(300);
fs.writeFileSync(`${DIR}/frames.json`,JSON.stringify(frames)); console.log('frames',frames.length,'secs',(frames.at(-1).t-frames[0].t).toFixed(1));
await b.close();
