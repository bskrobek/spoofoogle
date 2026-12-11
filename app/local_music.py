"""Deterministic artist playback on the explicitly indicated source speaker."""
import json,logging,re,time,unicodedata
from pathlib import Path
from ha_entity_catalog import Client
from ha_local_assist import unpack
from agent_context import device
from privacy import metric,transcript_diagnostic

from music_intents import artist_request,control_request,response as localized_response
from speech_preferences import load as load_speech

def folded(value):
    # Preserve all Unicode scripts; do not collapse non-Latin artist names.
    value=unicodedata.normalize('NFKC',value).casefold()
    return ' '.join(''.join(c if c.isalnum() else ' ' for c in value).split())

def handle(question,root):
    policy_path=Path(root)/'ha_local_assist.json'
    if policy_path.exists() and json.loads(policy_path.read_text(encoding='utf-8-sig')).get('enabled') is not True:return None
    policy=json.loads(policy_path.read_text(encoding='utf-8-sig')) if policy_path.exists() else {}
    settings=load_speech(root)
    language=settings['music_language']
    if language=='auto':
        from local_voice_commands import for_root
        language=for_root(root)['base_language']
        from music_intents import supported_languages
        if language not in supported_languages():language='en'
    action=control_request(question,language,settings['music_aliases'])
    name=artist_request(question,language,settings['music_aliases']) if action is None else None
    if action is None and name is None:return None
    from speech_languages import selected
    response_language=selected(root)
    def say(key,**values):return localized_response(response_language,key,**values)
    target=device(root);entity=target.get('music_assistant_entity_id');entry=target.get('music_assistant_config_entry_id')
    if action is not None:
        entity=entity or target.get('cast_entity_id')
        if not entity:return say('control_missing')
    elif not entity or not entry:return None
    started=time.monotonic();dispatched=False
    def finish(response,confirmed=False):
        elapsed=round(time.monotonic()-started,3)
        try:
            metric(root,'local_ha',{'route':'handled' if confirmed else 'handled_error','response_type':'action_done' if confirmed else 'error','elapsed_seconds':elapsed,'target_count':1 if dispatched else 0})
            transcript_diagnostic(root,question,{'route':'handled' if confirmed else 'handled_error','response_type':'action_done' if confirmed else 'error','elapsed_seconds':elapsed})
        except (OSError,ValueError,TypeError):logging.warning('[local-music] diagnostic write failed')
        return response
    def tool(client,name,args):
        remaining=10-(time.monotonic()-started)
        if remaining<=0:raise TimeoutError('Music budget exceeded')
        client.timeout=min(4,remaining)
        return unpack(client.rpc('tools/call',{'name':name,'arguments':args}))
    try:
        client=Client(timeout=3)
        tool(client,'ha_get_skill_guide',{'file':'references/device-control.md'})
        if action is not None:
            state_args={'entity_id':entity,'fields':['state']}
            before=tool(client,'ha_get_state',state_args).get('state')
            if before in ('unavailable','unknown') or before is None:
                return finish(say('control_unavailable'))
            if before in ('idle','off') or (action=='pause' and before=='paused'):
                return finish(say('inactive'),confirmed=True)
            dispatched=True
            tool(client,'ha_call_service',{'domain':'media_player','service':'media_stop' if action=='stop' else 'media_pause','entity_id':entity,'wait':False,'result_fields':['entity_id','state']})
            after=tool(client,'ha_get_state',state_args).get('state')
            if after in ('idle','paused','off'):
                return finish(say('stopped' if action=='stop' else 'paused'),confirmed=True)
            return finish(say('control_unconfirmed'))
        found=tool(client,'ha_call_service',{'domain':'music_assistant','service':'search','data':{'config_entry_id':entry,'name':name,'media_type':['artist'],'limit':5},'return_response':True,'wait':False})
        artists=found.get('service_response',{}).get('artists',[])
        exact={a['uri']:a for a in artists if isinstance(a,dict) and isinstance(a.get('uri'),str) and folded(a.get('name',''))==folded(name)}
        if not exact:return None  # Read-only no-match can safely continue to AI.
        if len(exact)!=1:return finish(say('ambiguous'))
        artist=next(iter(exact.values()))
        # Set before dispatch: any ambiguous failure must never fall back to AI.
        dispatched=True
        tool(client,'ha_call_service',{'domain':'music_assistant','service':'play_media','entity_id':entity,'data':{'media_id':artist['uri'],'media_type':'artist','enqueue':'play'},'wait':False,'result_fields':['entity_id','state']})
        state=tool(client,'ha_get_state',{'entity_id':entity,'fields':['state','attributes'],'attribute_keys':['media_artist']})
        if state.get('state')=='playing':
            return finish(say('playing',artist=artist['name']),confirmed=True)
        return finish(say('unconfirmed'))
    except Exception as error:
        logging.warning('[local-music] failed type=%s dispatched=%s seconds=%.3f',type(error).__name__,dispatched,time.monotonic()-started)
        if action is not None:return finish(say('control_error'))
        if dispatched:return finish(say('dispatch_error'))
        return finish(say('search_error'))
