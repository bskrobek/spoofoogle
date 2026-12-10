/* Deterministic, readable README diagrams. No rendering dependencies. */
const fs=require('fs'),path=require('path');
const folder=path.join(__dirname,'../docs/assets');fs.mkdirSync(folder,{recursive:true});
const escape=s=>s.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
for(const language of ['en','pl']){
 const pl=language==='pl';
 const labels=pl?{
  title:'Jak działa Spoofoogle',lan:'Twój serwer Linux i sieć lokalna',outside:'Poza siecią lokalną',panel:'Panel WWW · PL / EN',settings:'Konfiguracja i diagnostyka',mcp:'Opcjonalne MCP: narzędzia Home Assistant',speaker:'Twój głośnik',models:'Home Mini Gen1 / Nest Mini Gen2',whisper:'Whisper',stt:'Rozpoznawanie mowy · lokalnie',router:'Obsługa polecenia',route:'Najpierw obsługiwane akcje lokalne',ha:'Home Assistant / timery',local:'HA opcjonalne · timery natywne',codex:'Codex CLI / API',agent:'Lokalny klient wybranego AI',cloud:'AI w chmurze',internet:'ChatGPT · OpenAI · DeepSeek',piper:'Piper',tts:'Synteza mowy · lokalnie',response:'Natywna odpowiedź głosowa S3',audio:'Głos',api:'Codex CLI: domyślny · OpenAI / DeepSeek API: eksperymentalne',note:'Timery natywne używają protokołu głośnika.'
 }:{title:'How Spoofoogle works',lan:'Your Linux host and local network',outside:'Outside your local network',panel:'Web dashboard · PL / EN',settings:'Configuration and diagnostics',mcp:'Optional MCP: Home Assistant tools',speaker:'Your speaker',models:'Home Mini Gen1 / Nest Mini Gen2',whisper:'Whisper',stt:'Speech recognition · local',router:'Command routing',route:'Supported local actions first',ha:'Home Assistant / timers',local:'Optional HA · native timers',codex:'Codex CLI / API',agent:'Local client for selected AI',cloud:'Cloud AI',internet:'ChatGPT · OpenAI · DeepSeek',piper:'Piper',tts:'Speech synthesis · local',response:'Native S3 voice response',audio:'Voice',api:'Codex CLI: default · OpenAI / DeepSeek API: experimental',note:"Native timers use the speaker's own timer protocol."};
 const text=(x,y,t,extra='')=>`<text x="${x}" y="${y}" text-anchor="middle" ${extra}>${escape(t)}</text>`;
 const box=(x,y,w,title,sub,cloud=false)=>`<g><rect x="${x}" y="${y}" width="${w}" height="86" rx="17" fill="${cloud?'#243443':'#1c3229'}" stroke="${cloud?'#83b9d5':'#638c72'}" stroke-width="2" ${cloud?'stroke-dasharray="7 5"':''}/>${text(x+w/2,y+35,title,'class="name"')}${text(x+w/2,y+64,sub,'class="detail"')}</g>`;
 const arrow=(d,extra='')=>`<path d="${d}" class="arrow" ${extra}/>`;
 const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="820" height="1320" viewBox="0 0 820 1320" role="img" aria-labelledby="title desc" xml:lang="${language}">
 <title id="title">${escape(labels.title)}</title><desc id="desc">${escape(pl?'Ramka obejmuje serwer Linux i sieć lokalną: głośnik, Whisper, obsługę poleceń, panel WWW, Home Assistant, lokalnego klienta Codex CLI lub API i Piper. Panel służy do konfiguracji i diagnostyki. Wybrany klient AI korzysta ze zgodnych narzędzi Home Assistant przez MCP oraz z AI w chmurze poza siecią lokalną. Piper tworzy odpowiedź wysyłaną natywnym połączeniem S3.':'The boundary contains the Linux host and local network: speaker, Whisper, command routing, web dashboard, Home Assistant, local Codex CLI or API client and Piper. The dashboard configures and diagnoses the system. The selected AI client accesses compatible Home Assistant tools through MCP and cloud AI outside the local network. Piper synthesizes the reply for the native S3 voice connection.')}</desc>
 <defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" fill="#b5e7c9"/></marker></defs>
 <style>text{font-family:system-ui,-apple-system,Segoe UI,sans-serif;fill:#edf5ef}.name{font-size:23px;font-weight:650}.detail{font-size:18px;fill:#bad1c1}.label{font-size:18px;fill:#c4dfcd}.boundary-label{font-size:22px;font-weight:600;fill:#c4dfcd}.note{font-size:18px;fill:#a8beb0}.arrow{fill:none;stroke:#b5e7c9;stroke-width:2.5;stroke-linejoin:round;marker-end:url(#arrow)}.configuration{stroke-dasharray:6 5}.cloud-link{stroke:#83b9d5}</style>
 <rect width="820" height="1320" rx="24" fill="#101c16"/>
 <rect x="16" y="20" width="768" height="1024" rx="20" fill="#14251c" stroke="#638c72" stroke-width="2" stroke-dasharray="9 6"/>
 ${text(400,60,labels.lan,'class="boundary-label"')}
 ${box(220,90,360,labels.speaker,labels.models)}
 ${box(220,235,360,labels.whisper,labels.stt)}
 ${box(220,380,360,labels.router,labels.route)}
 ${box(36,535,340,labels.panel,labels.settings)}
 ${box(36,710,340,labels.ha,labels.local)}
 ${box(426,710,340,labels.codex,labels.agent)}
 ${box(220,910,360,labels.piper,labels.tts)}
 ${text(596,1090,labels.outside,'class="boundary-label"')}
 ${box(426,1120,340,labels.cloud,labels.internet,true)}
 ${arrow('M400 176V235')}${text(445,211,labels.audio,'class="label"')}
 ${arrow('M400 321V380')}
 ${arrow('M220 423H24V753H36')}${arrow('M580 423H596V710')}
 ${arrow('M206 535V495H300V466','style="stroke-dasharray:6 5"')}
 ${arrow('M376 753H426','marker-start="url(#arrow)"')}${text(401,738,'MCP','class="label"')}
 ${arrow('M766 753H806V1163H766','marker-start="url(#arrow)" style="stroke:#83b9d5"')}
 ${arrow('M206 796V870H330V910')}
 ${arrow('M426 775H400V870H470V910')}
 ${arrow('M580 953H780V133H580')}
 ${text(748,300,labels.response,'class="label" transform="rotate(90 748 300)"')}
 ${text(410,1250,labels.mcp,'class="note"')}
 ${text(410,1278,labels.api,'class="note"')}${text(410,1306,labels.note,'class="note"')}
 </svg>\n`;
 fs.writeFileSync(path.join(folder,`how-it-works-${language}.svg`),svg);
}
console.log('Built readable EN/PL README diagrams.');
