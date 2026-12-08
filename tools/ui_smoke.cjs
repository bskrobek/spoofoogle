const {chromium}=require('playwright-core');
const fs=require('fs'),http=require('http'),path=require('path'),assert=require('assert');
const base=path.join(__dirname,'../app/panel');
const fixtures=JSON.parse(fs.readFileSync(process.argv[2]||path.join(__dirname,'../runtime/ui-test-fixtures.json')));
const catalog=JSON.parse(fs.readFileSync(path.join(__dirname,'../app/piper_catalog.json')));
for(const fixture of Object.values(fixtures)){fixture.voice_catalog.languages={pl:'Polski',en:'English',de:'Deutsch',fr:'Français',es:'Español',it:'Italiano',nl:'Nederlands'};fixture.voice_catalog.voices=catalog.voices.map(v=>({...v,installed:v.language==='pl'}));fixture.voice_catalog.whisper_models=['tiny','base','small','medium'].map(id=>({id,installed:id==='base'}));fixture.voice_catalog.whisper_download={status:'idle'};}
for(const item of [...fixtures.devices.speakers,...fixtures.devices.devices]){
 item.status_label='Oczekuje na połączenie głosowe';
 item.health={...item.health,state:'waiting_voice',issues:[{code:'voice_connection_missing',message:'Brak bieżącego połączenia głosowego z głośnikiem.',action:'diagnostics'}]};
}
(async()=>{
 const server=http.createServer((req,res)=>{const file={'/':'index.html','/app.js':'app.js','/i18n.js':'i18n.js','/i18n_catalog.js':'i18n_catalog.js','/styles.css':'styles.css','/favicon.svg':'favicon.svg','/logo-mark.png':'logo-mark.png'}[req.url];if(!file){res.writeHead(404).end();return;}res.setHeader('content-type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.svg')?'image/svg+xml':file.endsWith('.png')?'image/png':'text/html');res.end(fs.readFileSync(path.join(base,file)));});
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.MINI_TEST_CHROMIUM||undefined,headless:true});
 const results=[];
 try{
  for(const uiLanguage of ['pl','en'])for(const viewport of [{width:1440,height:1000},{width:390,height:844}])for(const mode of ['empty','devices','blocked-storage','stale-selection']){
   const context=await browser.newContext({viewport,colorScheme:'light'});const page=await context.newPage();const errors=[];const routes=[];
   await page.addInitScript(language=>{try{localStorage.setItem('spoofoogle.ui-language',language);localStorage.setItem('spoofoogle.theme','light');}catch{}},uiLanguage);
   page.on('pageerror',error=>errors.push(error.message));page.on('dialog',async dialog=>{errors.push('Unexpected dialog: '+dialog.message());await dialog.dismiss();});
   if(mode==='blocked-storage')await page.addInitScript(()=>{Object.defineProperty(window,'localStorage',{get(){throw new DOMException('Blocked','SecurityError');}});});
   if(mode==='stale-selection')await page.addInitScript(()=>localStorage.setItem('mini.speaker','deleted-speaker'));
   await page.route('**/api/**',async route=>{const url=new URL(route.request().url());routes.push(url.pathname);let data={};let status=200;
    if(url.pathname==='/api/session')data={configured:true,authenticated:true};
    else if(url.pathname==='/api/state'){
     if(url.searchParams.get('speaker')==='deleted-speaker'){status=400;data={error:'Nieznany głośnik.'};}
     else data=fixtures[mode==='devices'?'devices':'empty'];
    }else if(url.pathname==='/api/areas')data={areas:[],devices:[]};
    else if(url.pathname==='/api/logout')data={ok:true};
    else if(url.pathname.includes('models'))data={models:[]};
    else data={codex_auth:{state:'signed_out'}};
    await route.fulfill({status,contentType:'application/json',body:JSON.stringify(data)});
   });
   await page.goto('http://127.0.0.1:'+server.address().port);await page.locator('#app').waitFor({state:'visible'});await page.locator('#speaker-scope').waitFor({timeout:5000}).catch(async error=>{console.error(JSON.stringify({mode,uiLanguage,errors,toast:await page.locator('#toast').innerText(),main:await page.locator('#main').innerHTML()}));throw error;});
   await page.locator('.sidebar-logo').evaluate(image=>image.decode());
   assert(await page.locator('.sidebar-logo').evaluate(image=>image.naturalWidth>0),'sidebar logo loaded');
   for(const name of ['overview','devices','ai','timers','diagnostics','speech','settings']){
    await page.locator('nav [data-page="'+name+'"]').click();await page.waitForTimeout(70);
    assert((await page.locator('#main').innerText()).length>20,name+' empty');
    assert.equal(await page.locator('html').getAttribute('lang'),mode==='blocked-storage'?'en':uiLanguage);
    if(mode!=='blocked-storage')assert.equal((await page.locator('nav [data-page=\"devices\"]').innerText()).trim().replace(/\d+$/, '').trim(),uiLanguage==='en'?'Speakers':'Głośniki');
    assert.equal(await page.locator('#main img[src="x"]').count(),0,'XSS escaped');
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
    if(name==='timers'){const text=await page.locator('#main').innerText();assert(text.includes(mode==='blocked-storage'||uiLanguage==='en'?'Timer sound':'Dźwięk timera'));assert(!text.includes('Dzwonek na Mini'));assert(!text.includes('automatyczne wznowienie muzyki'));}
    if(name==='devices'&&mode==='devices'){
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
