import time
from modops_worldqa import _adjust_camera_pitch,_qa_step_guard,qa_input_ready
from modops_shared import (
    gnum, is_dict, is_num, gfl, gin, gis, gok, mk, veq, vin, vne, nany, ndict, vapp, nall,
)
EXTRA_BUDGET_S = 95
FOCUS_WAIT_S = 20
HEALING_ATTEMPTS = 3
HEALING_SAMPLES = 12
def run_extra(sender,native,capture, *,health_check,window_state,clock=time.monotonic,sleep=time.sleep,trace=None):
 started=clock()
 result= mk('status groups budget_s reason', 'UNVERIFIED', [], EXTRA_BUDGET_S, 'NOT_STARTED')
 checked=lambda:_qa_step_guard(sender,started,EXTRA_BUDGET_S,FOCUS_WAIT_S,health_check,window_state,clock,sleep,lambda:TimeoutError('EXTRA_ACTION_BUDGET'))
 def verdict(ok, ok_reason, bad_reason, **extra): return {**extra, 'status': 'PASS' if ok else 'UNVERIFIED', 'reason': ok_reason if ok else bad_reason}
 def state(command='state'):
  checked()
  reply=native.request(command,guard=sender.guard)
  for retry in range(4 if command!='state' else 0):
   if ndict(reply)or gis(reply, 'ok') or reply.get('in_combat')is not True:break
   native.request('combat_quiet',guard=sender.guard)
   if retry:
    checked()
    sleep(0.4)
   reply=native.request(command,guard=sender.guard)
  if ndict(reply)or reply.get('ok')is not True or reply.get('ready')is not True:raise RuntimeError('NATIVE_STATE_UNVERIFIED')
  return reply
 def view(name):
  checked()
  row=capture('action-'+name)
  return row.get('path')if is_dict(row)else None
 def await_native(command,required, *,timeout_s=3.5):
  current = state(command)
  until = min(started+EXTRA_BUDGET_S,clock() +timeout_s)
  while clock() <until and(nall((gis(current, name) for name in required))):
   sleep(0.18)
   current=state()
  return current
 def bow():
  beginning=state()
  target=beginning.get('pitch')
  equipped=await_native('bow', ('bow_right','arrow_current'))
  if equipped.get('bow_right')is not True or equipped.get('arrow_current')is not True:return verdict(False,'','NATIVE_BOW_EQUIPMENT_UNVERIFIED')
  if gfl(beginning, 'weapon_drawn'):
   outage=state().get('ready_weapon_input_enabled')is not True
   if outage and await_native('state', ('ready_weapon_input_enabled',),timeout_s=16.0).get('ready_weapon_input_enabled')is not True:return verdict(False,'','BOW_READY_WEAPON_PERMISSION_UNVERIFIED')
   if outage:sleep(1.2)
   for _ in range(3 if outage else 1):
    sender.key('R')
    if gis(await_native('state', ('weapon_drawn',)), 'weapon_drawn'):break
   else:return verdict(False,'','BOW_NOT_DRAWN')
  elif await_native('state', ('weapon_drawn',)).get('weapon_drawn')is not True:return verdict(False,'','BOW_NOT_DRAWN')
  for _ in range(5):
   cur=state()
   if gok(cur, 'pitch') and gfl(cur, 'aim_actor') and(gis(cur, 'aim_known')):break
   sender.mouse(0, -1500,steps=8)
  else:return verdict(False,'','SAFE_BOW_AIM_UNVERIFIED')
  observations = []
  shots = lambda reading:gnum(reading, 'bow_fire_events')
  def watch(done,polls,pause):
   for _ in range(polls):
    observations.append(state())
    if done(observations[-1]):return True
    sleep(pause)
   return False
  try:
   for attempt in range(3):
    watch(qa_input_ready,20,0.15)  # a press right after the draw cancels the nock
    fired=shots(observations[-1])
    sender.button('left',1400,during=lambda:watch(lambda reading:(gnum(reading, 'attack_state')) >0,8,0.1),first_ms=350)
    if exercised:=watch(lambda reading:shots(reading) >fired or gin(reading, 'attack_state', (11,12,13,14)),8,0.12):break  # releasing, released, follow-through
  finally:_adjust_camera_pitch(target,state,lambda step:sender.mouse(0,step,steps=2),err_cls=RuntimeError,bad_target='PITCH_TARGET_UNKNOWN',bad_pitch='PITCH_UNKNOWN',bad_reset='PITCH_NOT_LEVEL')
  screen=view('bow_shot')
  return verdict(bool(exercised and screen),'BOW_STATE_AND_FRAME','NATIVE_BOW_RELEASE_UNVERIFIED',observed=observations,screenshot=screen)
 def healing():
  if await_native('healing', ('healing_left',)).get('healing_left')is not True:return verdict(False,'','NATIVE_HEALING_EQUIPMENT_UNVERIFIED')
  sleep(0.5)
  mp0 = state().get('magicka_current')
  observations = []
  cast = False
  for attempt in range(HEALING_ATTEMPTS):
   if attempt:
    if await_native('healing', ('healing_left',)).get('healing_left')is not True:break
    sleep(0.3)
   def sample():
    nonlocal cast
    for _ in range(HEALING_SAMPLES):
     reading=state()
     observations.append(reading)
     if gis(reading, 'casting_healing'):
      mp1 = reading.get('magicka_current')
      if not (is_num(mp0) and is_num(mp1)) or mp1 < mp0 or (gnum(reading, 'spell_cast_events')) > 0:
       cast=True
       return
     sleep(0.08)
   sender.button('right',1400,during=sample,first_ms=120)
   if cast:break
  screen=view('healing')
  return verdict(bool(cast and screen),'HEALING_NATIVE_CAST','HEALING_CAST_UNVERIFIED',attempts=attempt+1,observed=observations[-HEALING_SAMPLES*2:],screenshot=screen)
 def sneak():
  if state().get('sneaking')is not False:return verdict(False,'','SNEAK_INITIAL_STATE_UNVERIFIED')
  try:
   sender.key('LCtrl')
   active = state()
   screen = view('sneak')
  finally:sender.key('LCtrl')
  restored=state()
  return verdict(bool(gis(active, 'sneaking') and gfl(restored, 'sneaking') and screen),'SNEAK_TRUE_FALSE_NATIVE','SNEAK_STATE_UNVERIFIED',
          active=active.get('sneaking'),restored=restored.get('sneaking'),screenshot=screen)
 def activate():
  checked()
  reply=native.request('activate',guard=sender.guard)
  if ndict(reply)or reply.get('ready')is not True:raise RuntimeError('NATIVE_STATE_UNVERIFIED')
  if reply.get('ok')is not True:return verdict(False,'','NATIVE_DOOR_OR_CONTAINER_NOT_TARGETED')
  if nany(((sleep(0.25),gis(state(), 'container_menu_open'))[1]for _ in range(16))):return verdict(False,'','ACTIVATE_MENU_NOT_OPEN')
  sleep(0.3)
  screen=view('activate')
  if any(((sender.key('Escape'),sleep(0.3), gfl(now:=state(), 'container_menu_open') and gfl(now,
          'menu_blocked'))[2]for _ in range(4))):return verdict(bool(screen),'ACTIVATE_CONTAINER_OPENED_AND_CLOSED_NATIVE',
                  'ACTIVATE_SCREENSHOT_MISSING',screenshot=screen)
  raise RuntimeError('ACTIVATE_CLOSE_UNVERIFIED')
 def flag_probe(cmd,flag,ok_reason,bad_reason,keep=False):
  reply=await_native(cmd, (flag,))
  ok=gis(reply, flag)
  return verdict(ok,ok_reason,bad_reason, **({flag:True if keep=='true_only' else reply.get(flag)}if keep and(ok or keep is True)else{}))
 specs= (('bow_shot',bow), ('restoration_healing',healing), ('sneak',sneak), ('shout',lambda:flag_probe('shout','shout_equipped','SHOUT_TAUGHT_AND_EQUIPPED_NATIVE','NATIVE_SHOUT_NOT_EQUIPPED','true_only')), ('activate_door_or_container',activate), ('equip_from_inventory',lambda:flag_probe('equip','shield_worn','EQUIP_SHIELD_NATIVE_READBACK','NATIVE_INVENTORY_SELECTION_NOT_PROVEN',True)), ('book_prep',lambda:flag_probe('book','book_available','BOOK_READY_IN_INVENTORY','NATIVE_BOOK_NOT_AVAILABLE')))
 for name,fn in specs:
  group= {'name':name,'status':'UNVERIFIED','reason':'NOT_RUN'}
  vapp(result, 'groups', group)
  try:
   group.update(fn())
   group.setdefault('status','UNVERIFIED')
  except Exception as exc:group.update(status='UNVERIFIED',reason=f'{type(exc).__name__}:{str(exc)[:90]}')
 result['elapsed_s'],result['exceptions'] = (round(clock() -started,3), [])
 allowed= {'shout': {'NATIVE_SHOUT_NOT_EQUIPPED','NATIVE_SAFE_SHOUT_TARGET_UNVERIFIED'},'activate_door_or_container': {'NATIVE_DOOR_OR_CONTAINER_NOT_TARGETED'},'equip_from_inventory': {'NATIVE_INVENTORY_SELECTION_NOT_PROVEN'}}
 for group in result['groups']:
  if vin(group, 'name', allowed) and veq(group, 'status', 'UNVERIFIED') and(vin(group, 'reason', allowed[group['name']])):
   group.update(status='NATIVE_UNAVAILABLE',native_reason=group['reason'])
   vapp(result, 'exceptions', {'name':group['name'],'native_reason':group['reason']})
 if all((vin(g, 'status', ('PASS','NATIVE_UNAVAILABLE'))for g in result['groups']if vne(g, 'name',
         'book_prep'))):result.update(status='PASS_WITH_NATIVE_EXCEPTIONS' if result['exceptions']else 'PASS',
                 reason='DOCUMENTED_NATIVE_LIMITATIONS' if result['exceptions']else 'ALL_EXTRA_SAMPLES_NATIVE_PASS')
 else:result.update(status='UNVERIFIED',reason='EXTRA_CATEGORY_UNVERIFIED')
 return result
