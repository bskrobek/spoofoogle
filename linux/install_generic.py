"""Portable Linux service generation and installation. --prepare never writes /etc."""
import argparse,json,os,pwd,re,shlex,shutil,subprocess,sys
from pathlib import Path

def quote(value):
 value=str(value)
 if any(c in value for c in ('\n','\r','\0')):raise ValueError('Invalid service argument')
 return json.dumps(value.replace('%','%%'),ensure_ascii=False)

def render(project,user,home,legacy):
 project=Path(project).resolve();home=Path(home)
 if not re.fullmatch('[a-z_][a-z0-9_-]{0,31}',user):raise ValueError('Invalid service user')
 python=project/'.venv/bin/python';app=project/'app'
 def service(description,script,args='',capabilities='',after='network-online.target mini-update-recovery.service',extra=''):
  command=' '.join(quote(x) for x in (python,'-u','-B',app/script))
  path=':'.join(str(p) for p in (home/'bin',home/'.local/bin',Path('/usr/local/bin'),Path('/usr/bin'),Path('/bin')))
  return f'[Unit]\nDescription={description}\nWants=network-online.target\nRequires=mini-update-recovery.service\nAfter={after}\n\n[Service]\nType=simple\nUser={user}\nWorkingDirectory={str(app).replace('%','%%')}\nEnvironment={quote("HOME="+str(home))}\nEnvironment={quote("PATH="+path)}\nEnvironment=PYTHONDONTWRITEBYTECODE=1\nExecStart={command}{" "+args if args else ""}\nRestart=on-failure\nRestartSec=5\nKillMode=control-group\nTimeoutStopSec=30\nAmbientCapabilities={capabilities}\nCapabilityBoundingSet={capabilities}\nNoNewPrivileges=true\nUMask=0077\n{extra}\n[Install]\nWantedBy=multi-user.target\n'
 units={
  'mini-panel.service':service('Mini local dashboard','panel_server.py','--port 8088'),
  'mini-device-manager.service':service('Mini Gen1 Gen2 device supervisor','device_manager.py',capabilities='CAP_NET_RAW CAP_NET_ADMIN')}
 # The stdlib runner survives replacement of the panel and virtual environment.
 runner=project/'runtime/updates/runner.py'
 base_python=Path(getattr(sys,'_base_executable',sys.executable)).resolve()
 units['mini-update.service']=f'[Unit]\nDescription=Spoofoogle release updater and recovery\nWants=network-online.target\nAfter=network-online.target\n\n[Service]\nType=oneshot\nUser={user}\nWorkingDirectory={str(project).replace("%","%%")}\nEnvironment={quote("HOME="+str(home))}\nEnvironment=PYTHONDONTWRITEBYTECODE=1\nExecStart={quote(base_python)} -B {quote(runner)} --project {quote(project)} worker\nRestart=on-failure\nRestartSec=5\nTimeoutStartSec=45min\nNoNewPrivileges=true\nUMask=0077\n\n[Install]\nWantedBy=multi-user.target\n'
 units['mini-update-recovery.service']=f'[Unit]\nDescription=Spoofoogle interrupted update recovery\nAfter=local-fs.target\nBefore=mini-panel.service mini-device-manager.service mini-voice.service mini-network.service\n\n[Service]\nType=oneshot\nRemainAfterExit=yes\nUser={user}\nWorkingDirectory={str(project).replace("%","%%")}\nEnvironment={quote("HOME="+str(home))}\nEnvironment=PYTHONDONTWRITEBYTECODE=1\nExecStart={quote(base_python)} -B {quote(runner)} --project {quote(project)} recover\nTimeoutStartSec=45min\nNoNewPrivileges=true\nUMask=0077\n\n[Install]\nWantedBy=multi-user.target\n'
 if legacy:
  units['mini-voice.service']=service('Mini compatibility voice transport','offline_bot.py','--port 443 --seconds 0 --playback native --local-connectivity --observe-bootstrap',capabilities='CAP_NET_BIND_SERVICE')
  network=service('Mini compatibility scoped network transport','linux_network.py','--run',capabilities='CAP_NET_RAW CAP_NET_ADMIN',after='mini-voice.service network-online.target')
  network=network.replace('After=mini-voice.service network-online.target','After=mini-voice.service network-online.target\nRequires=mini-voice.service\nBindsTo=mini-voice.service\nPartOf=mini-voice.service').replace('WantedBy=multi-user.target','WantedBy=multi-user.target mini-voice.service')
  units['mini-network.service']=network
 rule='polkit.addRule(function(action, subject) {\n if (action.id === "org.freedesktop.systemd1.manage-units" && subject.user === '+json.dumps(user)+') {\n  var unit=action.lookup("unit"), verb=action.lookup("verb");\n  if ((unit === "mini-voice.service" || unit === "mini-network.service" || unit === "mini-device-manager.service" || unit === "mini-panel.service") && (verb === "start" || verb === "stop" || verb === "restart")) return polkit.Result.YES;\n  if (unit === "mini-update.service" && verb === "start") return polkit.Result.YES;\n }\n});\n'
 return units,rule


def unit_belongs_to(name,text,project):
 """Recognize our exact script and working directory, including updater units."""
 project=Path(project).resolve()
 scripts={'mini-panel.service':'panel_server.py','mini-device-manager.service':'device_manager.py',
          'mini-voice.service':'offline_bot.py','mini-network.service':'linux_network.py'}
 updater=name in ('mini-update.service','mini-update-recovery.service')
 if not updater and name not in scripts:return False
 expected=project/'runtime/updates/runner.py' if updater else project/'app'/scripts[name]
 values={}
 for line in text.splitlines():
  key,sep,value=line.partition('=')
  if sep and key.strip() in ('WorkingDirectory','ExecStart'):values[key.strip()]=value.strip()
 try:command=[part.replace('%%','%') for part in shlex.split(values['ExecStart'])]
 except (KeyError,ValueError):return False
 working=values.get('WorkingDirectory','').replace('%%','%')
 if working.startswith('"') and working.endswith('"'):
  try:working=json.loads(working)
  except ValueError:return False
 if working!=str(project if updater else project/'app') or str(expected) not in command:return False
 if updater:
  position=command.index(str(expected))
  return command[position+1:]==['--project',str(project),'worker' if name=='mini-update.service' else 'recover']
 return True

def prepare(project,user=None,network=None,verify_host=True):
 project=Path(project).resolve();sys.path.insert(0,str(project/'app'))
 from panel_data import read_json,atomic_json
 from network_environment import detect,load,normalize
 if not (project/'app/device_manager.py').is_file():raise ValueError('Not a Mini project')
 user=user or os.environ.get('SUDO_USER') or pwd.getpwuid(project.stat().st_uid).pw_name
 account=pwd.getpwnam(user)
 if account.pw_uid==0:raise ValueError('Choose an unprivileged project owner with --user')
 if project.stat().st_uid!=account.pw_uid or (project/'app').stat().st_uid!=account.pw_uid:raise ValueError('Project and app must be owned by the selected service user')
 if network is None:
  if (project/'app/linux_network.json').exists():
   network=load(project/'app')
   try:
    found=detect(network['interface'])
    if found['local_ip']==network['local_ip']:network['subnet']=found['subnet']
   except (OSError,ValueError,subprocess.SubprocessError):pass
  else:network=detect()
 network=normalize(network)
 if verify_host:
  rows=json.loads(subprocess.check_output(['ip','-j','-4','addr','show','dev',network['interface']],text=True,timeout=4))
  if not any(a.get('local')==network['local_ip'] and a.get('prefixlen')==__import__('ipaddress').ip_network(network['subnet']).prefixlen for row in rows for a in row.get('addr_info',[])):raise ValueError('Configured address/prefix is absent on interface; configure the new host first')
 deployment=read_json(project/'app/deployment.json',{})
 legacy=bool(network.get('mini_ip')) and deployment.get('legacy_primary',True) is not False
 units,rule=render(project,user,account.pw_dir,legacy)
 folder=project/'runtime/generated_services';folder.mkdir(parents=True,exist_ok=True)
 for name,value in units.items():(folder/name).write_text(value,encoding='utf-8')
 (folder/'49-mini-speakers.rules').write_text(rule,encoding='utf-8')
 deployment.update(schema_version=1,service_user=user,project_directory=str(project),service_home=account.pw_dir,legacy_primary=legacy)
 atomic_json(project/'app/linux_network.json',network);atomic_json(project/'app/deployment.json',deployment)
 if os.geteuid()==0:
  for path in [project/'runtime',folder,*folder.iterdir(),project/'app/linux_network.json',project/'app/deployment.json']:
   os.chown(path,account.pw_uid,account.pw_gid)
 return units,folder,deployment

def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--project',type=Path,default=Path(__file__).resolve().parents[1]);parser.add_argument('--user')
 parser.add_argument('--component',choices=('voice','panel','manager'),default='manager');parser.add_argument('--prepare',action='store_true')
 parser.add_argument('--interface');parser.add_argument('--local-ip');parser.add_argument('--subnet');parser.add_argument('--router-ip');parser.add_argument('--router-mac')
 args=parser.parse_args();project=args.project.resolve();network=None
 if not (project/'app/device_manager.py').is_file():parser.error('Not a Mini project')
 if any((args.local_ip,args.subnet,args.router_ip,args.router_mac)):
  if not all((args.interface,args.local_ip,args.subnet,args.router_ip,args.router_mac)):parser.error('Provide all five network parameters')
  sys.path.insert(0,str(project/'app'));from panel_data import read_json
  network={**read_json(project/'app/linux_network.json',{}),'interface':args.interface,'local_ip':args.local_ip,'subnet':args.subnet,'router_ip':args.router_ip,'router_mac':args.router_mac}
 elif args.interface:
  sys.path.insert(0,str(project/'app'));from network_environment import detect
  network=detect(args.interface)
 if not args.prepare and os.geteuid()!=0:parser.error('Run with sudo, or use --prepare')
 if not args.prepare:
  backup=project/'runtime/migration_backup';backup.mkdir(parents=True,exist_ok=True);backup.chmod(0o700)
  owner=pwd.getpwuid(project.stat().st_uid)
  for name in ('linux_network.json','deployment.json','voice_device.json','device_agent_bindings.json'):
   source=project/'app'/name;target=backup/name
   if source.exists() and not target.exists():
    if not source.resolve().is_relative_to(project):raise ValueError('Config backup source is outside the project')
    shutil.copy2(source,target);target.chmod(0o600);os.chown(target,owner.pw_uid,owner.pw_gid)
  os.chown(backup,owner.pw_uid,owner.pw_gid)
 units,folder,deployment=prepare(project,args.user,network)
 if not args.prepare and args.component=='manager':
  from release_updates import record_install
  updates=project/'runtime/updates';updates.mkdir(parents=True,exist_ok=True,mode=0o700)
  shutil.copyfile(project/'app/release_updates.py',updates/'runner.py')
  record_install(project)
  account=pwd.getpwnam(deployment['service_user'])
  for item in (updates,updates/'runner.py',updates/'installed.json'):
   os.chown(item,account.pw_uid,account.pw_gid)
 if args.prepare:print(json.dumps({'generated':str(folder),'deployment':deployment},ensure_ascii=False));return
 if not (project/'.venv/bin/python').is_file():raise ValueError('Create the project virtual environment first')
 if args.component in ('panel','manager') and not (project/'runtime/panel_auth.json').is_file():raise ValueError('Set the panel password as the service user before installation')
 selected=list(units) if args.component=='manager' else [n for n in units if n in (('mini-voice.service','mini-network.service') if args.component=='voice' else ('mini-panel.service',))]
 if not selected:raise ValueError('No compatibility voice profile; install the manager and add speakers from the panel')
 for name in selected:
  target=Path('/etc/systemd/system')/name
  if target.exists() and not unit_belongs_to(name,target.read_text(encoding='utf-8'),project):raise ValueError('Existing Mini unit belongs to another installation: '+name)
 for name in selected:
  target=Path('/etc/systemd/system')/name
  if target.exists():
   old=target.read_text(encoding='utf-8')
   if not unit_belongs_to(name,old,project):raise ValueError('Existing Mini unit belongs to another installation: '+name)
   shutil.copy2(target,target.with_suffix('.service.previous'))
  shutil.copyfile(folder/name,target);target.chmod(0o644)
 if args.component=='manager':
  target=Path('/etc/polkit-1/rules.d/49-mini-speakers.rules');target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(folder/target.name,target);target.chmod(0o644)
 def systemctl(*values):subprocess.run(['/usr/bin/systemctl',*values],check=True)
 systemctl('daemon-reload')
 if args.component=='voice':systemctl('enable','--now','mini-voice.service')
 elif args.component=='panel':systemctl('enable','mini-panel.service');systemctl('restart','mini-panel.service')
 else:
  if deployment['legacy_primary']:
   systemctl('enable','mini-voice.service','mini-network.service')
   if deployment.get('legacy_primary_enabled',True):systemctl('restart','mini-voice.service','mini-network.service')
   else:systemctl('stop','mini-network.service','mini-voice.service')
  else:
   for name in ('mini-network.service','mini-voice.service'):
    target=Path('/etc/systemd/system')/name
    if target.exists() and unit_belongs_to(name,target.read_text(encoding='utf-8'),project):systemctl('disable','--now',name)
  systemctl('enable','mini-update-recovery.service','mini-device-manager.service','mini-panel.service')
  systemctl('start','mini-update-recovery.service')
  marker=project/'runtime/updates/service-installed';marker.write_text('1',encoding='ascii')
  os.chown(marker,account.pw_uid,account.pw_gid)
  systemctl('restart','mini-device-manager.service','mini-panel.service')
 print('Portable services installed. Selected speaker profiles resume through the device manager.')
 if os.geteuid()==0:
  account=pwd.getpwnam(deployment['service_user'])
  for path in [project/'app/linux_network.json',project/'app/deployment.json']:os.chown(path,account.pw_uid,account.pw_gid)

if __name__=='__main__':main()
