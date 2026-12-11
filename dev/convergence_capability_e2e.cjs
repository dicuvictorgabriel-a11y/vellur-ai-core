// Real owner-authenticated Lab UI -> published n8n -> shared isolated Godot runtime.
// No native agent/model call. Bearers stay in memory, not evidence or logs.
const {execFileSync,execFile}=require('node:child_process');
const {promisify}=require('node:util');const fs=require('node:fs');const path=require('node:path');
const {chromium,webkit}=require('../frontend/node_modules/playwright');
const origin='https://nova-lab.vellurdigital.com';
(async()=>{
 const cookie=JSON.parse(execFileSync('ssh',['-o','ConnectTimeout=10','dicuvictorgabriel@185.4.113.26','sudo python3 /tmp/convergence_browser_session.py'],{encoding:'utf8'}));
 const out=process.env.CONVERGENCE_EVIDENCE_DIR||path.join(__dirname,'../frontend/test-results/convergence');fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true});let result;
 try{
  const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});await context.addCookies([cookie]);
  const page=await context.newPage();await page.goto(origin+'/autopilot/#/chat');await page.locator('.cv-shell').waitFor();
  const mobile=page.getByRole('navigation',{name:'Navigare mobilă'});
  await mobile.getByRole('button',{name:'Projects',exact:true}).tap();await page.getByRole('button',{name:'Proiect nou',exact:true}).tap();
  await page.getByLabel('Numele proiectului').fill('Delegated Godot acceptance '+Date.now());
  const created=page.waitForResponse(r=>r.url().endsWith('/convergence/projects')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Creează proiectul',exact:true}).tap();const project=await(await created).json();
  if(project.id===7||project.id===9)throw Error('Acceptance must never use VISION or AFTERLIGHT');
  await mobile.getByRole('button',{name:'Services',exact:true}).tap();
  await page.getByRole('button').filter({has:page.getByRole('heading',{name:'Deterministic Godot acceptance',exact:true})}).tap();
  await page.getByLabel('Test request').fill('Deterministic real Godot integration; no models.');
  const submitted=page.waitForResponse(r=>r.url().includes('/services/test.godot-delegation/run')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Pornește serviciul',exact:true}).tap();const response=await submitted;
  if(response.status()!==202)throw Error('Lab service rejected '+response.status());let run=await response.json();
  if(run.project!==project.id)throw Error('Service bound to wrong project');
  const binding=promisify(execFile)('ssh',['-o','ConnectTimeout=10','dicuvictorgabriel@185.4.113.26','sudo python3 /tmp/convergence_capability_binding_check.py '+run.id],{encoding:'utf8'});
  for(let i=0;i<150;i++){
   await page.waitForTimeout(1000);const state=await(await context.request.get(origin+'/autopilot/api/convergence/state')).json();run=state.runs.find(r=>r.id===run.id);
   if(['succeeded','failed','unverified','cancelled','interrupted'].includes(run.state))break;
  }
  const bindingResult=JSON.parse((await binding).stdout);
  const evidence={parent_task_id:run.id,project_id:project.id,state:run.state,independently_verified:run.result.verification?.verified===true,
   service_result:run.result.service_result?Object.fromEntries(Object.entries(run.result.service_result).filter(([k])=>['lab_project_id','import_rc','run_rc','export_rc','browser_gate_ok','files_written','files_failed'].includes(k))):{},binding:bindingResult,paid_calls:0,afterlight_started:false};
  fs.writeFileSync(path.join(out,'capability-lab-e2e.json'),JSON.stringify(evidence,null,2));
  if(run.state!=='succeeded'||!run.result.verification?.verified||!run.result.preview_url)throw Error('Real Lab service did not pass: '+JSON.stringify(evidence));
  result={...evidence,browsers:[]};await page.screenshot({path:path.join(out,'capability-lab-activity.png'),fullPage:true});
  for(const [name,engine] of [['chromium',chromium],['webkit',webkit]]){
   const b=await engine.launch({headless:true});try{
    const c=await b.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});const p=await c.newPage();const errors=[];const fetched=[];
    p.on('pageerror',e=>errors.push(e.message.split('\n')[0]));p.on('response',r=>{if(/\.(wasm|pck)$/.test(new URL(r.url()).pathname))fetched.push({kind:r.url().endsWith('.wasm')?'wasm':'pck',status:r.status()});});
    const res=await p.goto(run.result.preview_url,{waitUntil:'domcontentloaded',timeout:60000});await p.waitForFunction(()=>document.body.dataset.visionReady==='1',{},{timeout:60000});
    const canvas=p.locator('canvas');const box=await canvas.boundingBox();
    for(let n=1;n<=2;n++){await canvas.tap({position:{x:box.width*195/390,y:box.height*340/844}});await p.waitForFunction(n=>document.body.dataset.visionScore===String(n),n,{timeout:10000});}
    await p.screenshot({path:path.join(out,'capability-game-'+name+'.png'),fullPage:true});
    if(errors.length||res.status()!==200||fetched.length<2||fetched.some(x=>x.status!==200))throw Error('Playable preview failed '+name);
    result.browsers.push({engine:name,https:res.status(),score:2,fetched,page_errors:errors,cookies:(await c.cookies()).length});
   }finally{await b.close()}
  }
 }finally{await browser.close()}
 fs.writeFileSync(path.join(out,'capability-lab-e2e.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
})().catch(e=>{console.error(e.message.replace(/https?:\/\/[^\s]+/g,'[private URL]'));process.exit(1)});
