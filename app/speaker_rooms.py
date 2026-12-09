"""HA is the authority for speaker areas; local configuration follows verified readback."""
import time
from pathlib import Path
from panel_data import read_json, atomic_json
from panel_areas import client_ready, areas, tool
from speaker_ha_binding import select_device, area_name

BUSY = {'active', 'starting', 'stopping', 'testing', 'queued', 'restarting', 'address_changed'}

def _devices(speaker, root, client):
    binding = read_json(Path(root)/'device_agent_bindings.json', {}).get(speaker.get('discovery_id'), {})
    if binding.get('ha_device_id'):
        device = tool(client, 'ha_get_device', {'device_id': binding['ha_device_id'], 'detail_level': 'full'}).get('device', {})
        rows = [device]
    elif speaker['driver'] == 'primary':
        from speaker_registry import primary_identity
        entity = primary_identity(root).get('cast_entity_id')
        if not entity:
            raise ValueError('Brak potwierdzonej encji Cast tego głośnika.')
        rows = [tool(client, 'ha_get_device', {'entity_id': entity, 'detail_level': 'full'}).get('device', {})]
    else:
        rows = []
        for offset in range(0, 300, 30):
            page = tool(client, 'ha_get_device', {'integration': 'cast', 'detail_level': 'full', 'limit': 30, 'offset': offset})
            rows.extend(page.get('devices', []))
            if not page.get('has_more'):
                break
        else:
            raise ValueError('Lista urządzeń HA jest niepełna. Spróbuj ponownie.')
    ident = speaker.get('discovery_id')
    if not ident and speaker['driver'] == 'primary' and len(rows) == 1:
        identifiers = [v for k, v in rows[0].get('identifiers', []) if k == 'cast']
        if len(identifiers) == 1:
            ident = identifiers[0]
    device, entity, area = select_device(rows, ident, require_area=False)
    targets = [device]
    if speaker['driver'] == 'primary':
        original = read_json(Path(root).parent/'runtime/speaker_primary.json', {})
        native_id = original.get('ha_policy', {}).get('device_id')
        if native_id and native_id != device['id']:
            native = tool(client, 'ha_get_device', {'device_id': native_id, 'detail_level': 'full'}).get('device', {})
            if native.get('id') != native_id:
                raise ValueError('Nie potwierdzono powiązanego urządzenia Assist w HA.')
            targets.append(native)
    return device, entity, targets

def _version(targets):
    return {d['id']: d.get('area_id') for d in targets}

def _view(speaker, root, client):
    device, entity, targets = _devices(speaker, root, client)
    return {'speaker_id': speaker['speaker_id'], 'area_id': device.get('area_id'),
            'expected': _version(targets), 'areas': areas(client),
            'can_save': speaker['status'] not in BUSY,
            'message': 'Najpierw wyłącz obsługę głośnika, aby zmienić pokój.' if speaker['status'] in BUSY else ''}

def read(speaker_id, root, client=None):
    from speaker_registry import canonical_id
    speaker_id=canonical_id(speaker_id,root)
    from speaker_settings import initialize
    initialize(root)
    from speaker_registry import resolve
    return _view(resolve(speaker_id, root), root, client or client_ready())

def save(speaker_id, area_id, expected, root, client=None):
    from speaker_registry import canonical_id
    speaker_id=canonical_id(speaker_id,root)
    if not isinstance(area_id, str) or not area_id or len(area_id) > 160 or not isinstance(expected, dict):
        raise ValueError('Wybierz istniejący pokój i odśwież jego przypisanie.')
    from speaker_registry import resolve
    from device_onboarding import _LOCK, profile_path
    from speaker_settings import initialize, config_lock, _materialize
    root = Path(root)
    initialize(root)
    # Share the lock with connect/test requests so a device cannot start midway through an edit.
    with _LOCK:
        speaker = resolve(speaker_id, root)
        if speaker['status'] in BUSY:
            raise ValueError('Najpierw wyłącz obsługę głośnika, aby zmienić pokój.')
        if speaker['driver'] != 'primary' and not speaker['profile_ready']:
            raise ValueError('Najpierw kliknij Sprawdź połączenie, aby potwierdzić urządzenie.')
        client = client or client_ready()
        catalog = areas(client)
        if not any(a['id'] == area_id for a in catalog):
            raise ValueError('Pokój nie istnieje w HA. Odśwież listę.')
        room = area_name(area_id, catalog)
        device, entity, targets = _devices(speaker, root, client)
        if expected != _version(targets):
            raise ValueError('Przypisanie zmieniło się w HA. Otwórz ponownie wybór pokoju.')
        # A bounded inverse, without credentials or unrelated HA configuration.
        atomic_json(root.parent/'runtime/speaker_room_previous.json',
                    {'timestamp': time.time(), 'speaker_id': speaker_id, 'areas': expected})
        for target in targets:
            if target.get('area_id') != area_id:
                result = tool(client, 'ha_set_device', {'device_id': target['id'], 'area_id': area_id})
                if result.get('success') is False:
                    raise RuntimeError('HA odrzucił zmianę pokoju. Odśwież przypisanie.')
        # No local success or room override until every HA device confirms the new area.
        after_device, after_entity, after_targets = _devices(speaker, root, client)
        if any(d.get('area_id') != area_id for d in after_targets) or after_device['id'] != device['id'] or after_entity != entity:
            raise RuntimeError('Nie potwierdzono zmiany w HA. Otwórz ponownie wybór pokoju.')
        with config_lock(root):
            if speaker['driver'] == 'primary':
                path = root.parent/'runtime/speaker_primary.json'
                original = read_json(path, {})
                original['voice_device']['room'] = room
                atomic_json(path, original)
                _materialize(root, speaker_id)
            else:
                path = profile_path(root, speaker_id)
                profile = read_json(path, {})
                if profile.get('id') != speaker['discovery_id']:
                    raise ValueError('Profil urządzenia zmienił się. Odśwież panel.')
                bindings_path = root/'device_agent_bindings.json'
                bindings = read_json(bindings_path, {})
                binding = bindings.get(profile['id'], {})
                binding.update(room=room, ha_area_id=area_id, ha_device_id=device['id'],
                               cast_entity_id=entity, expected_mac=profile['mac'])
                bindings[profile['id']] = binding
                atomic_json(bindings_path, bindings)
                profile.update(room=room, agent_available=True)
                profile.pop('standalone',None)
                atomic_json(path, profile)
                _materialize(root, speaker_id, profile=profile)
        return {'ok': True, 'speaker_id': speaker_id, 'room': room, 'area_id': area_id,
                'expected': _version(after_targets)}
