/* Real UI with synthetic data only. First run tools/make_ui_fixture.py, then:
 * node tools/capture_readme.cjs runtime/ui-test-fixtures.json
 * Development dependency: npm ci; npx playwright-core install chromium.
 * No speaker, AI or Home Assistant connection is made.
 */
const {chromium}=require('playwright-core');
const fs=require('fs'),http=require('http'),path=require('path'),assert=require('assert');
const root=path.resolve(__dirname,'..'),output=path.join(root,'docs/assets');
const input=JSON.parse(fs.readFileSync(process.argv[2]||path.join(root,'runtime/ui-test-fixtures.json')));
const catalog=JSON.parse(fs.readFileSync(path.join(root,'app/piper_catalog.json')));
fs.mkdirSync(output,{recursive:true});
(async()=>{
 const server=http.createServer((req,res)=>{
  const name=req.url==='/'?'index.html':req.url.slice(1);
  if(!['index.html','app.js','onboarding.js','styles.css','i18n.js','i18n_catalog.js','favicon.svg','logo-mark.png'].includes(name)){res.writeHead(404).end();return;}
  res.setHeader('content-type',name.endsWith('.js')?'application/javascript':name.endsWith('.css')?'text/css':name.endsWith('.svg')?'image/svg+xml':name.endsWith('.png')?'image/png':'text/html');
  res.end(fs.readFileSync(path.join(root,'app/panel',name)));
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({headless:true,executablePath:process.env.MINI_TEST_CHROMIUM||undefined});
 try{for(const language of ['en','pl']){
  const demo=structuredClone(input.devices);
  demo.version='0.8.0-alpha.1';demo.timestamp=1800000000;demo.onboarding={...demo.onboarding,completed:true,required:false,step:'finish'};
  demo.speakers=demo.speakers.map((s,i)=>({...s,id:['demo-gen1','demo-gen2'][i],speaker_id:['demo-gen1','demo-gen2'][i],name:language==='en'?['Kitchen speaker','Living room speaker'][i]:['Głośnik w kuchni','Głośnik w salonie'][i],room:language==='en'?['Kitchen','Living room'][i]:['Kuchnia','Salon'][i],ip:['10.42.0.32','10.42.0.33'][i],configured:true,profile_ready:true,agent_available:true,native_timers:true,firmware:{cast_version:i===0?'3.78.demo':'1.68.demo',build_number:'123456',status:'ok'},resume_on_startup:true,status:'active',status_label:'Aktywny',status_severity:'green',health:{state:'ready',severity:'green',runtime_active:true,voice_connected:true,voice_response_submitted:true,configuration_ready:true,issues:[]},setup:{phase:'ready',configuration_ready:true,busy:false,message:'Konfiguracja i test głośnika zostały potwierdzone.',requirements:{tls:true,private_config:true,public_config:true},actions:{}},actions:{check:true,disconnect:true,test:true,restart:true},report:{}}));
  demo.devices=structuredClone(demo.speakers);demo.device_manager_ready=true;
  demo.settings.backend='codex';demo.settings.model='Domyślny model Codexa';demo.settings.local_first=true;
  Object.assign(demo.settings.speech,{whisper_model:'base',whisper_language:language,speech_language:language,piper_voice:language==='en'?'en_US-lessac-medium':'pl_PL-gosia-medium',whisper_prompt:'',room_aliases:{}});
  demo.stats={turns:12,successful:12,local:8,processing_average:1.28,stt_average:0.35,voice_memory_bytes:1288490189,active_speakers:2};
  demo.turns=Array.from({length:6},(_,i)=>({timestamp:1800000000-600+i*60,stream:i+1,device_name:demo.speakers[i%2].name,route:i%3===2?'ai':'local',delivery:'submitted',capture:1.4+i*.12,stt:.28+i*.025,dispatch:i%3===2?1.8:.12,tts:.36,submission:.08,processing:i%3===2?2.75:.95+i*.08,transcript:language==='en'?['Turn on the kitchen lights','What is the living room temperature?','Why is the sky blue?'][i%3]:['Włącz światło w kuchni','Jaka jest temperatura w salonie?','Dlaczego niebo jest niebieskie?'][i%3]}));
  demo.environment={...demo.environment,configured:true,error:null};
  demo.installation_setup={tls:{ready:true,services:[]},public_config:true};
  demo.codex_auth={installed:true,authenticated:true,method:'chatgpt',message:'',login_allowed:true};
  demo.ai_backend={...demo.ai_backend,backend:'codex',mcp_configured:true};
  demo.voice_catalog={languages:{pl:'Polski',en:'English',de:'Deutsch',fr:'Français',es:'Español',it:'Italiano',nl:'Nederlands',tr:'Türkçe'},voices:catalog.voices.map(v=>({...v,installed:v.language===language})),whisper_models:['tiny','base','small','medium'].map(id=>({id,installed:id==='base'})),download:{status:'idle'},whisper_download:{status:'idle'}};
  const context=await browser.newContext({viewport:{width:1440,height:1400},deviceScaleFactor:1,colorScheme:'dark',timezoneId:'UTC'});
  const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(lang=>localStorage.setItem('spoofoogle.ui-language',lang),language);
  await page.route('**/api/**',route=>{const endpoint=new URL(route.request().url()).pathname;const data=endpoint==='/api/session'?{configured:true,authenticated:true}:endpoint==='/api/state'?demo:endpoint==='/api/areas'?{areas:[],devices:[]}:endpoint.includes('models')?{models:[]}:{};return route.fulfill({contentType:'application/json',body:JSON.stringify(data)});});
  // Block all non-local requests, even if future UI code adds an external resource.
  await context.route(url=>!['127.0.0.1','localhost'].includes(url.hostname),route=>route.abort());
  await page.goto('http://127.0.0.1:'+server.address().port);await page.locator('#app').waitFor({state:'visible'});
  for(const [tab,file] of [['overview','overview'],['devices','speakers'],['speech','speech']]){
   await page.locator('nav [data-page="'+tab+'"]').click();await page.waitForTimeout(200);
   assert.equal(await page.locator('html').getAttribute('lang'),language);
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
   await page.screenshot({path:path.join(output,`ui-${file}-${language}.png`),animations:'disabled'});
  }
  assert.deepEqual(errors,[]);await context.close();
  const collage=await browser.newPage({viewport:{width:1600,height:1300},deviceScaleFactor:1});
  const image=name=>'data:image/png;base64,'+fs.readFileSync(path.join(output,`ui-${name}-${language}.png`)).toString('base64');
  await collage.setContent(`<html><head><style>*{box-sizing:border-box}body{margin:0;padding:42px;background:#101713;color:#e5eee7;font:20px system-ui}header{display:flex;justify-content:space-between;align-items:center;margin-bottom:26px}h1{font-size:36px;margin:0}p{color:#a1b3a5;margin:8px 0}.badge{border:1px solid #3d5a48;border-radius:30px;padding:12px 20px;color:#b1d5bc}main{display:grid;grid-template-columns:1fr 1fr;gap:24px}figure{margin:0;overflow:hidden;border:1px solid #405046;border-radius:16px;background:#1a231d}figure.hero{grid-column:span 2}figcaption{padding:12px 18px;font-size:17px;color:#bfd0c3}img{display:block;width:100%}.hero img{height:auto}footer{margin-top:22px;font-size:15px;color:#91a697}</style></head><body><header><div><h1>Spoofoogle</h1><p>${language==='en'?'Your speakers. Your assistant.':'Twoje głośniki. Twój asystent.'}</p></div><div class="badge">Gen1 + Gen2 · PL / EN</div></header><main><figure class="hero"><figcaption>${language==='en'?'Overview · voice pipeline and activity':'Przegląd · tor głosowy i aktywność'}</figcaption><img src="${image('overview')}"></figure><figure><figcaption>${language==='en'?'Speakers · independent rooms and sessions':'Głośniki · osobne pokoje i rozmowy'}</figcaption><img src="${image('speakers')}"></figure><figure><figcaption>${language==='en'?'Speech · local models and languages':'Mowa · lokalne modele i języki'}</figcaption><img src="${image('speech')}"></figure></main><footer>${language==='en'?'Actual UI · synthetic demonstration data · example timings are not benchmarks':'Rzeczywisty panel · syntetyczne dane demonstracyjne · przykładowe czasy nie są benchmarkiem'}</footer></body></html>`);
  await collage.screenshot({path:path.join(output,`ui-collage-${language}.png`),fullPage:true});await collage.close();
 }}finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
 console.log('Captured 6 UI screenshots and 2 collages using synthetic data; no external connections.');
})().catch(error=>{console.error(error);process.exitCode=1;});
