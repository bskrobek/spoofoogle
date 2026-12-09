/* UI language is a browser preference, independent of speech and user data. */
(()=>{
 'use strict';
 const catalog=window.SPOOFOOGLE_I18N_EN||{},storageKey='spoofoogle.ui-language';
 let saved;try{saved=localStorage.getItem(storageKey);}catch{}
 let language=['pl','en'].includes(saved)?saved:(navigator.language||'en').startsWith('pl')?'pl':'en';
 const normalize=value=>String(value??'').replace(/\s+/g,' ').trim();
 const escape=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const regexEscape=value=>value.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
 const patterns=Object.entries(catalog).filter(([key])=>/\{\d+\}/.test(key)&&key.replace(/\{\d+\}/g,'').length>=12&&!/\{\d+\}\{\d+\}/.test(key)).map(([key,value])=>{
  const indexes=[];let cursor=0,regex='^';
  for(const match of key.matchAll(/\{(\d+)\}/g)){regex+=regexEscape(key.slice(cursor,match.index))+'([\\s\\S]*?)';indexes.push(match[1]);cursor=match.index+match[0].length;}
  regex+=regexEscape(key.slice(cursor))+'$';return {regex:new RegExp(regex),indexes,value};
 });
 function t(value){
  if(value===undefined||value===null)return '';
  const original=String(value);if(language==='pl')return original;
  const key=normalize(original),prefix=original.match(/^\s*/)[0],suffix=original.match(/\s*$/)[0];
  if(Object.hasOwn(catalog,key)&&typeof catalog[key]==='string')return prefix+catalog[key]+suffix;
  if(key.length<=1200)for(const pattern of patterns){
   const match=pattern.regex.exec(key);if(!match)continue;
   const values={};pattern.indexes.forEach((index,i)=>values[index]=match[i+1]);
   return prefix+pattern.value.replace(/\{(\d+)\}/g,(all,index)=>Object.hasOwn(values,index)?values[index]:all)+suffix;
  }
  return original;
 }
 function T(strings,...values){
  let key='';strings.forEach((part,i)=>{key+=part;if(i<values.length)key+='{'+i+'}';});
  return t(key).replace(/\{(\d+)\}/g,(all,index)=>index<values.length?String(values[index]):all);
 }
 function htmlString(source){
  if(language==='pl')return source;
  function part(text){
   const key=normalize(text);if(!Object.hasOwn(catalog,key))return text;
   return text.match(/^\s*/)[0]+escape(catalog[key])+text.match(/\s*$/)[0];
  }
  return source.replace(/<(?:[^>"']|"[^"]*"|'[^']*')*>|[^<]+/g,token=>token.startsWith('<')
   ?token.replace(/(\s)(title|aria-label|placeholder)=(["'])([\s\S]*?)\3/g,(_,space,name,quote,value)=>space+name+'='+quote+part(value)+quote)
   :part(token));
 }
 function H(strings,...values){
  let source='';strings.forEach((part,i)=>{source+=part;if(i<values.length)source+='{'+i+'}';});
  return htmlString(source).replace(/\{(\d+)\}/g,(all,index)=>index<values.length?String(values[index]):all);
 }
 function apply(){
  document.documentElement.lang=language;
  document.querySelectorAll('[data-i18n]').forEach(node=>node.textContent=t(node.dataset.i18n));
  for(const attribute of ['title','aria-label','placeholder'])document.querySelectorAll('[data-i18n-'+attribute+']').forEach(node=>node.setAttribute(attribute,t(node.getAttribute('data-i18n-'+attribute))));
  document.querySelectorAll('[data-ui-language]').forEach(select=>select.value=language);
 }
 function setLanguage(next){
  if(!['pl','en'].includes(next)||next===language)return;
  language=next;try{localStorage.setItem(storageKey,next);}catch{}
  apply();window.dispatchEvent(new CustomEvent('spoofoogle-language-change'));
 }
 window.SpoofoogleI18n={t,T,H,htmlString,setLanguage,apply,get language(){return language;},get locale(){return language==='pl'?'pl-PL':'en-GB';}};
 document.querySelectorAll('[data-ui-language]').forEach(select=>select.addEventListener('change',()=>setLanguage(select.value)));
 window.addEventListener('storage',event=>{if(event.key===storageKey&&['pl','en'].includes(event.newValue)){language=event.newValue;apply();window.dispatchEvent(new CustomEvent('spoofoogle-language-change'));}});
 apply();
})();
