/* Synthetic first-run UI journey. No real accounts, speakers or HA calls. */
const {chromium}=require('playwright-core');const fs=require('fs'),http=require('http'),path=require('path'),assert=require('assert');
const assets=path.join(__dirname,'../app/panel');const seed=JSON.parse(fs.readFileSync(process.argv[2]));
(async()=>{
 const server=http.createServer((req,res)=>{const file={'/':'index.html','/app.js':'app.js','/onboarding.js':'onboarding.js','/i18n.js':'i18n.js','/i18n_catalog.js':'i18n_catalog.js','/styles.css':'styles.css','/logo-mark.png':'logo-mark.png','/favicon.svg':'favicon.svg'}[req.url];if(!file){res.writeHead(404).end();return;}res.setHeader('content-type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.png')?'image/png':'text/html');res.end(fs.readFileSync(path.join(assets,file)));});
 await new Promise(r=>server.listen(0,'127.0.0.1',r));const browser=await chromium.launch({executablePath:process.env.MINI_TEST_CHROMIUM||undefined,headless:true});let journeys=0;
 try{for(const language of ['pl','en'])for(const width of [1440,390]){
  const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage(),errors=[],requests=[];let serial=0;
  const fixture=structuredClone(seed.devices);fixture.selection='all';fixture.selected_speaker=null;
  fixture.ai_backend={...fixture.ai_backend,backend:'codex',mcp_configured:false};
  fixture.codex_auth={installed:true,authenticated:false,method:null,login_allowed:true,message:'Wymagane logowanie',job:null};
  fixture.onboarding={step:'google_home',completed:false,required:true,revision:'wizard-0',updated:0,selected:[],ha_choice:'pending',google_home_confirmed:false,ai_ready:false,confirmed_speakers:[],provisioning:{paused:false,safe_for_google_home:true,active_speakers:0,setup_jobs:0,legacy_active:false,network_workers:0}};
  fixture.local_rooms={rooms:[],assignments:{},revision:'rooms-0'};
  for(const d of fixture.speakers){d.driver='managed';d.profile_ready=true;d.status='checked';d.actions={...d.actions,disconnect:false};d.setup={...d.setup,busy:false,mcp_configured:false,configuration_ready:false,phase:'needs_preparation',message:'Przygotuj własną konfigurację rozruchową tego urządzenia.',requirements:{tls:true,private_config:true,public_config:true},actions:{start:true}};}
  fixture.devices=fixture.speakers;
  await page.addInitScript(value=>localStorage.setItem('spoofoogle.ui-language',value),language);page.on('pageerror',e=>errors.push(e.message));page.on('dialog',async d=>{errors.push('Unexpected browser dialog');await d.dismiss();});
  await page.route('**/api/**',async route=>{
   const url=new URL(route.request().url()),body=route.request().method()==='POST'?route.request().postDataJSON():null;requests.push({path:url.pathname,body});let result={},status=200;
   if(url.pathname==='/api/session')result={configured:true,authenticated:true};
   else if(url.pathname==='/api/state')result=fixture;
   else if(url.pathname==='/api/onboarding'){
    const w=fixture.onboarding;if(body.expected_revision!==w.revision){status=400;result={error:'Stale wizard revision'};}
    else{if(body.action==='goto'){assert(!w.completed);assert(['google_home','ai','discovery','ha','speakers','finish'].indexOf(body.target_step)<['google_home','ai','discovery','ha','speakers','finish'].indexOf(w.step));w.step=body.target_step;}else if(body.action==='pause')w.provisioning.paused=true;else if(body.action==='next'){
      const stages=['google_home','ai','discovery','ha','speakers','finish'];
      if(w.step==='google_home'){w.google_home_confirmed=true;w.provisioning.paused=false;}
      if(w.step==='discovery')w.selected=body.selected;
      if(w.step==='ha')w.ha_choice=body.ha_choice;
      w.step=stages[stages.indexOf(w.step)+1];
     }else if(body.action==='finish'){w.completed=true;w.required=false;}
     w.revision='wizard-'+(++serial);w.updated=Date.now()+serial;result={onboarding:w};}
   }else if(url.pathname==='/api/discover'){
    fixture.last_scan=Date.now()/1000;for(const d of fixture.speakers)d.discovered_at=fixture.last_scan;
    result={found:fixture.speakers.length};
   }else if(url.pathname==='/api/local-rooms'){
    const r=fixture.local_rooms;assert.equal(body.expected_revision,r.revision);
    if(body.action==='create')r.rooms.push({id:'local-room-'+(r.rooms.length+1),name:body.name});
    if(body.action==='speaker_name')fixture.speakers.find(d=>d.speaker_id===body.speaker_id).name=body.name;
    if(body.action==='assign'){const d=fixture.speakers.find(d=>d.speaker_id===body.speaker_id);r.assignments[d.discovery_id]=body.room_id;d.room=r.rooms.find(x=>x.id===body.room_id)?.name||'';}
    r.revision='rooms-'+(++serial);result={local_rooms:r};
   }else if(url.pathname==='/api/speakers/setup'){
    const d=fixture.speakers.find(d=>d.speaker_id===body.speaker_id);
    if(body.action==='start'){assert.equal(body.standalone,true);d.setup={...d.setup,id:'synthetic-setup-'+d.speaker_id,busy:true,phase:'awaiting_confirmation',actions:{confirm:true}};}
    if(body.action==='confirm'){d.setup={...d.setup,busy:false,phase:'ready',configuration_ready:true,actions:{start:true}};d.status='active';d.actions.disconnect=true;fixture.onboarding.confirmed_speakers.push(d.speaker_id);}
    result={setup:d.setup};
   }else if(url.pathname==='/api/speakers/remove'){
    const d=fixture.speakers.find(d=>d.speaker_id===body.speaker_id);assert.equal(d.discovery_id,body.expected_id);fixture.speakers=fixture.speakers.filter(x=>x!==d);fixture.devices=fixture.speakers;result={removed:true,message:'Profil usunięty ze Spoofoogle. Prywatne archiwum zostało zachowane.'};
   }else if(url.pathname==='/api/codex/auth')result={codex_auth:fixture.codex_auth};
   else if(url.pathname.includes('models'))result={models:[]};
   else if(url.pathname==='/api/areas')result={areas:[]};
   await route.fulfill({status,contentType:'application/json',body:JSON.stringify(result)});
  });
  await page.goto('http://127.0.0.1:'+server.address().port+(width===390?'#devices':'#ai'));await page.locator('#app').waitFor({state:'visible'});
  await page.waitForFunction(()=>state?.onboarding?.provisioning?.paused===true);
  if(width===1440){const difference=await page.locator('.topbar .ui-language-label').evaluate(label=>{const a=label.querySelector('span').getBoundingClientRect(),b=label.querySelector('select').getBoundingClientRect();return Math.abs((a.top+a.bottom-b.top-b.bottom)/2);});assert(difference<=1,'language label and selector are vertically centered');}

  assert.equal(new URL(page.url()).hash,'#setup');assert.equal(await page.locator('#speaker-scope').count(),0,'global speaker selector is hidden in installation setup');assert(await page.locator('[data-wizard-action="next"]').isDisabled());
  await page.locator('[data-wizard-google-confirmed]').check();await page.locator('[data-wizard-action="next"]').click();
  await page.waitForFunction(()=>state.onboarding.step==='ai');assert(await page.locator('[data-wizard-action="next"]').isDisabled());
  assert.equal(await page.locator('#ha-mcp-form').count(),0,'AI setup does not require the HA form');
  fixture.codex_auth.authenticated=true;fixture.codex_auth.method='chatgpt';fixture.onboarding.ai_ready=true;await page.evaluate(()=>refresh());
  await page.locator('[data-wizard-action="next"]').click();await page.waitForFunction(()=>state.onboarding.step==='discovery'&&state.last_scan>1000);
  await page.waitForFunction(()=>document.querySelectorAll('[data-wizard-select]:checked').length===state.speakers.length);
  const selects=page.locator('[data-wizard-select]');assert.equal(await selects.count(),2);
  await selects.nth(1).uncheck();await selects.nth(0).uncheck();assert(await page.locator('[data-wizard-action="next"]').isDisabled(),'deselect all is preserved');
  await selects.nth(0).check();await selects.nth(1).check();await page.locator('[data-wizard-action="next"]').click();await page.waitForFunction(()=>state.onboarding.step==='ha');
  assert(await page.locator('[data-wizard-target=speakers]').isDisabled());
  await page.locator('[data-wizard-target=ai]').click();await page.waitForFunction(()=>state.onboarding.step==='ai');
  await page.locator('[data-wizard-action=next]').click();await page.waitForFunction(()=>state.onboarding.step==='discovery');
  await page.waitForFunction(()=>document.querySelectorAll('[data-wizard-select]:checked').length===state.speakers.length);
  await page.locator('[data-wizard-action=next]').click();await page.waitForFunction(()=>state.onboarding.step==='ha');
  await page.locator('[name="wizard-ha-choice"][value="connect"]').check();assert(await page.locator('#ha-mcp-form').isVisible());
  await page.locator('[name="wizard-ha-choice"][value="skip"]').check();assert.equal(await page.locator('#ha-mcp-form').count(),0);
  await page.locator('#local-room-name').fill('Synthetic local study');await page.locator('#local-room-create button').click();await page.waitForFunction(()=>state.local_rooms.rooms.length===1);
  const first=fixture.speakers[0],second=fixture.speakers[1];const originalId=first.discovery_id;
  await page.locator('#local-name-'+first.speaker_id+' input').fill('Synthetic renamed speaker');await page.locator('#local-name-'+first.speaker_id+' button').click();await page.waitForFunction(()=>state.speakers[0].name==='Synthetic renamed speaker');assert.equal(first.discovery_id,originalId);
  await page.locator('#local-assign-'+first.speaker_id+' select').selectOption('local-room-1');await page.locator('#local-assign-'+first.speaker_id+' button').click();await page.waitForFunction(()=>state.speakers[0].room==='Synthetic local study');
  await page.reload();await page.waitForFunction(()=>state?.onboarding?.step==='ha');assert.equal(new URL(page.url()).hash,'#setup','unfinished setup resumes its saved step');
  await page.locator('[data-wizard-action="next"]').click();await page.waitForFunction(()=>state.onboarding.step==='speakers'&&document.querySelector('[data-setup-action="start"]'));assert(await page.locator('[data-wizard-action="next"]').isDisabled());
  for(const d of fixture.speakers){await page.locator('[data-setup-action="start"][data-setup-speaker="'+d.speaker_id+'"]').click();await page.locator('[data-setup-action="confirm"][data-setup-speaker="'+d.speaker_id+'"]').waitFor();await page.locator('[data-setup-action="confirm"][data-setup-speaker="'+d.speaker_id+'"]').click();await page.waitForFunction(key=>state.onboarding.confirmed_speakers.includes(key),d.speaker_id);}
  await page.locator('[data-wizard-action="next"]').click();await page.waitForFunction(()=>state.onboarding.step==='finish');await page.locator('[data-wizard-action="finish"]').click();await page.waitForFunction(()=>state.onboarding.completed&&location.hash==='#overview');
  assert(!requests.some(r=>r.path==='/api/mcp/check'),'HA can be skipped');
  await page.locator('.header-actions [data-page=setup]').click();await page.locator('.wizard-completion-actions').waitFor();
  assert.equal(await page.locator('[data-wizard-target]:disabled').count(),6,'completed wizard cannot navigate until restarted');
  const gap=await page.locator('.wizard-completion-actions').evaluate(el=>{const [a,b]=[...el.children].map(node=>node.getBoundingClientRect());return Math.abs(a.top-b.top)<2?b.left-a.right:b.top-a.bottom;});assert(gap>=10,'completion buttons have a visible gap');

  await page.goto('http://127.0.0.1:'+server.address().port+'#devices');await page.waitForFunction(()=>state?.onboarding?.completed===true);assert.equal(new URL(page.url()).hash,'#devices','completed setup does not reopen');assert.equal(await page.locator('#speaker-scope').count(),0,'speaker cards have their own actions and do not need a global selector');
  first.status='checked';first.actions.disconnect=false;await page.evaluate(()=>refresh());await page.locator('nav [data-page="devices"]').click();await page.locator('[data-remove-speaker="'+first.speaker_id+'"]').click();
  assert(await page.locator('#detail-content').innerText().then(s=>s.includes(first.name)));assert(!requests.some(r=>r.path==='/api/speakers/remove'));
  await page.locator('#remove-speaker-form button').click();await page.waitForFunction(()=>state.speakers.length===1);assert.equal(fixture.speakers[0].speaker_id,second.speaker_id);assert.equal(fixture.speakers[0].status,'active');
  assert.deepEqual(errors,[]);assert(!(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2)),'no horizontal overflow');journeys++;await context.close();
 }}finally{await browser.close();await new Promise(r=>server.close(r));}
 console.log(JSON.stringify({journeys,languages:['pl','en'],viewports:[1440,390],errors:0}));
})().catch(error=>{console.error(error);process.exit(1);});
