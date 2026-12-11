/* Synthetic release checks/install requests; never downloads or updates a real host. */
const {chromium}=require('playwright-core');
const fs=require('fs'),http=require('http'),path=require('path'),assert=require('assert');
const root=path.join(__dirname,'../app/panel'),fixtures=JSON.parse(fs.readFileSync(process.argv[2]));
(async()=>{
 const server=http.createServer((req,res)=>{const file=path.join(root,req.url==='/'?'index.html':req.url.slice(1));if(!fs.existsSync(file)){res.writeHead(404).end();return;}res.setHeader('content-type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(file));});
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.MINI_TEST_CHROMIUM||undefined,headless:true});let scenarios=0;
 try{for(const language of ['pl','en'])for(const width of [1440,390]){
  const state=structuredClone(fixtures.devices);state.onboarding={...state.onboarding,completed:true,required:false,step:'finish'};
  state.updates={current_version:'0.8.0-alpha.1',configured:false,release:{},job:{},busy:false};
  const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage(),errors=[],requests=[];
  await page.addInitScript(language=>localStorage.setItem('spoofoogle.ui-language',language),language);
  page.on('pageerror',error=>errors.push(error.message));
  let confirmations=0;page.on('dialog',async dialog=>{confirmations++;await dialog.accept();});
  await page.route('**/api/**',async route=>{
   const endpoint=new URL(route.request().url()).pathname;let result={};
   if(endpoint==='/api/session')result={configured:true,authenticated:true};
   else if(endpoint==='/api/state')result=state;
   else if(endpoint==='/api/updates/check'){
    requests.push({endpoint,data:route.request().postDataJSON()});
    state.updates.release={available:true,version:'0.8.1',checked_at:Date.now()/1000,notes:'Fixture release <script>window.untrusted=true</script>',url:'https://github.com/example/project/releases/tag/v0.8.1'};
    result={updates:state.updates};
   }else if(endpoint==='/api/updates/install'){
    requests.push({endpoint,data:route.request().postDataJSON()});state.updates={...state.updates,busy:true,job:{state:'queued',version:'0.8.1'}};result={updates:state.updates};
   }
   await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
  });
  await page.goto('http://127.0.0.1:'+server.address().port+'/#settings');
  await page.locator('#environment-form').waitFor();
  assert.equal(await page.locator('.updates-card').count(),0,'updates are not embedded in settings');
  assert.equal(await page.locator('.sidebar a[data-page="settings"] + a').getAttribute('data-page'),'updates');
  await page.locator('.sidebar [data-page="updates"]').click();
  await page.locator('[data-update-check]').waitFor();
  assert.equal(await page.locator('.updates-card').count(),1);
  assert.equal(await page.locator('.speaker-scope').count(),0,'updates are installation-wide');
  assert((await page.locator('.updates-card').innerText()).includes(language==='pl'?'Aktualizacje':'Updates'));
  await page.locator('#update-prereleases').uncheck();
  await page.evaluate(()=>render({background:true}));
  assert.equal(await page.locator('#update-prereleases').isChecked(),false,'polling preserves release-channel selection');
  await page.locator('[data-update-check]').click();
  await page.locator('[data-update-install]').waitFor();
  assert(await page.locator('[data-update-install]').isDisabled(),'missing service blocks install');
  assert.equal(requests.filter(r=>r.endpoint.endsWith('/install')).length,0);
  assert.equal(await page.evaluate(()=>window.untrusted),undefined);
  await page.evaluate(()=>{state.updates.configured=true;render({background:true});});
  await page.locator('[data-update-install]').click();
  await page.waitForFunction(()=>state.updates.busy);
  assert.equal(confirmations,1);
  assert.deepEqual(requests.find(r=>r.endpoint.endsWith('/install')).data,{version:'0.8.1'});
  assert(await page.locator('[data-update-check]').isDisabled());
  assert.equal(await page.locator('.updates-card').evaluate(el=>el.scrollWidth>el.clientWidth+2),false,'update card must fit mobile');
  assert.deepEqual(errors,[]);await context.close();scenarios++;
 }}finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
 console.log(JSON.stringify({scenarios,errors:0}));
})().catch(error=>{console.error(error);process.exit(1);});
