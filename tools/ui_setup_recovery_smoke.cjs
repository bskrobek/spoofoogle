/* Synthetic setup recovery: ready recheck, reconnect guidance, confirmation and cancellation. */
const {chromium}=require('playwright-core');
const fs=require('fs'),http=require('http'),path=require('path'),assert=require('node:assert/strict');
const root=path.join(__dirname,'../app/panel'),seed=JSON.parse(fs.readFileSync(process.argv[2]));
async function refreshPage(page){await page.evaluate(async()=>{const deadline=Date.now()+10000;while(busy&&Date.now()<deadline)await new Promise(resolve=>setTimeout(resolve,25));if(busy)throw Error('Background refresh did not finish');if(!await refresh({background:true}))throw Error('Setup fixture refresh was skipped');});}
(async()=>{
 const server=http.createServer((req,res)=>{const name=req.url==='/'?'index.html':req.url.slice(1),allowed=new Set(['index.html','app.js','onboarding.js','i18n.js','i18n_catalog.js','styles.css','logo-mark.png','favicon.svg']);const file=path.join(root,name);if(!allowed.has(name)||!fs.existsSync(file)){res.writeHead(404).end();return;}res.setHeader('content-type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.png')?'image/png':'text/html');res.end(fs.readFileSync(file));});
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.MINI_TEST_CHROMIUM||undefined,headless:true});let journeys=0;
 try{for(const language of ['pl','en'])for(const width of [1440,390]){
  const state=structuredClone(seed.devices);state.onboarding={...state.onboarding,completed:true,required:false,step:'finish'};
  const device=state.speakers.find(d=>d.driver==='managed');state.speakers=[device];state.devices=[device];
  device.status='active';device.standalone=false;device.ha_room='Synthetic HA room';device.actions={...device.actions,disconnect:true};
  device.setup={...device.setup,phase:'ready',busy:false,configuration_ready:true,mcp_configured:true,message:'Konfiguracja i test głośnika zostały potwierdzone.',actions:{start:true},requirements:{tls:true,private_config:true,public_config:true}};
  const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage(),errors=[],requests=[],controlRequests=[];
  await page.addInitScript(language=>localStorage.setItem('spoofoogle.ui-language',language),language);
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/api/**',async route=>{
   const endpoint=new URL(route.request().url()).pathname;let result={};
   if(endpoint==='/api/session')result={configured:true,authenticated:true};
   else if(endpoint==='/api/state')result=state;
   else if(endpoint==='/api/speakers/setup/diagnostics')result={schema_version:2,privacy:{credentials:false},findings:['oauth_missing']};
   else if(endpoint==='/api/speakers/control'){controlRequests.push(route.request().postDataJSON());}
   else if(endpoint==='/api/speakers/setup'){
    const data=route.request().postDataJSON();requests.push(data);
    if(data.action==='start'){
     assert.equal(data.standalone,false);
     device.setup={...device.setup,id:'synthetic-setup-check',phase:'awaiting_voice',busy:true,restart_required:false,remaining_seconds:119,message:'Powiedz Hey Google i zadaj krótkie pytanie przy tym głośniku.',actions:{cancel:true}};
    }else if(data.action==='confirm')device.setup={...device.setup,phase:'ready',busy:false,message:'Konfiguracja i test głośnika zostały potwierdzone.',actions:{start:true}};
    else if(data.action==='cancel')device.setup={...device.setup,phase:'cancelled',busy:false,message:'Przygotowanie anulowane.',actions:{start:true}};
    else throw Error('Unexpected setup action');
    result={setup:device.setup};
   }
   await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
  });
  await page.goto('http://127.0.0.1:'+server.address().port+'/#devices');
  assert.equal(await page.locator('[data-setup-diagnostics]').innerText(),language==='pl'?'Pobierz raport diagnostyczny':'Download diagnostic report');
  for(const phase of ['needs_preparation','queued','capturing','awaiting_voice','awaiting_confirmation']){device.setup={...device.setup,phase,busy:phase!=='needs_preparation'};await refreshPage(page);assert.equal(await page.locator('[data-setup-diagnostics]').count(),0);}
  for(const phase of ['ready','error','cancelled','interrupted']){device.setup={...device.setup,phase,busy:false};await refreshPage(page);assert.equal(await page.locator('[data-setup-diagnostics]').count(),1);}
  device.setup={...device.setup,phase:'ready',busy:false};await refreshPage(page);
  const downloadEvent=page.waitForEvent('download');
  await page.locator('[data-setup-diagnostics]').click();
  const download=await downloadEvent;assert.equal(download.suggestedFilename(),'spoofoogle-setup-report.json');
  const stream=await download.createReadStream(),chunks=[];for await(const chunk of stream)chunks.push(chunk);
  assert.equal(JSON.parse(Buffer.concat(chunks).toString()).schema_version,2);assert.deepEqual(requests,[]);assert.deepEqual(controlRequests,[]);
  await page.locator('[data-setup-action=start]').click();await page.locator('.setup-countdown').waitFor();
  let instruction=await page.locator('[data-setup-instruction]').innerText();
  assert(instruction.includes(language==='pl'?'Powiedz Hey Google':'Say Hey Google'));
  assert(!instruction.includes(language==='pl'?'Gdy głośnik':'Once the speaker'));
  device.setup={...device.setup,phase:'awaiting_reconnect',restart_required:true,remaining_seconds:180,message:'Nie dotarło jeszcze połączenie głosowe. Jeśli po pytaniu słyszysz „Something went wrong”, odłącz głośnik na 10 sekund, podłącz i po uruchomieniu ponów pytanie.'};
  await refreshPage(page);
  assert((await page.locator('.setup-status-line').innerText()).includes(language==='pl'?'Przywróć':'Restore'));
  assert((await page.locator('.setup-countdown').innerText()).includes('180'));
  assert((await page.locator('[data-setup-instruction]').innerText()).includes('Something went wrong'));
  device.setup={...device.setup,phase:'awaiting_voice',remaining_seconds:160,message:'Gdy głośnik już się uruchomi, powiedz Hey Google i zadaj przy nim krótkie pytanie.'};
  await refreshPage(page);
  assert((await page.locator('[data-setup-instruction]').innerText()).includes(language==='pl'?'Gdy głośnik':'Once the speaker'));
  device.setup={...device.setup,phase:'awaiting_confirmation',message:'Odpowiedź została wysłana. Potwierdź, czy była słyszalna i nie było błędu.',actions:{confirm:true}};
  await refreshPage(page);await page.locator('[data-setup-action=confirm]').click();
  await page.waitForFunction(()=>state.speakers[0].setup.phase==='ready');
  await page.locator('[data-setup-action=start]').click();await page.waitForFunction(()=>state.speakers[0].setup.phase==='awaiting_voice');
  instruction=await page.locator('[data-setup-instruction]').innerText();assert(!instruction.includes(language==='pl'?'Gdy głośnik':'Once the speaker'));
  await page.locator('[data-setup-action=cancel]').click();await page.waitForFunction(()=>state.speakers[0].setup.phase==='cancelled');
  assert.equal(device.status,'active');assert.deepEqual(controlRequests,[]);assert.deepEqual(requests.map(r=>r.action),['start','confirm','start','cancel']);
  assert.deepEqual(errors,[]);await context.close();journeys++;
 }}finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
 console.log(JSON.stringify({journeys,errors:0}));
})().catch(error=>{console.error(error);process.exit(1);});
