/* Instruction editing stays separate from household facts and factory source. */
const {chromium}=require('playwright-core');
const fs=require('fs'),http=require('http'),path=require('path'),assert=require('assert');
const root=path.join(__dirname,'../app/panel'),seed=JSON.parse(fs.readFileSync(process.argv[2]));
(async()=>{
 const server=http.createServer((req,res)=>{const file=path.join(root,req.url==='/'?'index.html':req.url.slice(1));if(!fs.existsSync(file)){res.writeHead(404).end();return;}res.setHeader('content-type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.png')?'image/png':'text/html');res.end(fs.readFileSync(file));});
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));const browser=await chromium.launch({executablePath:process.env.MINI_TEST_CHROMIUM||undefined,headless:true});let journeys=0;
 try{for(const locale of ['pl','en'])for(const width of [1440,390]){
  const state=structuredClone(seed.empty),requests=[],errors=[];let serial=0;
  state.onboarding={...state.onboarding,required:false,completed:true};state.selection='all';state.selected_speaker=null;state.settings.scope='all';
  state.settings.context={shared:'',speaker:'',instruction_overrides:{}};state.settings.speech.speech_language='pl';
  const factory={pl:'Fabryczne instrukcje PL.',en:'Factory English instructions.'};
  const update=()=>{const code=state.settings.speech.speech_language,overrides=state.settings.context.instruction_overrides,custom=Object.hasOwn(overrides,code)&&overrides[code]!==null;
   state.settings.instruction_editor={language:code,factory_language:code,source:custom?'custom':'factory',text:custom?overrides[code]:factory[code],factory_text:factory[code],max_length:16000};
   state.settings.system_instructions=state.settings.instruction_editor.text+'\nAutomatic preferences.';state.settings.revision='instruction-revision-'+serial;};update();
  const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage();await page.addInitScript(locale=>localStorage.setItem('spoofoogle.ui-language',locale),locale);page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/**',async route=>{const endpoint=new URL(route.request().url()).pathname;let result={};
   if(endpoint==='/api/session')result={configured:true,authenticated:true};else if(endpoint==='/api/state')result=state;
   else if(endpoint==='/api/areas')result={areas:[],devices:[]};
   else if(endpoint==='/api/settings'){const data=route.request().postDataJSON();requests.push(data);assert.equal(data.speaker_id,'all');assert.equal(data.expected_revision,state.settings.revision);assert.deepEqual(Object.keys(data.context),['instruction_overrides']);assert(!data.agent);Object.assign(state.settings.context.instruction_overrides,data.context.instruction_overrides);serial++;update();result={settings:state.settings};}
   else result={models:[]};await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
  });
  const open=async()=>{const target='http://127.0.0.1:'+server.address().port+'/#ai';if(page.url()===target)await page.reload();else await page.goto(target);await page.locator('[data-settings-section=context]').click();await page.locator('#instruction-editor-form').waitFor();};await open();
  const field=()=>page.locator('#house-default-instructions'),save=()=>page.locator('[data-instruction-save]');
  assert.equal(await field().inputValue(),factory.pl);assert.equal(await field().getAttribute('readonly'),'');assert(!(await save().isVisible()));assert.equal(await page.locator('#house-context').inputValue(),'');
  await page.locator('[data-instruction-edit]').click();assert.equal(await field().getAttribute('readonly'),null);await field().fill('Discarded custom draft.');
  await page.evaluate(()=>refresh({background:true}));assert.equal(await field().inputValue(),'Discarded custom draft.');assert.equal(await field().getAttribute('readonly'),null);
  await page.locator('[data-instruction-cancel]').click();assert.equal(await field().inputValue(),factory.pl);assert.equal(await field().getAttribute('readonly'),'');assert.equal(requests.length,0);
  await page.locator('[data-instruction-edit]').click();await field().fill('Własna instrukcja PL.');await save().click();await page.waitForFunction(()=>!savingSettings&&!dirty);
  assert.equal(await field().getAttribute('readonly'),'');assert.equal(state.settings.context.instruction_overrides.pl,'Własna instrukcja PL.');assert.equal(state.settings.context.shared,'');await open();assert.equal(await field().inputValue(),'Własna instrukcja PL.');
  state.settings.speech.speech_language='en';update();await open();assert.equal(await field().inputValue(),factory.en);
  await page.locator('[data-instruction-edit]').click();await field().fill('Custom English instructions.');await save().click();await page.waitForFunction(()=>!savingSettings&&!dirty);
  assert.equal(state.settings.context.instruction_overrides.pl,'Własna instrukcja PL.');
  state.settings.speech.speech_language='pl';update();await open();await page.locator('[data-instruction-reset]').click();assert.equal(await field().inputValue(),factory.pl);assert.equal(state.settings.context.instruction_overrides.pl,'Własna instrukcja PL.');
  await page.locator('[data-instruction-cancel]').click();assert.equal(await field().inputValue(),'Własna instrukcja PL.');
  await page.locator('[data-instruction-reset]').click();await save().click();await page.waitForFunction(()=>!savingSettings&&!dirty);
  assert.equal(state.settings.context.instruction_overrides.pl,null);assert.equal(state.settings.context.instruction_overrides.en,'Custom English instructions.');assert.equal(await field().getAttribute('readonly'),'');
  factory.pl='Nowsze fabryczne instrukcje PL.';update();await open();assert.equal(await field().inputValue(),factory.pl);
  for(const code of ['de','fr','es','it','nl','tr']){
   factory[code]=fs.readFileSync(path.join(__dirname,'../app/voice_agent/AGENTS.'+code+'.md'),'utf8');
   state.settings.speech.whisper_language='pl';state.settings.speech.speech_language=code;update();await open();
   assert.equal(await field().inputValue(),factory[code],'response language selects the matching native factory context');
   assert.equal(await page.locator('#instruction-editor-form').getAttribute('data-instruction-language'),code);
   await page.locator('[data-instruction-edit]').click();await field().fill('Custom '+code+' user instructions.');await save().click();await page.waitForFunction(()=>!savingSettings&&!dirty);
   assert.equal(state.settings.context.instruction_overrides[code],'Custom '+code+' user instructions.');
   assert.equal(state.settings.context.instruction_overrides.en,'Custom English instructions.');
  }
  assert.equal(state.settings.context.shared,'');assert.deepEqual(errors,[]);assert(!(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2)),'no horizontal overflow');journeys++;await context.close();
 }}finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
 console.log(JSON.stringify({journeys,languages:['pl','en'],viewports:[1440,390],errors:0}));
})().catch(error=>{console.error(error);process.exit(1);});
