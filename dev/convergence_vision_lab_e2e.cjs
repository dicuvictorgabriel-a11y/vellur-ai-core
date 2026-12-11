// Actual authenticated NOVA Lab UI submission; no standalone workflow harness.
const {execFileSync}=require('node:child_process');
const fs=require('node:fs');const path=require('node:path');
const {chromium}=require('../frontend/node_modules/playwright');
const origin='https://nova-lab.vellurdigital.com';
(async()=>{
 const cookie=JSON.parse(execFileSync('ssh',['-o','ConnectTimeout=10','dicuvictorgabriel@185.4.113.26','sudo python3 /tmp/convergence_browser_session.py'],{encoding:'utf8'}));
 const out=process.env.CONVERGENCE_EVIDENCE_DIR||path.join(__dirname,'../frontend/test-results/convergence');
 fs.mkdirSync(out,{recursive:true});const mode=process.env.VISION_LAB_MODE||'fresh';
 const browser=await chromium.launch({headless:true});
 try{
  const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});await context.addCookies([cookie]);
  const page=await context.newPage();await page.goto(origin+'/autopilot/#/chat');await page.locator('.cv-shell').waitFor();
  await page.getByLabel('Proiect activ').selectOption('7');
  if(mode==='full'){
   await page.locator('select[aria-label="Conversație"]').selectOption('1877aaaca53f4b4dbdedfbd253d4395a');
   await page.getByRole('button',{name:'Continuă / cere o revizie',exact:true}).click();
  }
  const message=mode==='fresh'
   ? 'Retest de conectare PROJECT VISION prin NOVA Lab, conversație nouă: apelează vision_runtime o singură dată cu action status și lab_context din runtime_context al envelope-ului curent. Returnează project_id și ok din rezultatul efectiv. Fără cercetare, nova_runtime, fișiere sau alte operații.'
   : 'Retest real end-to-end al cererii blocate anterior, în aceeași conversație PROJECT VISION. Folosește vision_runtime cu lab_context din runtime_context al envelope-ului curent, ca proprietate a operației JSON. Inputul tool-ului este {payload:"JSON string"}; în string pune action și lab_context, fără payload suplimentar și fără args. Execută secvențial: read main.gd; read lab-path-proof.txt (fișierul există acum); write lab-path-proof.txt cu textul exact NOVA_LAB_VISION_CONTEXT_OK folosind hash-ul citit; read lab-path-proof.txt CU expected_sha256 întors de write, ca o cerere explicită pentru acea versiune; godot_info; godot_import; godot_run; godot_export; verify. Păstrează jocul existent. Fără cercetare, alte fișiere, shell sau nova_runtime. Inspectează fiecare rezultat real; dacă verify e neconcludent din resurse, raportează-l sincer. Clasifică o singură dată. Nu repeta același apel cu același ID dacă nu a pornit o nouă execuție. Încheie concis cu rezultatele și preview-ul returnat efectiv.';
  await page.getByRole('textbox',{name:'Mesaj către NOVA'}).fill(message);
  const responsePromise=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname==='/autopilot/api/convergence/runs');
  await page.getByRole('button',{name:'Trimite mesajul',exact:true}).click();
  const response=await responsePromise;const admitted=await response.json();
  if(response.status()!==202)throw Error('Lab admission failed '+response.status());
  const evidence={mode,run_id:admitted.id,project:admitted.project,agent_id:admitted.agent_id,version:admitted.version,submitted_via:'NOVA Lab UI',state:admitted.state};
  fs.writeFileSync(path.join(out,'vision-lab-'+mode+'-admission.json'),JSON.stringify(evidence,null,2));
  console.log(JSON.stringify({admitted:evidence}));
  let final;
  for(let n=0;n<150;n++){
   const state=await context.request.get(origin+'/autopilot/api/convergence/state');
   final=(await state.json()).runs.find(r=>r.id===admitted.id);
   if(final&&!['running','verifying'].includes(final.state))break;
   await page.waitForTimeout(1000);
  }
  const events=(await (await context.request.get(origin+'/autopilot/api/convergence/runs/'+admitted.id+'/events')).json()).events;
  Object.assign(evidence,{state:final.state,conversation:final.conversation,
   approvals:final.result.approvals?.length||0,verification:final.result.verification?.verified||false,
   runtime_actions:events.filter(e=>e.kind==='runtime').map(e=>e.data.action),
   scope_calls:events.filter(e=>e.kind==='scoped_identity').map(e=>({scope:e.data.scope,execution_id:e.data.execution_id})),
   text:(final.result.text||'').replace(/https?:\/\/vision-preview\.vellurdigital\.com\/convergence\/view\/[^\s)]+/g,'[private verified preview]').replace(/[0-9a-f]{32}\.[0-9a-f]{64}/g,'[Lab correlation proof]'),has_preview:!!final.result.preview_url,errors:events.filter(e=>e.kind==='failed').map(e=>e.data)});
  await page.screenshot({path:path.join(out,'vision-lab-'+mode+'.png'),fullPage:true});
  fs.writeFileSync(path.join(out,'vision-lab-'+mode+'.json'),JSON.stringify(evidence,null,2));
  console.log(JSON.stringify(evidence));
  if(mode==='full'?(final.state!=='succeeded'||!evidence.verification||!evidence.has_preview):!evidence.runtime_actions.includes('status'))process.exitCode=1;
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message.replace(/https?:\/\/[^\s]+/g,'[private URL]'));process.exit(1)});
