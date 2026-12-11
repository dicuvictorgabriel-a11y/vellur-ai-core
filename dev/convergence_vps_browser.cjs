/* Independent browser probe using NOVA's already installed Chromium. */
const fs=require('node:fs');
const {chromium}=require('playwright-core');
(async()=>{
  const cookie=JSON.parse(fs.readFileSync(0,'utf8'));
  const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
  try{
    const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
    await context.addCookies([cookie]);
    const page=await context.newPage();const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    const response=await page.goto('https://nova-lab.vellurdigital.com/autopilot/api/convergence/files/1/index.html');
    if(response.status()!==200)throw Error('HTTPS '+response.status());
    await page.getByRole('heading',{name:'CONVERGENCE_NATIVE_E2E'}).waitFor({timeout:5000});
    if(await page.locator('#counter').innerText()!=='0')throw Error('initial counter');
    await page.getByRole('button',{name:'Crește'}).tap();
    await page.getByRole('button',{name:'Crește'}).tap();
    if(await page.locator('#counter').innerText()!=='2')throw Error('button does not work');
    const viewports=[];
    for(const width of [320,390,430]){
      await page.setViewportSize({width,height:844});
      viewports.push({width,overflow:await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)});
    }
    if(errors.length||viewports.some(v=>v.overflow))throw Error('runtime/overflow failure');
    console.log(JSON.stringify({passed:true,engine:'Chromium '+browser.version(),tls_verified:true,
      counter:'0 -> 2',page_errors:errors,viewports,screenshot:(await page.screenshot({fullPage:true})).toString('base64')}));
  }finally{await browser.close()}
})().catch(e=>{console.log(JSON.stringify({passed:false,error:e.message}));process.exit(1)});
