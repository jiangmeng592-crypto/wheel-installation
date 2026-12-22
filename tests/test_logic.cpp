#include "../firmware/WheelController/Logic.h"
#include <cassert>
#include <iostream>
int main(){
  int expected[]={4,4,1,1,0,0,2,2,5,5,3,3};
  for(int n=1;n<=12;n++)assert(realmFor(n)==expected[n-1]);
  assert(realmFor(0)==-1 && realmFor(13)==-1);
  for(int p=-cfg::REV;p<2*cfg::REV;p++)for(int r=0;r<6;r++){
    int d=nearestDelta(p,r);assert(d>=-cfg::REV/2 && d<=cfg::REV/2);
    assert(normalized(p+d)==phase(r));
  }
  assert(phase(5)==11333);
  for(int d: {-3200,-1,0,1,2267,6800}){
    PulseCore p;p.begin(d,40);int count=0,high=0;bool last=false;
    for(int k=0;k<300000 && p.busy();k++){
      p.heartbeatAge=0;p.tick(false,false);
      if(p.active && !last)++count;
      if(p.active)++high;
      if(!p.active && last){assert(high==cfg::PULSE_TICKS);high=0;}
      last=p.active;
    }
    assert(!p.busy());assert(p.position==d);assert(count==(d<0?-d:d));
  }
  PulseCore p;p.begin(100,40);p.tick(true,false);assert(!p.enabled && !p.busy() && p.tripped);
  PulseCore q;q.begin(100,40);for(int i=0;i<5002;i++)q.tick(false,false);assert(q.tripped);
  PulseCore a;a.begin(100,40);a.tick(false,true);assert(a.tripped);
  StableTag s;assert(s.observe(1,100)==-1);assert(s.observe(1,700)==1);
  assert(s.observe(1,1400)==-1);assert(s.observe(2,1500)==-1);assert(s.observe(2,2100)==2);
  StableTag gap;gap.observe(3,0);gap.observe(-1,900);assert(gap.observe(3,1000)==-1);
  assert(gap.observe(3,1600)==3);
  std::cout<<"PASS: mapping, 244800 nearest-path cases, pulse count/width, STOP/alarm/watchdog, stable tags\n";
}
