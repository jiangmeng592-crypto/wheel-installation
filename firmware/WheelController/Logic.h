#pragma once
#include <stdint.h>
#include <string.h>
#include "Config.h"
inline int realmFor(int outer) {
  static const int map[12]={4,4,1,1,0,0,2,2,5,5,3,3};
  return outer>=1 && outer<=12 ? map[outer-1] : -1;
}
inline int normalized(int p) { int n=p%cfg::REV; return n<0?n+cfg::REV:n; }
inline int phase(int realm) { return (cfg::REV*realm+3)/6; }
inline int nearestDelta(int pos,int realm) {
  int d=normalized(phase(realm)-normalized(pos));
  if(d>cfg::REV/2) d-=cfg::REV;
  return d;
}
// Called under a critical section in firmware; no dynamic allocation or hardware dependencies.
struct PulseCore {
  int32_t position=0, remaining=0;
  int direction=1, period=100, until=0, width=0;
  uint32_t heartbeatAge=0;
  bool active=false, enabled=false, tripped=false;
  bool busy() const { return remaining>0 || active; }
  void halt(bool trip=false) {
    remaining=0; active=false; width=0; enabled=false; tripped=tripped||trip;
  }
  void begin(int delta,int ticks) {
    direction=delta<0?-1:1; remaining=delta<0?-delta:delta;
    period=ticks; until=200; width=0; active=false; enabled=true; heartbeatAge=0;
  }
  void tick(bool stop,bool alarm) {
    if(stop || alarm || (enabled && ++heartbeatAge>5000)) {halt(true);return;}
    if(tripped || !enabled) return;
    if(active && --width<=0) active=false;
    if(remaining<=0) return;
    if(--until<=0) {
      active=true; width=cfg::PULSE_TICKS; until=period;
      position+=direction; --remaining;
    }
  }
};
struct StableTag {
  int candidate=-1, accepted=-1;
  uint32_t first=0,last=0;
  // No read breaks continuity only after bounded gap, to tolerate occasional missed polls.
  int observe(int id,uint32_t now) {
    if(id<0) {if(now-last>cfg::TAG_GAP_MS) candidate=-1;return -1;}
    if(id!=candidate || now-last>cfg::TAG_GAP_MS){candidate=id;first=now;}
    last=now;
    if(now-first>=cfg::OUTER_STABLE_MS && id!=accepted){accepted=id;return id;}
    return -1;
  }
};
// Display-only presence filter. Never feed the cached UID to motion verification.
struct TagPresence {
  char uid[21]={0};
  uint32_t lastSeen=0;
  bool observe(const char *sample,bool ready,uint32_t now) {
    if(ready && sample[0]) {
      lastSeen=now;
      if(!strcmp(uid,sample))return false;
      strcpy(uid,sample);return true;
    }
    if(uid[0] && (!ready || now-lastSeen>cfg::TAG_GAP_MS)) {
      uid[0]=0;return true;
    }
    return false;
  }
};
