const {execFileSync}=require('node:child_process');
const fs=require('node:fs');const path=require('node:path');
const {chromium,webkit}=require('../frontend/node_modules/playwright');
const origin='https://nova-lab.vellurdigital.com';
(async()=>{
  const cookie=JSON.parse(execFileSync('ssh',['-o','ConnectTimeout=10','dicuvictorgabriel@185.4.113.26','sudo python3 /tmp/convergence_browser_session.py'],{encoding:'utf8'}));
  const out=process.env.CONVERGENCE_EVIDENCE_DIR||path.join(__dirname,'../frontend/test-results/convergence');
  fs.mkdirSync(out,{recursive:true});const results=[];
  for(const [name,engine] of [['chromium',chromium],['webkit',webkit]]){
    if(process.env.CONVERGENCE_ENGINES && !process.env.CONVERGENCE_ENGINES.split(',').includes(name))continue;
    const browser=await engine.launch({headless:true});
    try{
      const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
      await context.addCookies([cookie]);const page=await context.newPage();const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.goto(origin+'/autopilot/#/chat');await page.locator('.cv-shell').waitFor();
      const mobile=page.getByRole('navigation',{name:'Navigare mobilă'});
      const widths=[];
      for(const width of [320,390,430]){
        await page.setViewportSize({width,height:844});
        for(const tab of ['Chat','Projects','Services','Activity']){
          await mobile.getByRole('button',{name:tab,exact:true}).tap();
          await page.waitForTimeout(120);
          if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)){
            await page.screenshot({path:path.join(out,'overflow-'+name+'.png'),fullPage:true});
            const offenders=await page.evaluate(()=>({inner:innerWidth,client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,
              elements:Array.from(document.querySelectorAll('body *')).map(e=>({tag:e.tagName,c:e.className,w:e.getBoundingClientRect().width,right:e.getBoundingClientRect().right,scroll:e.scrollWidth})).filter(e=>e.right>document.documentElement.clientWidth||e.scroll>e.w+1).slice(-12)}));
            throw Error(name+' overflow '+tab+' '+width+' '+JSON.stringify(offenders));
          }
        }
        widths.push(width);
      }
      await mobile.getByRole('button',{name:'Projects',exact:true}).tap();
      await page.getByRole('button',{name:'Proiect nou',exact:true}).tap();
      await page.getByLabel('Numele proiectului').fill('Mobile acceptance · '+name);
      await page.getByRole('button',{name:'Creează proiectul',exact:true}).tap();
      await page.getByRole('dialog').waitFor({state:'hidden'});
      await page.getByRole('textbox',{name:'Mesaj către NOVA'}).fill('Proiect persistent: verificare mobilă.');
      await page.setViewportSize({width:390,height:530});
      await page.locator('#nova-chat-input').scrollIntoViewIfNeeded();
      await page.screenshot({path:path.join(out,'studio-chat-'+name+'.png'),fullPage:true});
      await page.setViewportSize({width:390,height:844});
      await mobile.getByRole('button',{name:'Services',exact:true}).tap();
      await page.getByRole('heading',{name:'Notă de proiect',exact:true}).waitFor();
      await page.screenshot({path:path.join(out,'studio-services-'+name+'.png'),fullPage:true});
      await page.getByRole('button').filter({has:page.getByRole('heading',{name:'Notă de proiect',exact:true})}).tap();
      await page.getByLabel('Ideea ta').fill('Dovadă de serviciu n8n real');
      await page.getByRole('button',{name:'Pornește serviciul',exact:true}).tap();
      await page.getByRole('heading',{name:'Activity',exact:true}).waitFor();
      if(errors.length)throw Error('page errors '+errors.join(';'));
      results.push({engine:name,viewports:widths,tabs:4,project_created:true,service_submitted:true,page_errors:0});
    }finally{await browser.close()}
  }
  fs.writeFileSync(path.join(out,'mobile-studio.json'),JSON.stringify(results,null,2));console.log(JSON.stringify(results));
})().catch(e=>{console.error(e.message);process.exit(1)});
