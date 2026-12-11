/* Real HTTPS browser probe. Session is read directly from the isolated server;
 * never print cookies, headers or storage state. */
const {execFileSync} = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const {chromium, webkit} = require('../frontend/node_modules/playwright');
const origin = 'https://nova-lab.vellurdigital.com';

(async () => {
  const cookie = JSON.parse(execFileSync('ssh', ['-o','ConnectTimeout=10','dicuvictorgabriel@185.4.113.26',
    'sudo python3 /tmp/convergence_browser_session.py'], {encoding:'utf8'}));
  const out = process.env.CONVERGENCE_EVIDENCE_DIR || path.join(__dirname, '../frontend/test-results/convergence');
  fs.mkdirSync(out,{recursive:true});
  const results=[];
  for (const [name,engine] of [['chromium',chromium],['webkit',webkit]]) {
    const browser=await engine.launch({headless:true});
    try {
      // Some test hosts lack the current CA root. Opt-in is recorded, never a TLS proof.
      const localCaException=process.env.CONVERGENCE_TEST_IGNORE_LOCAL_CA==='1';
      const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,
        ignoreHTTPSErrors:localCaException});
      await context.addCookies([cookie]);
      const page=await context.newPage();
      const errors=[];page.on('pageerror',e=>errors.push(e.message));
      const response=await page.goto(origin+'/autopilot/api/convergence/files/1/index.html');
      if(response.status()!==200) throw Error('artifact HTTPS status '+response.status());
      if(process.env.CONVERGENCE_BROWSER_DEBUG==='1') {
        console.log(JSON.stringify({engine:name,content_type:response.headers()['content-type'],
          csp:response.headers()['content-security-policy'],title:await page.title(),
          body:(await page.locator('body').innerText()).slice(0,600),errors}));
        await page.screenshot({path:path.join(out,'debug-'+name+'.png'),fullPage:true});
      }
      await page.getByRole('heading',{name:'CONVERGENCE_NATIVE_E2E'}).waitFor();
      const counter=page.locator('#counter');
      if(await counter.innerText()!=='0')throw Error('wrong initial counter');
      await page.getByRole('button',{name:'Crește'}).tap();
      await page.getByRole('button',{name:'Crește'}).tap();
      if(await counter.innerText()!=='2')throw Error('counter is not playable');
      for (const width of [320,390,430]) {
        await page.setViewportSize({width,height:844});
        if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('horizontal overflow '+width);
      }
      if(errors.length)throw Error('browser runtime errors: '+errors.join(';'));
      await page.screenshot({path:path.join(out,'native-proof-'+name+'.png'),fullPage:true});
      results.push({engine:name,https:200,counter:'0 -> 2',widths:[320,390,430],page_errors:0,
        local_test_ca_exception:localCaException});
    } finally {await browser.close();}
  }
  fs.writeFileSync(path.join(out,'native-proof-browser.json'),JSON.stringify(results,null,2));
  console.log(JSON.stringify(results));
})().catch(e=>{console.error(e.message);process.exit(1)});
