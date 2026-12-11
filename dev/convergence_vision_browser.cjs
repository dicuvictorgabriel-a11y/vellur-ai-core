// Capability URLs stay in process memory; screenshots/evidence contain no token.
const {execFileSync}=require('node:child_process');
const fs=require('node:fs');const path=require('node:path');
const {chromium,webkit}=require('../frontend/node_modules/playwright');
(async()=>{
 const run=process.env.VISION_LAB_RUN_ID;
 if(run&&!/^[0-9a-f]{32}$/.test(run))throw Error('Invalid Lab run identifier');
 const command=run?'sudo python3 /tmp/convergence_vision_lab_preview.py '+run:
  "sudo python3 -c 'from pathlib import Path; print(Path(\"/opt/nova-convergence/vision-preview-receipt.json\").read_text())'";
 const receipt=JSON.parse(execFileSync('ssh',['-o','ConnectTimeout=10','dicuvictorgabriel@185.4.113.26',command],{encoding:'utf8'}));
 if(new URL(receipt.preview_url).origin!=='https://vision-preview.vellurdigital.com')throw Error('Unexpected preview origin');
 const out=process.env.CONVERGENCE_EVIDENCE_DIR||path.join(__dirname,'../frontend/test-results/convergence');
 fs.mkdirSync(out,{recursive:true});const results=[];
 for(const [name,engine] of [['chromium',chromium],['webkit',webkit]]){
  if(process.env.CONVERGENCE_ENGINES&&!process.env.CONVERGENCE_ENGINES.split(',').includes(name))continue;
  const browser=await engine.launch({headless:true});
  try{
   const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
   const page=await context.newPage();const errors=[];const fetched=[];
   page.on('pageerror',e=>errors.push(e.message.split('\n')[0]));
   page.on('response',r=>{if(/\.(wasm|pck)$/.test(new URL(r.url()).pathname))fetched.push({kind:r.url().endsWith('.wasm')?'wasm':'pck',status:r.status()});});
   const response=await page.goto(receipt.preview_url,{timeout:60000,waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>document.body.dataset.visionReady==='1',{},{timeout:60000});
   const canvas=page.locator('canvas');await canvas.waitFor({state:'visible'});
   const box=await canvas.boundingBox();
   await canvas.tap({position:{x:box.width*195/390,y:box.height*340/844}});
   await page.waitForFunction(()=>document.body.dataset.visionScore==='1',{},{timeout:10000});
   await canvas.tap({position:{x:box.width*195/390,y:box.height*340/844}});
   await page.waitForFunction(()=>document.body.dataset.visionScore==='2',{},{timeout:10000});
   await page.screenshot({path:path.join(out,'vision-godot-'+name+'.png'),fullPage:true});
   const privateApi=await context.request.get('https://vision-preview.vellurdigital.com/autopilot/api/convergence/state');
   const runtimeApi=await context.request.post('https://vision-preview.vellurdigital.com/convergence/internal/scoped-tool',{data:{}});
   results.push({engine:name,https:response.status()===200,ready:true,score:2,fetched,page_errors:errors,
    no_overflow:await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),
    no_cookies:(await context.cookies()).length===0,private_api_status:privateApi.status(),runtime_api_status:runtimeApi.status()});
  }finally{await browser.close()}
 }
 fs.writeFileSync(path.join(out,run?'vision-lab-playable-browser.json':'vision-playable-browser.json'),JSON.stringify(results,null,2));
 console.log(JSON.stringify(results));
 if(results.some(r=>r.page_errors.length||r.private_api_status!==404||r.runtime_api_status!==404||!r.no_cookies||!r.no_overflow))process.exit(1);
})().catch(e=>{console.error(e.message.replace(/https?:\/\/[^\s]+/g,'[private preview URL]'));process.exit(1)});
