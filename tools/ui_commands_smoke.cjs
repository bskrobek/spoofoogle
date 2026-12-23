/* Exercise command editing against a synthetic canonical settings API. */
const fs=require('fs'),http=require('http'),path=require('path'),assert=require('assert');
const {chromium}=require('playwright-core');const root=path.join(__dirname,'../app/panel');
const seed=JSON.parse(fs.readFileSync(process.argv[2]));
(async()=>{const server=http.createServer((req,res)=>{const file={'/':'index.html','/app.js':'app.js','/onboarding.js':'onboarding.js','/i18n.js':'i18n.js','/i18n_catalog.js':'i18n_catalog.js','/styles.css':'styles.css','/logo-mark.png':'logo-mark.png','/favicon.svg':'favicon.svg'}[req.url];if(!file){res.writeHead(404).end();return;}res.setHeader('content-type',file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.png')?'image/png':'text/html');res.end(fs.readFileSync(path.join(root,file)));});
await new Promise(r=>server.listen(0,'127.0.0.1',r));const browser=await chromium.launch({executablePath:process.env.MINI_TEST_CHROMIUM||undefined,headless:true});let journeys=0;
try{for(const language of ['pl','en'])for(const width of [1440,390]){
 const fixture=structuredClone(seed.empty);fixture.onboarding={...fixture.onboarding,required:false,completed:true};fixture.settings.scope='all';fixture.selection='all';fixture.selected_speaker=null;
 fixture.settings.runtime={state:'defaults',message:'Wspólne wartości domyślne'};fixture.settings.speech.whisper_model='base';fixture.voice_catalog.whisper_models=[{id:'base',installed:true}];
 const plUnits=structuredClone(fixture.settings.voice_commands.default_units),plNumbers=structuredClone(fixture.settings.voice_commands.default_numbers),enUnits={seconds:['second','seconds'],minutes:['minute','minutes'],hours:['hour','hours']},enNumbers={one:1,two:2,three:3};
 const pl=structuredClone(fixture.settings.voice_commands.defaults);const en={...pl,timer_create:['set a timer for {duration}'],timer_list:['list timers'],conversation_end:['stop','thank you']};
 const requests=[],errors=[];let serial=0;let de=null;let shipped=false;const packs=Object.fromEntries(['pl','en','de','fr','es','it','nl','tr'].map(code=>[code,JSON.parse(fs.readFileSync(path.join(__dirname,'../app/assets/local_commands',code+'.json')))]));
 const update=()=>{const s=fixture.settings.speech,code=s.whisper_language||'pl',p=s.voice_command_profiles?.[code]||{},defaults=shipped?packs[code].phrases:code==='pl'?pl:code==='de'&&de?de:en,default_units=shipped?packs[code].units:code==='pl'?plUnits:code==='de'&&de?{seconds:['sekunden'],minutes:['minuten'],hours:['stunden']}:enUnits,default_numbers=shipped?packs[code].numbers:code==='pl'?plNumbers:code==='de'&&de?{zwei:2}:enNumbers,units=Object.fromEntries(Object.entries(default_units).map(([key,words])=>[key,[...new Set(((p.replace_units||[]).includes(key)?[]:words).concat(p.units?.[key]||[]))]]));fixture.settings.voice_commands={language:code,base_language:shipped?code:code==='pl'?'pl':code==='de'&&de?'de':'en',use_defaults:p.use_defaults!==false,custom:p.phrases||{},replace_actions:p.replace_actions||[],units,numbers:{...(p.replace_numbers?{}:default_numbers),...p.numbers},default_units,default_numbers,defaults};};update();
 const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage();await page.addInitScript(lang=>localStorage.setItem('spoofoogle.ui-language',lang),language);page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',async route=>{const url=new URL(route.request().url());let result={};
  if(url.pathname==='/api/session')result={configured:true,authenticated:true};
  else if(url.pathname==='/api/state')result=fixture;
  else if(url.pathname==='/api/areas')result={areas:[],devices:[]};
  else if(url.pathname==='/api/settings'){const body=route.request().postDataJSON();requests.push(body);assert.equal(body.speaker_id,'all');assert.equal(body.expected_revision,fixture.settings.revision);Object.assign(fixture.settings.speech,body.speech);fixture.settings.revision='revision-'+(++serial);update();result={settings:fixture.settings};}
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 await page.goto('http://127.0.0.1:'+server.address().port+'#speech');await page.locator('[data-settings-section=commands]').click();await page.locator('#voice-commands-form').waitFor();
 assert.equal(await page.locator('#voice-commands-form').getAttribute('data-language'),'pl');
 for(const key of ['timer_create','timer_cancel','timer_list','ha_sync','conversation_end'])assert.equal(await page.locator('#command-'+key).inputValue(),pl[key].join('\n'),'fresh fields contain their active built-in phrases');
 for(const unit of ['seconds','minutes','hours'])assert.equal(await page.locator('#command-unit-'+unit).inputValue(),plUnits[unit].join('\n'),'unit boxes are prefilled from the same recognition profile');
 assert((await page.locator('#command-numbers').inputValue()).includes('dwa = 2'));
 assert.equal(await page.locator('#voice-commands-form input[type="checkbox"]').count(),0,'command editing has no mode checkboxes');
 if(process.env.MINI_COMMAND_SCREENSHOT_DIR){fs.mkdirSync(process.env.MINI_COMMAND_SCREENSHOT_DIR,{recursive:true});await page.locator('#voice-commands-form').evaluate(node=>node.scrollIntoView({block:'start'}));await page.screenshot({path:path.join(process.env.MINI_COMMAND_SCREENSHOT_DIR,language+'-'+width+'.png')});}

 await page.locator('#command-timer_create').fill('tea {duration} named {name}');await page.locator('#command-timer_silence').fill('quiet robot');await page.locator('#command-timer_list').fill(pl.timer_list.join('\n')+'\nmy extra query');
 await page.locator('#voice-commands-form details summary').click();await page.locator('#command-unit-minutes').fill('ticks');await page.locator('#command-numbers').fill('pair = 2');
 await page.evaluate(()=>window.SpoofoogleI18n.setLanguage(window.SpoofoogleI18n.language==='pl'?'en':'pl'));
 assert.equal(await page.locator('#command-timer_silence').inputValue(),'quiet robot');assert.equal(requests.length,0,'UI language switch cannot save settings');
 await page.locator('#voice-commands-form button:not([type])').click();await page.waitForFunction(()=>!savingSettings&&!dirty);
 assert.equal(requests.length,1);const saved=requests[0].speech.voice_command_profiles.pl;assert.deepEqual(saved.phrases.timer_create,['tea {duration} named {name}']);assert.deepEqual(saved.units.minutes,['ticks']);assert.deepEqual(saved.replace_units,['minutes']);assert.equal(saved.replace_numbers,true);assert.deepEqual(saved.replace_actions,['timer_create','timer_silence']);assert.deepEqual(saved.phrases.timer_list,['my extra query'],'adding a line extends defaults without duplicating them in storage');assert.equal(saved.numbers.pair,2);
 await page.reload();await page.locator('[data-settings-section=commands]').click();await page.locator('#voice-commands-form').waitFor();assert.equal(await page.locator('#command-timer_silence').inputValue(),'quiet robot','saved phrases survive a reload');
 await page.locator('[data-settings-section=voice]').click();await page.locator('#whisper-language').selectOption('en');await page.locator('#whisper-save').click();await page.waitForFunction(()=>state.settings.voice_commands.language==='en'&&!savingSettings);await page.locator('[data-settings-section=commands]').click();
 assert.equal(await page.locator('#command-timer_silence').inputValue(),en.timer_silence.join('\n'),'new language displays its defaults, without the other language’s custom phrases');assert.equal(await page.locator('#command-unit-minutes').inputValue(),enUnits.minutes.join('\n'));assert((await page.locator('#command-numbers').inputValue()).includes('two = 2'));
 await page.locator('#command-timer_list').fill('my countdowns');await page.locator('#voice-commands-form button:not([type])').click();await page.waitForFunction(()=>!savingSettings&&!dirty);
 assert.deepEqual(fixture.settings.speech.voice_command_profiles.pl.phrases.timer_silence,['quiet robot']);assert(fixture.settings.speech.voice_command_profiles.en.replace_actions.includes('timer_list'),'removing a default phrase is saved as an explicit replacement');
 await page.locator('#voice-commands-form [data-reset-voice-commands]').click();assert.equal(await page.locator('#command-timer_list').inputValue(),en.timer_list.join('\n'));
 assert.equal(requests.length,3,'reset is a draft until explicitly saved');await page.locator('#voice-commands-form button:not([type])').click();await page.waitForFunction(()=>!savingSettings&&!dirty);
 assert.deepEqual(fixture.settings.speech.voice_command_profiles.pl.phrases.timer_silence,['quiet robot'],'reset affects only the active language');

 await page.locator('[data-settings-section=voice]').click();await page.locator('#whisper-language').selectOption('de');await page.locator('#whisper-save').click();await page.waitForFunction(()=>state.settings.voice_commands.language==='de'&&!savingSettings);await page.locator('[data-settings-section=commands]').click();
 assert.equal(fixture.settings.voice_commands.base_language,'en');
 await page.locator('#command-timer_cancel').fill('mein timer aus');await page.locator('#voice-commands-form button:not([type])').click();await page.waitForFunction(()=>!savingSettings&&!dirty);
 const beforeGerman=structuredClone(fixture.settings.speech.voice_command_profiles.de);
 assert.deepEqual(Object.keys(beforeGerman.phrases),['timer_cancel'],'saving one field does not freeze unrelated factory phrases');
 de={...en,timer_create:['stelle timer auf {duration}'],timer_cancel:['stoppe timer'],timer_list:['zeige timer']};update();
 await page.reload();await page.locator('[data-settings-section=commands]').click();await page.locator('#voice-commands-form').waitFor();
 assert.equal(fixture.settings.voice_commands.base_language,'de');
 assert.equal(await page.locator('#command-timer_create').inputValue(),de.timer_create.join('\n'));
 assert.equal(await page.locator('#command-timer_cancel').inputValue(),'mein timer aus','new DE defaults do not overwrite the user field');
 assert.equal(await page.locator('#command-unit-minutes').inputValue(),'minuten');
 assert.equal(await page.locator('[data-reset-command-field="timer_cancel"]').count(),1);
 await page.locator('#command-timer_list').fill('meine zaehler');await page.locator('#voice-commands-form button:not([type])').click();await page.waitForFunction(()=>!savingSettings&&!dirty);
 assert.deepEqual(fixture.settings.speech.voice_command_profiles.de.phrases.timer_cancel,beforeGerman.phrases.timer_cancel);
 assert(!Object.hasOwn(fixture.settings.speech.voice_command_profiles.de.phrases,'timer_create'));
 await page.locator('[data-reset-command-field="timer_cancel"]').click();
 assert.equal(await page.locator('#command-timer_cancel').inputValue(),'stoppe timer');
 assert.deepEqual(fixture.settings.speech.voice_command_profiles.de.phrases.timer_cancel,['mein timer aus'],'field reset remains a draft');
 await page.locator('#voice-commands-form button:not([type])').click();await page.waitForFunction(()=>!savingSettings&&!dirty);
 assert(!fixture.settings.speech.voice_command_profiles.de.replace_actions.includes('timer_cancel'));
 assert(!fixture.settings.speech.voice_command_profiles.de.phrases.timer_cancel?.length);
 assert.deepEqual(fixture.settings.speech.voice_command_profiles.de.phrases.timer_list,['meine zaehler']);

 // Render every shipped catalog, including long number lists and multiword aliases.
 shipped=true;
 for(const code of Object.keys(packs)){
  fixture.settings.speech.whisper_language=code;fixture.settings.speech.voice_command_profiles={};update();
  await page.reload();await page.locator('[data-settings-section=commands]').click();await page.locator('#voice-commands-form').waitFor();
  assert.equal(await page.locator('#command-timer_create').inputValue(),packs[code].phrases.timer_create.join('\n'));
  assert.equal(await page.locator('#command-unit-minutes').inputValue(),packs[code].units.minutes.join('\n'));
  const numberLines=Object.entries(packs[code].numbers).map(([word,count])=>word+' = '+count).join('\n');
  assert.equal(await page.locator('#command-numbers').inputValue(),numberLines);
  await page.locator('#voice-commands-form details summary').click();
  await page.locator('#command-numbers').fill(numberLines+'\nmy pair = 2');
  await page.locator('#voice-commands-form button:not([type])').click();await page.waitForFunction(()=>!savingSettings&&!dirty);
  assert.equal(fixture.settings.speech.voice_command_profiles[code].numbers['my pair'],2,'number phrase survives UI serialization');
  assert(!fixture.settings.speech.voice_command_profiles[code].replace_numbers,'adding to a catalog does not freeze its defaults');
  assert(!(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2)),code+' catalog fits viewport');
 }
 assert.deepEqual(errors,[]);assert(!(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2)),'no horizontal overflow');journeys++;await context.close();
}}finally{await browser.close();await new Promise(r=>server.close(r));}console.log(JSON.stringify({journeys,languages:['pl','en'],viewports:[1440,390],errors:0}));})().catch(error=>{console.error(error);process.exit(1);});
