#define WHEEL_INTERFACE_CONFIRMED true
#define WHEEL_MECHANICS_CONFIRMED true
#include "../firmware/WheelController/Controller.cpp"
#include <cassert>
#include <iostream>
void resetTest(){
  fakeMs=100;mode=IDLE;faultReason="";pulse=PulseCore();
  readers[0]=readers[1]=true;lastReader[0]=lastReader[1]=fakeMs;lastPing=fakeMs;
  pins[cfg::STOP]=1;pins[cfg::HOME]=1;pendingOuter=selectedOuter=-1;targetRealm=-1;
  enrollReader=-1;stable=StableTag();Serial.output.clear();
  for(int r=0;r<2;r++){presence[r]=TagPresence();nfcPolls[r]=nfcHits[r]=nfcMisses[r]=0;}
  for(int i=0;i<6;i++)snprintf(tags[1][i],21,"AA%02d",i);
  for(int i=0;i<12;i++)snprintf(tags[0][i],21,"BB%02d",i);
}
void finishMotion(){
  int n=0;
  while(snapshot().busy() && n++<6000000){pulse.heartbeatAge=0;timerTick();}
  assert(!snapshot().busy());
}
ReadEvent readAt(int r,int id,uint32_t time){
  fakeMs=time;ReadEvent e={time,(uint8_t)r,true,{0}};
  if(id>=0)strcpy(e.uid,tags[r][id]);
  return e;
}
void loopFresh(){lastPing=fakeMs;lastReader[0]=lastReader[1]=fakeMs;loop();}
int main(){
  setup();assert(!snapshot().enabled);
  resetTest();pulse.position=1234;home();assert(mode==VERIFY && !pulse.busy() && !pulse.enabled);
  assert(pulse.position==1234); // zero is committed only after fresh A reads
  pins[cfg::HOME]=0; // manual home ignores the switch
  handleRead(readAt(1,0,verifyAt+200));handleRead(readAt(1,0,verifyAt+500));assert(mode==READY && pulse.position==0);
  assert(Serial.output.find("HOME_DONE")!=std::string::npos);
  // Stable outer 1 starts E, distinct outer 2 queues while still moving.
  handleRead(readAt(0,0,1000));handleRead(readAt(0,0,1700));assert(mode==MOVING && targetRealm==4);
  handleRead(readAt(0,1,1900));handleRead(readAt(0,1,2600));assert(pendingOuter==2);
  finishMotion();loopFresh();assert(mode==VERIFY);
  uint32_t t=verifyAt;handleRead(readAt(1,4,t+200));handleRead(readAt(1,4,t+500));assert(mode==READY);
  loopFresh();assert(selectedOuter==2 && targetRealm==4 && mode==VERIFY);
  // A new video SELECT is emitted even though the target realm is unchanged.
  assert(Serial.output.find("\"outer\":2")!=std::string::npos);
  resetTest();mode=READY;selectOuter(3);pins[cfg::STOP]=0;timerTick();assert(!pulse.enabled && pulse.tripped);
  loopFresh();assert(mode==FAULT);pins[cfg::STOP]=1;loopFresh();assert(mode==FAULT);
  command("RESET");assert(mode==IDLE && !pulse.enabled);
  resetTest();mode=READY;readyLastGood=100;fakeMs=4001;loop();assert(mode==FAULT && faultReason=="PC_LINK_LOST");
  resetTest();mode=READY;readers[1]=false;loopFresh();assert(mode==FAULT && faultReason=="NFC_OFFLINE");
  resetTest();targetRealm=2;beginVerify(false);uint32_t start=verifyAt;
  handleRead(readAt(1,1,start+300));fakeMs=start+4000;loopFresh();assert(mode==FAULT && faultReason=="INNER_WRONG_SECTOR");
  resetTest();targetRealm=2;beginVerify(false);fakeMs+=4000;loopFresh();assert(mode==FAULT && faultReason=="INNER_TAG_MISSING");
  resetTest();home();fakeMs+=cfg::VERIFY_MS+1;loopFresh();assert(mode==FAULT && faultReason=="INNER_TAG_MISSING");
  resetTest();pulse.position=1234;home();handleRead(readAt(1,2,verifyAt+200));
  fakeMs=verifyAt+cfg::VERIFY_MS+1;loopFresh();assert(mode==FAULT && faultReason=="INNER_WRONG_SECTOR" && pulse.position==1234);
  resetTest();pins[cfg::STOP]=0;home();assert(mode==IDLE && !pulse.enabled);
  resetTest();mode=MOVING;home();assert(mode==MOVING);
  resetTest();command("ENROLL OUTER 13");assert(enrollReader==-1);
  command("ENROLL INNER C");assert(enrollReader==1 && enrollSlot==2);
  handleRead(readAt(1,3,200));assert(enrollReader==-1);assert(Serial.output.find("DUPLICATE_UID")!=std::string::npos);
  command("ENROLL INNER C");ReadEvent e={300,1,true,"12345678"};fakeMs=300;handleRead(e);
  assert(!strcmp(tags[1][2],"12345678") && enrollReader==-1);
  resetTest();command("JOG 100");assert(mode==JOGGING);finishMotion();loopFresh();assert(mode==IDLE && !pulse.enabled);
  resetTest();mode=READY;targetRealm=0;readyLastGood=100;fakeMs=4000;loopFresh();assert(mode==FAULT && faultReason=="INNER_POSITION_LOST");
  // Reproduce stationary D alternating hit/miss. Display stays, raw misses remain counted.
  resetTest();handleRead(readAt(1,3,200));Serial.output.clear();
  handleRead(readAt(1,-1,350));handleRead(readAt(1,3,500));handleRead(readAt(1,-1,650));
  assert(!strcmp(presence[1].uid,tags[1][3]));assert(Serial.output.find("\"event\":\"TAG\"")==std::string::npos);
  assert(nfcHits[1]==2 && nfcMisses[1]==2);
  handleRead(readAt(1,-1,1301));assert(!presence[1].uid[0]);
  assert(Serial.output.find("\"slot\":0")!=std::string::npos);
  // Switching card publishes its actual UID promptly; task silence expires the cache too.
  resetTest();handleRead(readAt(1,3,200));handleRead(readAt(1,4,300));
  assert(!strcmp(presence[1].uid,tags[1][4]));fakeMs=1101;loopFresh();assert(!presence[1].uid[0]);
  // Short missed polls cannot fabricate arrival. A second fresh target read is required.
  resetTest();targetRealm=3;beginVerify(false);start=verifyAt;
  handleRead(readAt(1,3,start+200));handleRead(readAt(1,-1,start+400));assert(mode==VERIFY && verifyCount==1);
  handleRead(readAt(1,3,start+500));assert(mode==READY);
  resetTest();targetRealm=3;beginVerify(false);start=verifyAt;
  handleRead(readAt(1,3,start+200));
  for(uint32_t dt=400;dt<=3400;dt+=200){handleRead(readAt(1,-1,start+dt));assert(mode==VERIFY);}
  fakeMs=start+3501;loopFresh();assert(mode==FAULT && faultReason=="INNER_TAG_MISSING");
  // A wrong or unknown card breaks target verification immediately.
  resetTest();targetRealm=3;beginVerify(false);start=verifyAt;
  handleRead(readAt(1,3,start+200));handleRead(readAt(1,2,start+400));assert(verifyCount==0);
  handleRead(readAt(1,3,start+500));assert(mode==VERIFY && verifyCount==1);
  fakeMs=start+600;handleRead({fakeMs,1,true,"UNREGISTERED"});assert(verifyCount==0);
  // Stale queued hits cannot pass arrival or refresh health timestamps.
  resetTest();targetRealm=3;beginVerify(false);ReadEvent stale=readAt(1,3,400);
  fakeMs=1400;handleRead(stale);assert(verifyCount==0 && lastReader[1]==100 && nfcPolls[1]==0);
  // Reader offline immediately clears reported presence.
  resetTest();handleRead(readAt(1,3,200));fakeMs=300;handleRead({300,1,false,{0},false});
  assert(!readers[1] && !presence[1].uid[0]);
  // Raw misses, never cached hits, drive the READY watchdog.
  resetTest();mode=READY;targetRealm=3;readyLastGood=100;
  handleRead(readAt(1,3,200));handleRead(readAt(1,-1,500));assert(readyLastGood==200);
  fakeMs=3701;loopFresh();assert(mode==FAULT && faultReason=="INNER_POSITION_LOST");
  // Unregistered outer UID is distinct from a missed poll and breaks stable choice.
  resetTest();mode=READY;targetRealm=0;readyLastGood=100;
  handleRead(readAt(0,0,200));fakeMs=500;handleRead({500,0,true,"UNKNOWN"});
  handleRead(readAt(0,0,850));assert(selectedOuter==-1);
  handleRead(readAt(0,0,1450));assert(selectedOuter==1);
  // Wrapped millis does not clear a recently observed tag.
  TagPresence wrap;assert(wrap.observe("1234",true,UINT32_MAX-100));
  assert(!wrap.observe("",true,200));assert(wrap.observe("",true,800));
  std::cout<<"PASS: NFC missed polls, actual removal, card switching, raw statistics, fresh verification, stale queue, offline, READY watchdog, unknown card, millis wrap\n";
  std::cout<<"PASS: actual firmware state machine under fakes: manual home, dual NFC, pending selection, stop latch, link loss, missing/wrong tags, enrollment, jog\n";
}
