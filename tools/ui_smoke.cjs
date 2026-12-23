const {chromium}=require('playwright-core');
const fs=require('fs'),http=require('http'),path=require('path'),assert=require('assert');
const base=path.join(__dirname,'../app/panel');
const fixtures=JSON.parse(fs.readFileSync(process.argv[2]||path.join(__dirname,'../runtime/ui-test-fixtures.json')));
const catalog=JSON.parse(fs.readFileSync(path.join(__dirname,'../app/piper_catalog.json')));
// Ordinary dashboard tests start after setup; onboarding has its own journey.
for(const fixture of Object.values(fixtures))fixture.onboarding={...fixture.onboarding,step:'finish',required:false,completed:true};
for(const fixture of Object.values(fixtures)){fixture.voice_catalog.languages={pl:'Polski',en:'English',de:'Deutsch',fr:'Français',es:'Español',it:'Italiano',nl:'Nederlands',tr:'Türkçe'};fixture.voice_catalog.voices=catalog.voices.map(v=>({...v,installed:v.language==='pl'}));fixture.voice_catalog.whisper_models=['tiny','base','small','medium'].map(id=>({id,installed:id==='base'}));fixture.voice_catalog.whisper_download={status:'idle'};}
fixtures.devices.local_rooms={...fixtures.devices.local_rooms,rooms:[{id:'synthetic-room-a',name:'Sample room A',ha_area_id:null},{id:'synthetic-room-b',name:'Sample room B',ha_area_id:null}],assignments:{}};
for(const item of [...fixtures.devices.speakers,...fixtures.devices.devices]){
 item.firmware={cast_version:'3.78.synthetic',build_number:'123456',status:'ok'};
 item.status_label='Oczekuje na połączenie głosowe';
 item.health={...item.health,state:'waiting_voice',issues:[{code:'voice_connection_missing',message:'Brak bieżącego połączenia głosowego z głośnikiem.',action:'diagnostics'}]};
}
(async()=>{
 const server=http.createServer((req,res)=>{const file={'/':'index.html','/app.js':'app.js','/onboarding.js':'onboarding.js','/i18n.js':'i18n.js','/i18n_catalog.js':'i18n_catalog.js','/styles.css':'styles.css','/favicon.svg':'favicon.svg','/logo-mark.png':'logo-mark.png'}[req.url];if(!file){res.writeHead(404).end();return;}res.setHeader('content-type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.svg')?'image/svg+xml':file.endsWith('.png')?'image/png':'text/html');res.end(fs.readFileSync(path.join(base,file)));});
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.MINI_TEST_CHROMIUM||undefined,headless:true});
 const results=[];
 try{
  for(const uiLanguage of ['pl','en'])for(const viewport of [{width:1440,height:1000},{width:390,height:844}])for(const mode of ['empty','devices','blocked-storage','stale-selection']){
   const context=await browser.newContext({viewport,colorScheme:'light'});const page=await context.newPage();const errors=[];const routes=[];let mcpOverride=null;const mcpRequests=[];
   await page.addInitScript(language=>{try{localStorage.setItem('spoofoogle.ui-language',language);localStorage.setItem('spoofoogle.theme','light');}catch{}},uiLanguage);
   page.on('pageerror',error=>errors.push(error.message));page.on('dialog',async dialog=>{errors.push('Unexpected dialog: '+dialog.message());await dialog.dismiss();});
   if(mode==='blocked-storage')await page.addInitScript(()=>{Object.defineProperty(window,'localStorage',{get(){throw new DOMException('Blocked','SecurityError');}});});
   if(mode==='stale-selection')await page.addInitScript(()=>localStorage.setItem('mini.speaker','deleted-speaker'));
   await page.route('**/api/**',async route=>{const url=new URL(route.request().url());routes.push(url.pathname);let data={};let status=200;
    if(url.pathname==='/api/session')data={configured:true,authenticated:true};
    else if(url.pathname==='/api/state'){
     if(url.searchParams.get('speaker')==='deleted-speaker'){status=400;data={error:'Nieznany głośnik.'};}
     else {data=fixtures[mode==='devices'?'devices':'empty'];if(mcpOverride)data={...data,ai_backend:mcpOverride};}
    }else if(url.pathname==='/api/mcp'){mcpRequests.push(route.request().postDataJSON());mcpOverride={...fixtures[mode==='devices'?'devices':'empty'].ai_backend,mcp_configured:true,revision:'synthetic-mcp-revision'};data={ai_backend:mcpOverride};}
    else if(url.pathname==='/api/mcp/check')data={mcp:{ok:true,message:'Połączenie z Home Assistant potwierdzone. Możesz pobrać pokoje i przygotować głośnik.'}};
    else if(url.pathname==='/api/areas')data={areas:[],devices:[]};
    else if(url.pathname==='/api/logout')data={ok:true};
    else if(url.pathname.includes('models'))data={models:[]};
    else data={codex_auth:{state:'signed_out'}};
    await route.fulfill({status,contentType:'application/json',body:JSON.stringify(data)});
   });
   await page.goto('http://127.0.0.1:'+server.address().port);await page.locator('#app').waitFor({state:'visible'});await page.locator('#speaker-scope').waitFor({timeout:5000}).catch(async error=>{console.error(JSON.stringify({mode,uiLanguage,errors,toast:await page.locator('#toast').innerText(),main:await page.locator('#main').innerHTML()}));throw error;});
   await page.locator('.sidebar-logo').evaluate(image=>image.decode());
   assert.equal(await page.locator('.sidebar [data-page=setup]').count(),0);assert.equal(await page.locator('.header-actions [data-page=setup]').count(),1);
   assert(await page.locator('.sidebar-logo').evaluate(image=>image.naturalWidth>0),'sidebar logo loaded');
   for(const name of ['overview','devices','ai','timers','diagnostics','speech','settings','updates']){
    await page.locator('nav [data-page="'+name+'"]').click();await page.waitForTimeout(70);
    assert((await page.locator('#main').innerText()).length>20,name+' empty');
    const stableBackground=await page.evaluate(async()=>{
     const heading=document.querySelector('#main h1'),text=heading.firstChild,selection=getSelection(),range=document.createRange(),form=document.querySelector('#main form');range.selectNodeContents(text);selection.removeAllRanges();selection.addRange(range);const selected=selection.toString();
     await refresh({background:true});await refresh({background:true});
     const result={heading:heading===document.querySelector('#main h1'),form:!form||form===document.getElementById(form.id),selection:selection.toString()===selected};selection.removeAllRanges();return result;
    });
    assert.deepEqual(stableBackground,{heading:true,form:true,selection:true},name+' background polling preserves DOM and text selection');

    const layout=await page.evaluate(()=>{
     const children=[...document.querySelector('#main').children].filter(e=>e.getBoundingClientRect().height>0);
     return {gaps:children.slice(1).map((e,i)=>e.getBoundingClientRect().top-children[i].getBoundingClientRect().bottom),overflow:document.documentElement.scrollWidth>innerWidth+2};
    });
    assert(layout.gaps.every(gap=>gap>=17),name+' sections have consistent visible spacing: '+JSON.stringify(layout.gaps));
    assert(!layout.overflow,name+' must fit the viewport');
    if(name==='ai'||name==='settings'||name==='speech'){
     const labels=await page.locator('.settings-scope-label').allTextContents();
     assert(labels.some(label=>label.includes(uiLanguage==='pl'&&mode!=='blocked-storage'?'Wspólne dla całej instalacji':'Shared across the installation')),name+' identifies global configuration');
     assert(labels.some(label=>label.includes(uiLanguage==='pl'&&mode!=='blocked-storage'?'Wspólne ustawienia głośników':'Shared speaker settings')),name+' identifies editable speaker defaults');
    }
    if(process.env.MINI_LAYOUT_SCREENSHOT_DIR&&mode==='devices'&&['ai','settings','speech','devices','overview'].includes(name)){
     fs.mkdirSync(process.env.MINI_LAYOUT_SCREENSHOT_DIR,{recursive:true});await page.screenshot({path:path.join(process.env.MINI_LAYOUT_SCREENSHOT_DIR,uiLanguage+'-'+viewport.width+'-'+name+'.png'),fullPage:true});
    }

    assert.equal(await page.locator('#speaker-scope').count(),['devices','updates'].includes(name)?0:1,'speaker selector is shown only where the scope is meaningful');
    if(name==='ai'||name==='settings')assert(await page.evaluate(()=>{const global=document.querySelector('#ai-backend-form')||document.querySelector('#environment-form'),scope=document.querySelector('.speaker-scope');return !global||!!(global.compareDocumentPosition(scope)&Node.DOCUMENT_POSITION_FOLLOWING);}),'global configuration precedes speaker selection');
    if(name==='settings')assert(!(await page.locator('#main').innerText()).includes(uiLanguage==='pl'?'Co dalej?':"What's next?"),'removed next-steps card stays absent');

    assert.equal(await page.locator('html').getAttribute('lang'),mode==='blocked-storage'?'en':uiLanguage);
    if(mode!=='blocked-storage')assert.equal((await page.locator('nav [data-page=\"devices\"]').innerText()).trim().replace(/\d+$/, '').trim(),uiLanguage==='en'?'Speakers':'Głośniki');
    assert.equal(await page.locator('#main img[src="x"]').count(),0,'XSS escaped');
    if(name==='overview'&&mode==='devices'){
     const prior=fixtures.devices.stats.processing_average;fixtures.devices.stats.processing_average=9.87;
     try{await page.evaluate(()=>refresh({background:true}));assert(/9[,.]87/.test(await page.locator('.stat-card').nth(1).innerText()),'new measurements appear without rebuilding the page');}
     finally{fixtures.devices.stats.processing_average=prior;await page.evaluate(()=>refresh({background:true}));}
    }
    if(name==='overview'){
     const pipeline=await page.evaluate(()=>{
      const previous=state;state=structuredClone(state);
      try{
       state.settings.speech={...state.settings.speech,whisper_model:'medium',whisper_language:'de',whisper_beam_size:5,piper_voice:'de_DE-thorsten-medium',speech_language:'de',piper_speed:1.15};
       state.settings.model='synthetic-configured-model';state.settings.local_first=false;
       state.selected_speaker={model:'Google Nest Mini',room:'Synthetic room'};
       const configured=document.createElement('div');configured.innerHTML=overview();
       state.settings.speech={};delete state.settings.model;delete state.settings.local_first;state.selected_speaker=null;
       const missing=document.createElement('div');missing.innerHTML=overview();
       return {configured:configured.querySelector('.pipeline-card').textContent,missing:missing.querySelector('.pipeline-card').textContent};
      }finally{state=previous;}
     });
     for(const value of ['Whisper · medium','synthetic-configured-model','Piper · de_DE-thorsten-medium','beam 5','Synthetic room'])assert(pipeline.configured.includes(value),'overview uses configured '+value);
     assert(/1[,.]15×/.test(pipeline.configured),'overview uses configured speed');
     for(const value of ['Whisper · base','pl_PL-gosia-medium','INT8'])assert(!pipeline.missing.includes(value),'overview must not invent '+value);
     assert(pipeline.missing.includes(mode==='blocked-storage'||uiLanguage==='en'?'No data':'Brak danych'));
     assert(pipeline.missing.includes(mode==='blocked-storage'||uiLanguage==='en'?'Shared defaults':'Wspólne wartości domyślne'));
    }
    if(name==='ai'){
     assert.equal(await page.locator('[data-settings-section]').count(),3);
     await page.locator('[data-settings-section=responses]').click();assert(await page.locator('#agent-form').isVisible());assert(!await page.locator('#ha-mcp-form').isVisible());
     await page.locator('[data-settings-section=context]').click();assert(await page.locator('#house-context-form').isVisible());assert(!await page.locator('#agent-form').isVisible());
     await page.locator('[data-settings-section=connections]').click();assert(await page.locator('#ai-backend-form').isVisible());assert(!await page.locator('#speaker-scope').isVisible());
     const statuses=await page.evaluate(()=>{const backend=state.ai_backend,auth=state.codex_auth,picker=document.querySelector('#ai-provider'),chosen=picker.value;try{picker.value='codex';state.ai_backend={backend:'codex'};state.codex_auth={installed:true,authenticated:true,method:'chatgpt'};const yes=aiBackendStatus();state.codex_auth.authenticated=false;const no=aiBackendStatus();picker.value='openai';state.ai_backend={backend:'openai',api_key_configured:true,connection_check:{ok:false}};const keyOnly=aiBackendStatus();state.ai_backend.connection_check.ok=true;return {yes,no,keyOnly,api:aiBackendStatus()};}finally{state.ai_backend=backend;state.codex_auth=auth;picker.value=chosen;}});
     assert(statuses.yes.includes('is-connected'));assert(statuses.api.includes('is-connected'));assert(!statuses.no.includes('is-connected'));assert(!statuses.keyOnly.includes('is-connected'),'saved key alone does not mean connected');
    }
    if(name==='speech'){
     await page.locator('[data-settings-section=commands]').click();assert(await page.locator('#voice-commands-form').isVisible());
     await page.locator('[data-settings-section=rooms]').click();assert(await page.locator('.rooms-section').isVisible());assert(await page.locator('#local-room-panel').isVisible());assert(!await page.locator('#speaker-scope').isVisible());
     const contained=await page.locator('#local-room-panel').evaluate(panel=>[...panel.querySelectorAll('.local-room-item,.local-speaker-identity')].every(card=>[...card.querySelectorAll('input,select,button')].every(control=>control.getBoundingClientRect().right<=card.getBoundingClientRect().right+1)));
     assert(contained,'room and speaker controls stay inside their cards');

     if(process.env.MINI_LAYOUT_SCREENSHOT_DIR&&mode==='devices'){await page.screenshot({path:path.join(process.env.MINI_LAYOUT_SCREENSHOT_DIR,uiLanguage+'-'+viewport.width+'-rooms.png'),fullPage:true});}

     await page.locator('[data-settings-section=voice]').click();assert(await page.locator('#whisper-form').isVisible());assert(!await page.locator('#whisper-prompt').isVisible(),'recognition hints are advanced');assert(!await page.locator('#local-room-panel').isVisible(),'room management stays in Rooms');
     const draft=await page.evaluate(async()=>{const form=document.querySelector('#piper-form'),speed=form.querySelector('#piper-speed'),before=speed.value;form.dataset.revision='unsaved-original-version';speed.value='1.15';dirtyForms.add(form.id);dirty=true;await refresh({background:true});const result={same:form===document.querySelector('#piper-form'),value:speed.value,revision:form.dataset.revision};speed.value=before;dirtyForms.clear();dirty=false;await refresh();return result;});
     assert.deepEqual(draft,{same:true,value:'1.15',revision:'unsaved-original-version'},'live updates preserve unsaved fields and their conflict-check revision');

    }
    if(name==='ai'&&mode==='devices'){
     await page.locator('.mcp-url-help summary').click();
     assert.equal(await page.locator('.mcp-url-help a[href*="github.com/homeassistant-ai/ha-mcp"]').count(),2);
     assert((await page.locator('.mcp-url-help').innerText()).includes('9584'));assert((await page.locator('.mcp-url-help').innerText()).includes('9583'));
     await page.evaluate(()=>refresh({background:true}));assert(await page.locator('.mcp-url-help').evaluate(el=>el.open),'background updates preserve expanded connection help');

     assert.equal(await page.locator('#ha-mcp-form').count(),1,'MCP has an independent form');
     assert(await page.locator('#ha-mcp-url').isVisible(),'MCP settings visible with Codex');
     const stable=await page.evaluate(async()=>{
      const form=document.querySelector('#ha-mcp-form'),input=document.querySelector('#ha-mcp-url');input.focus();
      const text=form.querySelector('p').firstChild,selection=window.getSelection(),range=document.createRange();range.selectNodeContents(text);selection.removeAllRanges();selection.addRange(range);
      const selected=selection.toString();await refresh({background:true});await refresh({background:true});
      const result={sameForm:form===document.querySelector('#ha-mcp-form'),sameInput:input===document.activeElement,sameSelection:selected.length>0&&selection.toString()===selected};selection.removeAllRanges();return result;
     });
     assert.deepEqual(stable,{sameForm:true,sameInput:true,sameSelection:true},'background polling preserves AI forms, focus and selected text');

     await page.locator('#ha-mcp-url').fill('http://127.0.0.1:9583');
     await page.locator('#ha-mcp-token').fill('synthetic-browser-mcp-token');
     await page.locator('#ha-mcp-form button[type="submit"]').click();
     await page.waitForFunction(()=>state.ai_backend?.revision==='synthetic-mcp-revision');
     await page.locator('[data-mcp-check]').waitFor();
     assert.equal(mcpRequests.length,1);assert.equal(mcpRequests[0].expected_revision,fixtures.devices.ai_backend.revision,'MCP form uses AI revision, not speaker settings revision');assert.equal(mcpRequests[0].token,'synthetic-browser-mcp-token');
     assert.equal(await page.locator('#ha-mcp-token').inputValue(),'','MCP token cleared after save');
     await page.locator('[data-mcp-check]').click();
     await page.waitForFunction(()=>document.querySelector('#ha-mcp-feedback')?.textContent.length>0);
     assert((await page.locator('#ha-mcp-feedback').innerText()).includes(uiLanguage==='en'?'verified':'potwierdzone'));
     const rooms=await page.evaluate(()=>{const original=state.ai_backend;state.ai_backend={...original,mcp_configured:false};try{return areaForms();}finally{state.ai_backend=original;}});
     assert(rooms.includes('href="#ai"'),'missing MCP rooms guidance links to connection settings');
     assert(!rooms.includes('ha-area-create'),'HA room creation requires a connection');
    }
    if(name==='timers'){const text=await page.locator('#main').innerText();assert(text.includes(mode==='blocked-storage'||uiLanguage==='en'?'Timer sound':'Dźwięk timera'));assert(!text.includes('Dzwonek na Mini'));assert(!text.includes('automatyczne wznowienie muzyki'));}
    if(name==='devices'&&mode==='devices'){
     assert.equal(await page.locator('.device-card .speaker-firmware').count(),2);
     assert((await page.locator('.device-card .speaker-firmware').first().innerText()).includes('3.78.synthetic'));
     await page.locator('[data-speaker-details]').first().click();assert((await page.locator('#detail-content .speaker-firmware').innerText()).includes('123456'));await page.locator('#close-dialog').click();

     const controls=await page.locator('.speaker-control-actions').evaluateAll(rows=>rows.every(row=>getComputedStyle(row).gridTemplateColumns.split(' ').length===2));assert(controls,'speaker actions use two columns');
     assert(await page.locator('.speaker-drawing').evaluateAll(nodes=>nodes.every(node=>getComputedStyle(node,'::after').content==='""')),'speaker drawing uses dots without corrupted text');

     const mcp=await page.evaluate(()=>{
      const original=state.speakers.find(s=>s.driver==='managed');
      const render=configured=>{const node=document.createElement('div');node.innerHTML=speakerSetupCard({...original,status:'checked',setup:{...original.setup,busy:false,mcp_configured:configured}});return {text:node.textContent,alert:node.querySelector('[role="alert"]')?.textContent,disabled:node.querySelector('[data-setup-action="start"]').disabled,link:node.querySelector('[role="alert"] a')?.getAttribute('href')};};
      const missing=render(false),configured=render(true);setupStandaloneChoices.set(original.speaker_id,false);const requiresHA=render(false);setupStandaloneChoices.delete(original.speaker_id);return {missing,configured,requiresHA};
     });
     assert.equal(mcp.missing.disabled,false,'explicit standalone mode permits preparation without MCP');
     assert(mcp.requiresHA.alert.includes(uiLanguage==='en'?'Home Assistant is not connected':'Home Assistant nie jest połączony'));
     assert(mcp.requiresHA.alert.includes(uiLanguage==='en'?'AI tab':'zakładce AI'),'MCP guidance identifies configuration location');
     assert.equal(mcp.missing.alert,undefined,'standalone setup hides unrelated HA instructions');
     assert.equal(mcp.requiresHA.disabled,true,'HA mode requires a configured MCP connection');
     assert.equal(mcp.requiresHA.link,'#ai');
     assert.equal(mcp.configured.alert,undefined,'configured MCP hides missing-configuration guidance');
     assert.equal(mcp.configured.disabled,false,'configured MCP permits preparation');

     for(const summary of await page.locator('.setup-details > summary').all())await summary.click();
     const text=await page.locator('#main').innerText();
     assert(text.includes(uiLanguage==='en'?'Waiting for voice connection':'Oczekuje na połączenie głosowe'));
     assert(text.includes(uiLanguage==='en'?'No current voice connection to the speaker.':'Brak bieżącego połączenia głosowego z głośnikiem.'));
     if(uiLanguage==='en'){assert(!text.includes('Oczekuje na połączenie'));assert(!text.includes('Brak bieżącego'));}
    }
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2);
    assert(!overflow,'horizontal overflow '+name+' '+viewport.width+' '+mode);
   }
   const scopeStatus=await page.evaluate(()=>{
    const prior=selectedSpeaker,speaker=state.selected_speaker;selectedSpeaker='synthetic-selected';state.selected_speaker={status_label:'Oczekuje na połączenie głosowe'};
    try{const div=document.createElement('div');div.innerHTML=scopePicker();return div.querySelector('p').textContent;}
    finally{selectedSpeaker=prior;state.selected_speaker=speaker;}
   });
   assert(scopeStatus.includes(mode==='blocked-storage'||uiLanguage==='en'?'Waiting for voice connection':'Oczekuje na połączenie głosowe'),'selected speaker status translated');
   assert.equal(await page.locator('[data-theme-toggle]').count(),0);
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
   assert.equal(errors.length,0,JSON.stringify(errors));
   await page.locator('nav [data-page="speech"]').click();
   await page.locator('#speech-language').selectOption('de');
   assert((await page.locator('#piper-voice').inputValue()).startsWith('de_DE-'),'matching German voice');
   assert(await page.locator('#voice-save').isDisabled(),'missing voice cannot be saved');
   await page.locator('#whisper-model').selectOption('medium');
   assert(await page.locator('#whisper-save').isDisabled(),'missing Whisper cannot be saved');
   if(mode!=='blocked-storage'){
    const selector=page.locator('#app [data-ui-language]');
    const code=uiLanguage==='en'?'pl':'en';
    await selector.selectOption(code);
    assert.equal(await page.locator('html').getAttribute('lang'),code);
    assert.equal(await page.locator('#speech-language').inputValue(),'de','language switch preserves dirty speech language');
    assert((await page.locator('#piper-voice').inputValue()).startsWith('de_DE-'),'language switch preserves matching voice');
    assert.equal(await page.locator('#whisper-model').inputValue(),'medium','dirty model preserved');
   }
   results.push({language:uiLanguage,viewport:viewport.width,mode,pages:7,errors});await context.close();
  }
  for(const uiLanguage of ['pl','en'])for(const width of [1440,390]){
   const context=await browser.newContext({viewport:{width,height:900}}),page=await context.newPage();
   await page.addInitScript(language=>{if(!localStorage.getItem('spoofoogle.ui-language'))localStorage.setItem('spoofoogle.ui-language',language);},uiLanguage);
   await page.route('**/api/**',route=>route.fulfill({status:route.request().url().endsWith('/api/login')?400:200,contentType:'application/json',body:JSON.stringify(route.request().url().endsWith('/api/login')?{error:'Nieprawidłowe hasło.'}:{configured:true,authenticated:false})}));
   await page.goto('http://127.0.0.1:'+server.address().port);await page.locator('#login').waitFor({state:'visible'});
   await page.locator('.login-logo').evaluate(image=>image.decode());
   assert(await page.locator('.login-logo').evaluate(image=>image.naturalWidth>0),'login logo loaded');
   assert(!await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2),'login horizontal overflow');
   await page.locator('#password').fill('synthetic-wrong-password');await page.locator('#login-form button').click();
   await page.waitForFunction(()=>document.querySelector('#login-error').textContent.length>0);
   assert.equal(await page.locator('#login-error').innerText(),uiLanguage==='en'?'Invalid password.':'Nieprawidłowe hasło.');
   const next=uiLanguage==='en'?'pl':'en';await page.locator('#login [data-ui-language]').selectOption(next);
   assert.equal(await page.locator('#password').inputValue(),'synthetic-wrong-password');
   assert.equal(await page.locator('html').getAttribute('lang'),next);
   assert.equal(await page.locator('#login-error').innerText(),'');
   await page.reload();assert.equal(await page.locator('html').getAttribute('lang'),next,'language persisted');
   results.push({language:uiLanguage,viewport:width,mode:'login',pages:1,errors:[]});await context.close();
  }
 }finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
 fs.mkdirSync(path.join(__dirname,'../runtime'),{recursive:true});fs.writeFileSync(path.join(__dirname,'../runtime/browser-results.json'),JSON.stringify(results,null,2));console.log(JSON.stringify({scenarios:results.length,pageVisits:results.reduce((n,r)=>n+r.pages,0),errors:0}));
})().catch(error=>{console.error(error);process.exit(1);});
