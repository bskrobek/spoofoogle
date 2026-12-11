const {test}=require('node:test');
const assert=require('node:assert/strict'),fs=require('fs'),vm=require('vm'),path=require('path');
const source=fs.readFileSync(path.join(__dirname,'../app/panel/onboarding.js'),'utf8');
const code=source.slice(source.indexOf('function localRoomsPanel('),source.indexOf('\nasync function wizardAction'));
function render({connected=true,areas=[{id:'study',name:'Study'}],error=null,local=false,page='speech',choice='connect',expanded=null,chooseLocal=false}={}){
 const context={state:{ai_backend:{mcp_configured:connected},local_rooms:{rooms:local?[{id:'local',name:'Local'}]:[],assignments:local?{'cast-id':'local'}:{},ha_mapping:{}},speakers:[{driver:'managed',speaker_id:'key',discovery_id:'cast-id',name:'Speaker',model:'Speaker model',ip:'127.0.0.1'}]},areaState:{areas,error},areasLoading:false,page,localRoomsExpanded:expanded,localRoomChoices:new Set(chooseLocal?['key']:[]),wizardChoice:()=>choice,roomHaSyncStatus:()=>'',esc:String,uiT:s=>s};
 context.uiH=context.uiText=(strings,...values)=>strings.reduce((out,s,i)=>out+s+(values[i]??''),'');
 vm.createContext(context);vm.runInContext(code,context);return vm.runInContext('localRoomsPanel()',context);
}
function details(html){return html.match(/<details id="local-rooms-options"[^>]*>/)[0];}
test('HA rooms are offered directly and optional local settings start collapsed',()=>{
 const html=render();assert.match(html,/data-local-action="assign_ha"/);assert.doesNotMatch(details(html),/ open>/);assert.doesNotMatch(html,/id="local-assign-/);
});
test('without HA, with empty HA or failed HA reads local room creation stays visible',()=>{
 for(const options of [{connected:false},{areas:[]},{error:'unavailable'}]){
  const html=render(options);assert.match(details(html),/ open>/);assert.match(html,/id="local-room-create"/);assert.doesNotMatch(html,/data-local-action="assign_ha"/);
 }
});
test('skipping HA in the wizard keeps local rooms open even if MCP is configured',()=>{
 const html=render({page:'setup',choice:'skip'});assert.match(details(html),/ open>/);assert.doesNotMatch(html,/data-local-action="assign_ha"/);
});
test('existing unmapped local assignments stay visible with HA connected',()=>assert.match(details(render({local:true})),/ open>/));
test('manual expansion is respected',()=>assert.match(details(render({expanded:true})),/ open>/));

test('an explicit local choice reveals that speaker assignment with HA available',()=>{
 const html=render({chooseLocal:true});assert.match(html,/id="local-assign-key"/);assert.match(details(html),/ open>/);
});
test('existing unmapped local assignments remain editable',()=>assert.match(render({local:true}),/id="local-assign-key"/));

const setupSource=fs.readFileSync(path.join(__dirname,'../app/panel/app.js'),'utf8');
const setupCode=setupSource.slice(setupSource.indexOf('function setupStandaloneDefault('),setupSource.indexOf('function speakerSetupCard('));
function standalone({areas=[],haRoom='',local=false,explicit=undefined,choice='connect'}={}){
 const context={page:'setup',state:{onboarding:{ha_choice:choice},local_rooms:{rooms:local?[{id:'local',name:'Local'}]:[],assignments:local?{'cast-id':'local'}:{}}},areaState:{areas},areasLoading:false,setupStandaloneChoices:new Map(explicit===undefined?[]:[['speaker',explicit]])};
 vm.createContext(context);vm.runInContext(setupCode,context);
 return context.setupStandaloneDefault({speaker_id:'speaker',discovery_id:'cast-id',ha_room:haRoom,setup:{mcp_configured:true}});
}
test('empty HA room list permits standalone preparation without blocking conversations',()=>assert.equal(standalone(),true));
test('existing HA assignment is retained even when the room list is unavailable',()=>assert.equal(standalone({haRoom:'Existing HA room'}),false));
test('unmapped local room permits preparation while HA rooms exist',()=>assert.equal(standalone({local:true,areas:[{id:'ha',name:'HA'}]}),true));
test('explicit user mode overrides the fallback',()=>assert.equal(standalone({explicit:false}),false));
test('available HA rooms still require choosing HA or explicit standalone mode',()=>assert.equal(standalone({areas:[{id:'ha',name:'HA'}]}),false));
