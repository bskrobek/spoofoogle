/* Synthetic UI journey: local-only room -> explicit HA mapping -> confirmed speaker binding. */
const {chromium}=require('playwright-core');
const fs=require('fs'),http=require('http'),path=require('path'),assert=require('assert');
const root=path.join(__dirname,'../app/panel'),fixtures=JSON.parse(fs.readFileSync(process.argv[2]));
(async()=>{
 const server=http.createServer((req,res)=>{const file=path.join(root,req.url==='/'?'index.html':req.url.slice(1));if(!fs.existsSync(file)){res.writeHead(404).end();return;}res.setHeader('content-type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.png')?'image/png':'text/html');res.end(fs.readFileSync(file));});
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.MINI_TEST_CHROMIUM||undefined,headless:true});let journeys=0;
 try{for(const language of ['pl','en'])for(const width of [1440,390]){
  const state=structuredClone(fixtures.devices);state.onboarding={...state.onboarding,completed:true,required:false,step:'finish'};
  state.speakers=state.speakers.filter(x=>x.driver==='managed').slice(0,1);state.devices=state.speakers;
  state.speakers[0].standalone=true;state.ai_backend={...state.ai_backend,mcp_configured:true};
  const device=state.speakers[0],local={id:'synthetic-local-room',name:'Local study'};
  state.local_rooms={rooms:[local],assignments:{[device.discovery_id]:local.id},revision:'synthetic-before',ha_mapping:{busy:false}};
  const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage(),errors=[],requests=[];
  await page.addInitScript(language=>localStorage.setItem('spoofoogle.ui-language',language),language);
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/api/**',async route=>{
   const endpoint=new URL(route.request().url()).pathname;let result={};
   if(endpoint==='/api/session')result={configured:true,authenticated:true};
   else if(endpoint==='/api/state')result=state;
   else if(endpoint==='/api/areas')result={areas:[{id:'verified-ha-area',name:'HA study',aliases:[]}],devices:[]};
   else if(endpoint==='/api/local-rooms'){
    const data=route.request().postDataJSON();requests.push(data);
    assert.equal(data.action,'map');assert.equal(data.room_id,local.id);assert.equal(data.ha_area_id,'verified-ha-area');
    state.local_rooms.ha_mapping={id:'synthetic-job',room_id:local.id,room_name:local.name,ha_area_id:'verified-ha-area',ha_name:'HA study',phase:'queued',busy:true,total:1,completed:0,message:'Mapowanie HA oczekuje na zastosowanie.'};
    result={local_rooms:state.local_rooms};
   }
   await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
  });
  await page.goto('http://127.0.0.1:'+server.address().port+'/#ai');
  await page.waitForFunction(()=>state?.speakers?.length>0);
  await page.evaluate(()=>setupStandaloneChoices.set(state.speakers[0].speaker_id,true));
  await page.evaluate(()=>{selectedSpeaker=state.speakers[0].speaker_id;state.selected_speaker=state.speakers[0];page='settings';render();});
  assert(await page.locator('#local-first').isDisabled(),'standalone mode must not pretend local HA can be enabled directly');
  await page.locator('.sidebar [data-page=ai]').click();
  await page.locator('[data-open-local-rooms]').waitFor();await page.locator('[data-open-local-rooms]').click();
  await page.locator('#local-map-'+local.id+' select').waitFor();
  await page.locator('#local-map-'+local.id+' select').selectOption('verified-ha-area');
  await page.locator('#local-map-'+local.id+' button').click();
  await page.locator('.room-ha-sync').waitFor();
  assert.equal(requests.length,1);assert.equal(state.local_rooms.rooms[0].ha_area_id,undefined,'queueing does not pretend the mapping is confirmed');
  assert(await page.locator('#local-map-'+local.id+' select').isDisabled());
  assert((await page.locator('.room-ha-sync').innerText()).includes(language==='pl'?'oczekuje':'waiting'));
  state.local_rooms.rooms[0]={...local,ha_area_id:'verified-ha-area',ha_name:'HA study'};state.local_rooms.revision='synthetic-after';
  state.local_rooms.ha_mapping={...state.local_rooms.ha_mapping,phase:'complete',busy:false,completed:1,applied:true,message:'Mapowanie HA zostało zastosowane do przypisanych głośników.'};
  state.speakers[0].standalone=false;
  await page.evaluate(()=>refresh({background:true}));
  await page.waitForFunction(()=>state.speakers[0].standalone===false);
  assert.equal(await page.evaluate(()=>setupStandaloneChoices.has(state.speakers[0].speaker_id)),false,'old standalone drafts are cleared after confirmed HA activation');
  assert(!(await page.locator('#local-map-'+local.id+' select').isDisabled()));
  assert.equal(await page.locator('#local-map-'+local.id+' select').inputValue(),'verified-ha-area');
  assert((await page.locator('.room-ha-sync').innerText()).includes(language==='pl'?'zastosowane':'applied'));
  await page.locator('.sidebar [data-page="ai"]').click();await page.locator('#ai-provider').waitFor();
  assert.equal(await page.locator('[data-open-local-rooms]').count(),0,'shared connection no longer reports this speaker as standalone');
  assert.deepEqual(errors,[]);await context.close();journeys++;
 }}finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
 console.log(JSON.stringify({journeys,errors:0}));
})().catch(error=>{console.error(error);process.exit(1);});
