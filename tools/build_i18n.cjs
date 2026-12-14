/* Build and validate the UI catalog without contacting a translation service. */
const fs=require('fs'),path=require('path'),acorn=require('acorn');
const root=path.join(__dirname,'..'),normalize=s=>s.replace(/\s+/g,' ').trim();
const catalog=JSON.parse(fs.readFileSync(path.join(root,'app/locales/ui.en.json'),'utf8'));
const catalogSv=JSON.parse(fs.readFileSync(path.join(root,'app/locales/ui.sv.json'),'utf8'));
if(JSON.stringify(Object.keys(catalog).sort())!==JSON.stringify(Object.keys(catalogSv).sort()))throw Error('English and Swedish catalogs must have identical keys');
const required=new Set(),placeholder=s=>[...s.matchAll(/\{\d+\}/g)].map(m=>m[0]).sort();
function add(text){text=normalize(text);if(text&&/[\p{L}]/u.test(text))required.add(text);}
function html(source){for(const token of source.match(/<(?:[^>"']|"[^"]*"|'[^']*')*>|[^<]+/g)||[]){
 if(token.startsWith('<'))for(const match of token.matchAll(/\s(?:title|aria-label|placeholder)=(["'])([\s\S]*?)\1/g))add(match[2]);
 else add(token);
}}
function walk(node){
 if(!node||!node.type)return;
 if(node.type==='CallExpression'&&['t','uiT'].includes(node.callee?.name)&&node.arguments[0]?.type==='Literal'&&typeof node.arguments[0].value==='string')add(node.arguments[0].value);
 if(node.type==='CallExpression'&&node.callee?.property?.name==='htmlString'&&node.arguments[0]?.type==='Literal')html(node.arguments[0].value);
 if(node.type==='TaggedTemplateExpression'&&['H','T','uiH','uiText'].includes(node.tag?.name)){
  let text='';node.quasi.quasis.forEach((q,i)=>{text+=q.value.cooked??q.value.raw;if(i<node.quasi.expressions.length)text+='{'+i+'}';});
  if(['H','uiH'].includes(node.tag.name))html(text);else add(text);
 }
 for(const value of Object.values(node)){if(Array.isArray(value))value.forEach(walk);else if(value&&typeof value==='object'&&value.type)walk(value);}
}
for(const file of ['app.js','onboarding.js'])walk(acorn.parse(fs.readFileSync(path.join(root,'app/panel',file),'utf8'),{ecmaVersion:'latest'}));
for(const match of fs.readFileSync(path.join(root,'app/panel/index.html'),'utf8').matchAll(/data-i18n(?:-(?:title|aria-label|placeholder))?="([^"]*)"/g))add(match[1].replaceAll('&quot;','"').replaceAll('&amp;','&'));
const missing=[...required].filter(key=>typeof catalog[key]!=='string'||!catalog[key]);
if(missing.length){console.error(JSON.stringify({missing},null,2));process.exit(1);}
for(const [key,value]of Object.entries(catalog)){
 if(typeof value!=='string'||JSON.stringify(placeholder(key))!==JSON.stringify(placeholder(value)))throw Error('Invalid English placeholders: '+key);
 const sv=catalogSv[key];
 if(typeof sv!=='string'||!sv||JSON.stringify(placeholder(key))!==JSON.stringify(placeholder(sv)))throw Error('Invalid Swedish translation or placeholders: '+key);
}
const generated='/* Generated from app/locales/ui.en.json and ui.sv.json. */\nwindow.SPOOFOOGLE_I18N_EN='+JSON.stringify(catalog)+';\nwindow.SPOOFOOGLE_I18N_SV='+JSON.stringify(catalogSv)+';\n';
const output=path.join(root,'app/panel/i18n_catalog.js');
if(process.argv.includes('--check')){if(!fs.existsSync(output)||fs.readFileSync(output,'utf8')!==generated)throw Error('Run npm run build:i18n');}
else fs.writeFileSync(output,generated);
console.log(JSON.stringify({translations:Object.keys(catalog).length,required:required.size,missing:0}));
