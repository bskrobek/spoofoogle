/* Synthetic room selection: HA-first, empty-HA fallback and explicit local choice. */
const {chromium}=require('playwright-core');
const fs=require('fs'),http=require('http'),path=require('path'),assert=require('node:assert/strict');
const root=path.join(__dirname,'../app/panel'),fixtures=JSON.parse(fs.readFileSync(process.argv[2]));
(async()=>{
 const server=http.createServer((req,res)=>{const name=req.url==='/'?'index.html':req.url.slice(1),allowed=new Set(['index.html','app.js','onboarding.js','i18n.js','i18n_catalog.js','styles.css','logo-mark.png','favicon.svg']);const file=path.join(root,name);if(!allowed.has(name)||!fs.existsSync(file)){res.writeHead(404).end();return;}res.setHeader('content-type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.png')?'image/png':'text/html');res.end(fs.readFileSync(file));});
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.MINI_TEST_CHROMIUM||undefined,headless:true});let journeys=0;
 try{for(const language of ['pl','en'])for(const width of [1440,390]){
  const state=structuredClone(fixtures.devices);state.onboarding={...state.onboarding,completed:true,required:false,step:'finish'};
  state.speakers=state.speakers.filter(x=>x.driver==='managed');state.devices=state.speakers;
  state.ai_backend={...state.ai_backend,mcp_configured:false};
  state.local_rooms={rooms:[],assignments:{},revision:'synthetic-before',ha_mapping:{busy:false}};
  let areas=[];const device=state.speakers[0],requests=[],errors=[];
  const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage();
  await page.addInitScript(language=>localStorage.setItem('spoofoogle.ui-language',language),language);
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/api/**',async route=>{
   const endpoint=new URL(route.request().url()).pathname;let result={};
   if(endpoint==='/api/session')result={configured:true,authenticated:true};
   else if(endpoint==='/api/state')result=state;
   else if(endpoint==='/api/areas')result={areas,devices:[]};
   else if(endpoint==='/api/local-rooms'){
    const data=route.request().postDataJSON();requests.push(data);
    assert.equal(data.action,'assign_ha');assert.equal(data.speaker_id,device.speaker_id);assert.equal(data.ha_area_id,'synthetic-ha-area');
    const room={id:'synthetic-linked-room',name:'HA study',ha_name:'HA study',ha_area_id:'synthetic-ha-area',ha_managed:true};
    state.local_rooms.rooms=[room];state.local_rooms.revision='synthetic-queued';
    state.local_rooms.ha_mapping={id:'synthetic-job',room_id:room.id,room_name:room.name,ha_area_id:room.ha_area_id,ha_name:room.ha_name,phase:'queued',busy:true,total:1,completed:0,message:'Mapowanie HA oczekuje na zastosowanie.'};
    result={local_rooms:state.local_rooms};
   }
   await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
  });
  const url='http://127.0.0.1:'+server.address().port+'/#speech';
  await page.goto(url);await page.locator('[data-settings-section=rooms]').click();await page.locator('#local-room-panel').waitFor();
  assert(await page.locator('#local-rooms-options').evaluate(e=>e.open));
  assert.equal(await page.locator('[data-local-action=assign]').count(),state.speakers.length);
  if(width>850){const tops=await page.locator('.local-room-assignment select').evaluateAll(nodes=>nodes.map(e=>e.getBoundingClientRect().top));assert(Math.abs(tops[0]-tops[1])<2,'sibling room selectors must align');}
  state.ai_backend.mcp_configured=true;await page.evaluate(()=>refresh({background:true}));
  await page.waitForFunction(()=>areaState!==null&&!areasLoading);
  assert(await page.locator('#local-rooms-options').evaluate(e=>e.open),'empty HA list retains local rooms');
  areas=[{id:'synthetic-ha-area',name:'HA study',aliases:[]}];await page.locator('[data-room-areas-refresh]').click();
  await page.waitForFunction(()=>document.querySelector('[data-local-action=assign_ha]')!==null);
  assert.equal(await page.locator('[data-local-action=assign]').count(),0,'HA speakers have no duplicate local selectors');
  assert.equal(await page.locator('#local-rooms-options').evaluate(e=>e.open),false);
  await page.locator('[data-use-local-room]').first().click();
  assert.equal(await page.locator('[data-local-action=assign]').count(),1,'only explicitly selected speaker gets a local selector');
  assert(await page.locator('#local-rooms-options').evaluate(e=>e.open));
  await page.locator('#local-rooms-options>summary').click();await page.evaluate(()=>refresh({background:true}));
  assert.equal(await page.locator('#local-rooms-options').evaluate(e=>e.open),false,'background polling must preserve manual collapse');
  await page.reload();await page.locator('[data-settings-section=rooms]').click();
  const form=page.locator('#ha-assign-'+device.speaker_id);await form.locator('select').selectOption('synthetic-ha-area');await form.locator('button').click();
  await page.locator('.room-ha-sync').waitFor();assert.equal(requests.length,1);
  assert.deepEqual(state.local_rooms.assignments,{},'queueing must not claim confirmed assignment');
  assert(await form.locator('select').isDisabled());
  state.local_rooms.assignments[device.discovery_id]='synthetic-linked-room';state.local_rooms.revision='synthetic-confirmed';
  state.local_rooms.ha_mapping={...state.local_rooms.ha_mapping,phase:'complete',busy:false,completed:1,applied:true,message:'Mapowanie HA zostało zastosowane do przypisanych głośników.'};
  device.ha_room='HA study';device.ha_area_id='synthetic-ha-area';device.standalone=false;
  await page.evaluate(()=>refresh({background:true}));
  assert.equal(await form.locator('select').inputValue(),'synthetic-ha-area');assert.equal(await page.locator('[data-local-action=assign]').count(),0);
  assert.deepEqual(errors,[]);await context.close();journeys++;
 }}finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
 console.log(JSON.stringify({journeys,errors:0}));
})().catch(error=>{console.error(error);process.exit(1);});
