#define WHEEL_INTERFACE_CONFIRMED true
#define WHEEL_MECHANICS_CONFIRMED true
#include "../firmware/WheelController/Controller.cpp"
#include <cassert>
#include <iostream>
int main(){
  setup();
  assert(!strcmp(cfg::INTERFACE_PROFILE,"HS04N_HIGH_TO_NPN_5V"));
  assert(pins[cfg::STEP]==LOW && pins[cfg::DIR]==LOW && pins[cfg::ENA]==HIGH);
  assert(Serial.output.find("\"stepActiveUs\":2000")!=std::string::npos);
  assert(Serial.output.find("2.1.2-manual-home")!=std::string::npos);
  moveRelative(4,cfg::MAX_SPEED);
  assert(pins[cfg::DIR]==LOW);
  pulse.period=40; // 250 Hz, 2 ms active + 2 ms inactive.
  int pulses=0,width=0,off=0;bool active=false;bool seen=false;
  for(int k=0;k<1000 && pulse.busy();++k){
    pulse.heartbeatAge=0;timerTick();
    assert(pins[cfg::ENA]==LOW); // NPN output OFF -> ENA input has no current.
    bool on=pins[cfg::STEP]==HIGH; // NPN sink ON -> PUL input current.
    if(on && !active){++pulses;if(seen)assert(off>=20);off=0;seen=true;}
    if(on)++width;
    if(!on){++off;if(active){assert(width==20);width=0;}}
    active=on;
  }
  assert(pulses==4 && pulse.position==4 && !pulse.busy());
  moveRelative(-4,cfg::MAX_SPEED);assert(pins[cfg::DIR]==HIGH);
  for(int i=0;i<205;i++){pulse.heartbeatAge=0;timerTick();}
  assert(pins[cfg::STEP]==HIGH);
  pins[cfg::STOP]=LOW;timerTick();
  assert(pins[cfg::STEP]==LOW && pins[cfg::ENA]==HIGH && pulse.tripped);
  // A released physical button cannot restart motion; RESET stays disabled.
  loop();assert(mode==FAULT);
  pins[cfg::STOP]=HIGH;command("RESET");timerTick();
  assert(mode==IDLE && pins[cfg::STEP]==LOW && pins[cfg::ENA]==HIGH);
  // Control-loop heartbeat timeout must also stop pulses and request disable.
  moveRelative(100,cfg::JOG_SPEED);pulse.heartbeatAge=5000;timerTick();
  assert(pulse.tripped && pins[cfg::STEP]==LOW && pins[cfg::ENA]==HIGH);
  std::cout<<"PASS: HS-04N GPIO startup, sink-output polarity, 2ms pulses/spacing, direction, STOP disable request\n";
}
