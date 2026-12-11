// Read-only live AFTERLIGHT catalog/eligibility check. Never submits a task.
const {execFileSync}=require('node:child_process');const fs=require('node:fs');const path=require('node:path');
const {chromium}=require('../frontend/node_modules/playwright');
(async()=>{
 const cookie=JSON.parse(execFileSync('ssh',['-o','ConnectTimeout=10','dicuvictorgabriel@185.4.113.26','sudo python3 /tmp/convergence_browser_session.py'],{encoding:'utf8'}));
 const origin='https://nova-lab.vellurdigital.com',base=origin+'/autopilot/api/convergence/';
 const browser=await chromium.launch({headless:true});try{
  const c=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});await c.addCookies([cookie]);
  const before=await(await c.request.get(base+'state')).json();const project=before.projects.find(p=>p.name==='PROJECT AFTERLIGHT NOVA');
  if(!project||project.id!==11)throw Error('Actual benchmark project not found; do not guess another context');
  const runs=before.runs.filter(r=>r.project===project.id).map(r=>r.id).sort();
  const page=await c.newPage();await page.route('**/services/**/run',route=>route.abort());
  await page.goto(origin+'/autopilot/#/chat');await page.locator('.cv-shell').waitFor();await page.getByRole('combobox',{name:'Proiect activ',exact:true}).selectOption(String(project.id));
  await page.getByRole('navigation',{name:'Navigare mobilă'}).getByRole('button',{name:'Services',exact:true}).click();
  await page.getByRole('heading',{name:'GODOT Creative Pipeline',exact:true}).waitFor();
  const response=await c.request.post(base+'services/godot.creative/preflight',{headers:{'X-Vellur-Request':'1'},data:{project:project.id,inputs:{request:'Eligibility verification only. Do not generate.',max_usd:0.5}}});
  const eligibility=await response.json();if(response.status()!==200||!eligibility.eligible||eligibility.invoked||eligibility.project_id!==project.id)throw Error('Preflight refused '+response.status());
  const anonymous=await browser.newContext();const denied=await anonymous.request.post(base+'services/godot.creative/preflight',{headers:{'X-Vellur-Request':'1'},data:{project:project.id,inputs:{request:'Read-only verification'}}});
  if(![401,403].includes(denied.status()))throw Error('Anonymous preflight unexpectedly accepted');
  const after=await(await c.request.get(base+'state')).json();if(JSON.stringify(runs)!==JSON.stringify(after.runs.filter(r=>r.project===project.id).map(r=>r.id).sort()))throw Error('Project task ledger changed during read-only verification');
  const result={project_id:project.id,project:project.name,service_visible_in_mobile_lab:true,preflight_status:response.status(),...eligibility,anonymous_status:denied.status(),project_task_ids_unchanged:true,paid_generation_started:false};
  const out=process.env.CONVERGENCE_EVIDENCE_DIR||path.join(__dirname,'../frontend/test-results/convergence');fs.mkdirSync(out,{recursive:true});
  await page.screenshot({path:path.join(out,'catalog-afterlight-mobile.png'),fullPage:true});fs.writeFileSync(path.join(out,'catalog-afterlight-preflight.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message.replace(/https?:\/\/[^\s]+/g,'[private URL]'));process.exit(1)});
