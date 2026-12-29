import math,time
from modops_shared import (
    _E_OV, ap_d, ga, geq, gfl, gis, gseq, is_dict, is_int, is_list, is_seq, lge, llt, mk, nall, ndict,
)
_NON_MSGBOX=('book_menu_open','inventory_menu_open','magic_menu_open','map_menu_open','stats_menu_open',
 'journal_menu_open','container_menu_open','dialogue_menu_open','crafting_menu_open','wait_menu_open')
def _is_msgbox_block(reply):
 if ndict(reply)or reply.get('menu_blocked')is not True or nall((gis(reply, k) for k in('ok','ready','protected'))):return False
 if any(gis(reply, k) for k in _NON_MSGBOX)or any(m!='MessageBoxMenu' for m in(gseq(reply, 'open_menus'))):return False
 return gis(reply,
         'messagebox_open') or(reply.get('messagebox_open')is not False and all(gfl(reply, k) for k in _NON_MSGBOX)and is_list(reply.get('open_menus')))
def await_action_startup_quiet(*,read_log_stamp,probe_state,valid_state,guard,health_check,clock=None,sleep=None,min_settle_s=25.0,quiet_s=10.0,max_wait_s=155.0,max_reply_s=0.9,fast_samples=4,sample_interval_s=1.0,background_log_rate_bps=2048.0,passive_focus_return_s=0.0,recover_combat=None,combat_recovery_after_s=12.0,combat_recovery_cooldown_s=25.0,max_combat_recoveries=3,recover_menu=None,menu_recovery_cooldown_s=5.0,max_menu_recoveries=5):
 clock,sleep= (clock or time.monotonic,sleep or time.sleep)
 started=clock()
 prior_stamp=prior_change_at=quiet_since=last_combat_recovery_at=last_menu_recovery_at=last_reply=last_error=None
 consecutive=combat_streak=menu_streak=0
 samples = []
 focus_pauses = []
 combat_recoveries = []
 menu_recoveries = []
 status = 'UNVERIFIED'
 reason = 'STARTUP_QUIET_DEADLINE'
 focus_loss_reason=lambda exc,fallback:'OWNER_FOREGROUND_INPUT' if type(exc).__name__=='ForegroundLost' and ga(exc, 'owner_input_at_loss')is True else fallback
 def recover_focus(exc):
  nonlocal last_error,reason,consecutive,quiet_since
  if passive_focus_return_s<=0 or type(exc).__name__!='ForegroundLost' or ga(exc, 'owner_input_at_loss')is not False:return False
  from_t,until,consecutive= (clock(),min(started+max_wait_s,clock() +passive_focus_return_s),0)
  while clock() <until:
   if health_check():
    reason='GAME_HEALTH_FAILED'
    return False
   try:guard()
   except Exception as again:
    if type(again).__name__!='ForegroundLost':
     last_error = type(again).__name__
     reason = 'HEALTH_OR_FOREGROUND_UNVERIFIED'
     return False
   else:
    quiet_since=clock()
    ap_d(focus_pauses, 'from_s duration_s result', round(from_t-started,3), round(clock() -from_t,3), 'PASSIVE_RETURN')
    return True
   sleep(min(0.25,until-clock()))
  reason='FOREGROUND_NOT_RESTORED'
  ap_d(focus_pauses, 'from_s duration_s result', round(from_t-started,3), round(clock() -from_t,3), reason)
  return False
 while clock() -started<max_wait_s:
  try:
   if health_check():
    reason='GAME_HEALTH_FAILED'
    break
   guard()
  except Exception as exc:
   last_error=type(exc).__name__
   if recover_focus(exc):continue
   if reason not in('FOREGROUND_NOT_RESTORED','GAME_HEALTH_FAILED'):reason=focus_loss_reason(exc,'HEALTH_OR_FOREGROUND_UNVERIFIED')
   break
  try:stamp=read_log_stamp()
  except _E_OV as exc:
   reason = 'PAPYRUS_LOG_UNAVAILABLE'
   last_error = type(exc).__name__
   break
  if stamp is None:
   reason='PAPYRUS_LOG_UNAVAILABLE'
   break
  log_bps = None
  log_burst = False
  if prior_stamp!=stamp:
   now = clock()
   log_burst = True
   if is_seq(stamp)and is_seq(prior_stamp)and(lge(stamp, 2))and(lge(prior_stamp,
           2))and(is_int(stamp[1]))and(is_int(prior_stamp[1]))and(prior_change_at is not None):
    delta=stamp[1] -prior_stamp[1]
    log_bps=round(delta/max(0.001,now-prior_change_at),1)
    log_burst=delta<0 or log_bps>background_log_rate_bps
   prior_stamp = stamp
   prior_change_at = now
   if log_burst:quiet_since,consecutive= (now,0)
  t0 = clock()
  reply = None
  try:
   reply=probe_state()
   latency=clock() -t0
   allowed=bool(valid_state(reply))and math.isfinite(latency)and(latency<=max_reply_s)
  except Exception as exc:
   latency = clock() -t0
   allowed = False
   last_error = type(exc).__name__
   if last_error=='ForegroundLost':
    if recover_focus(exc):continue
    if reason not in('FOREGROUND_NOT_RESTORED','GAME_HEALTH_FAILED'):reason=focus_loss_reason(exc,'NATIVE_PREFLIGHT_ABORTED')
    break
   if last_error=='ActionQAError':
    reason='NATIVE_PREFLIGHT_ABORTED'
    break
  last_reply=reply
  consecutive=consecutive+1 if allowed else 0
  if quiet_since is None and allowed:quiet_since=clock()
  elapsed = clock() -started
  quiet_elapsed = max(0.0,clock() -quiet_since)if quiet_since is not None else 0.0
  samples.append(mk('t_s latency_s native_fast_ready quiet_s consecutive_fast papyrus_rate_bytes_s papyrus_startup_burst', round(elapsed,3),
          round(latency,3), allowed, round(quiet_elapsed,3), consecutive, log_bps, log_burst))
  combat_streak=combat_streak+1 if is_dict(reply)and gis(reply, 'in_combat') else 0
  menu_streak=menu_streak+1 if _is_msgbox_block(reply)else 0
  if recover_menu is not None and menu_streak>=3 and llt(menu_recoveries,
          max_menu_recoveries) and(last_menu_recovery_at is None
                  or clock()-last_menu_recovery_at>=menu_recovery_cooldown_s)and(max_wait_s-(clock()-started))>(1.0+quiet_s):
   last_menu_recovery_at=clock()
   try:
    guard()
    recover_menu(len(menu_recoveries)+1)
    sleep(min(1.0,max(0.0,max_wait_s-(clock()-started))))
    rec=probe_state()
    if ndict(rec)or rec.get('ok')is not True:
     reason='GAME_HEALTH_FAILED' if health_check()else 'MENU_RECOVERY_UNVERIFIED'
     break
    last_reply=rec
    valid_state(rec)
    menu_recoveries.append({'t_s':round(clock()-started,3),'menu_blocked_after':rec.get('menu_blocked')})
    consecutive = 0
    menu_streak = 0
    quiet_since = None
   except Exception as exc:
    if type(exc).__name__=='ForegroundLost':
     if recover_focus(exc):
      consecutive = menu_streak = 0
      continue
     last_error=last_error or type(exc).__name__
     if reason not in('FOREGROUND_NOT_RESTORED','GAME_HEALTH_FAILED','HEALTH_OR_FOREGROUND_UNVERIFIED'):reason=focus_loss_reason(exc,'MENU_RECOVERY_UNVERIFIED')
     break
    last_error = type(exc).__name__
    reason = 'GAME_HEALTH_FAILED' if health_check()else 'MENU_RECOVERY_UNVERIFIED'
    break
  if recover_combat is not None and combat_streak>=3 and(elapsed>=combat_recovery_after_s)and(llt(combat_recoveries,
          max_combat_recoveries))and(last_combat_recovery_at is None
                  or clock() -last_combat_recovery_at>=combat_recovery_cooldown_s)and is_dict(reply)and all((gis(reply, k) for k in('ok','ready',
                          'protected')))and(gfl(reply, 'menu_blocked')):
   last_combat_recovery_at=clock()
   try:
    guard()
    rec=recover_combat()
    accepted=is_dict(rec)and geq(rec, 'command', 'combat_quiet') and all((gis(rec, k) for k in('ok','ready','protected')))
    ap_d(combat_recoveries, 't_s accepted in_combat_after_request', round(clock() -started,3), accepted, rec.get('in_combat')if is_dict(rec)else None)
    if not accepted:
     reason='COMBAT_QUIET_REFUSED'
     break
    consecutive = 0
    combat_streak = 0
    quiet_since = clock()
   except Exception as exc:
    last_error = type(exc).__name__
    reason = 'COMBAT_QUIET_TRANSPORT_UNVERIFIED'
    break
  if elapsed>=min_settle_s and quiet_elapsed>=quiet_s and(consecutive>=fast_samples):
   status = 'PASS'
   reason = 'STARTUP_BURST_QUIET_AND_NATIVE_FAST_READY'
   break
  remaining=max_wait_s- (clock() -started)
  if remaining>0:
   need=max(min_settle_s-elapsed,quiet_s-quiet_elapsed)if quiet_since is not None and consecutive>=fast_samples else sample_interval_s
   sleep(min(sample_interval_s,remaining,need)if need>0 else min(sample_interval_s,remaining))
 if status!='PASS' and reason=='STARTUP_QUIET_DEADLINE':
  if menu_recoveries and is_dict(last_reply)and gis(last_reply, 'menu_blocked'):reason='MENU_QUIET_NOT_VERIFIED'
  elif combat_recoveries:reason='COMBAT_QUIET_NOT_VERIFIED' if is_dict(last_reply)and gis(last_reply, 'in_combat') else 'POST_COMBAT_NATIVE_STATE_UNVERIFIED'
  elif menu_recoveries:reason='POST_MENU_NATIVE_STATE_UNVERIFIED'
 return{'status':status,'reason':reason,'elapsed_s':round(clock() -started,3),
         'requirements': mk('min_settle_s quiet_s max_wait_s max_reply_s fast_samples background_log_rate_bps passive_focus_return_s', min_settle_s,
                 quiet_s, max_wait_s, max_reply_s, fast_samples, background_log_rate_bps, passive_focus_return_s),'last_error':last_error,
                     'samples':samples[-80:],'sample_count':len(samples),'focus_pauses':focus_pauses,'combat_recoveries':combat_recoveries,
                        **({'menu_recoveries':menu_recoveries}if menu_recoveries else{})}
