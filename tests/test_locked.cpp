#define WHEEL_INTERFACE_CONFIRMED false
#define WHEEL_MECHANICS_CONFIRMED false
#include "../firmware/WheelController/Controller.cpp"
#include <cassert>
#include <iostream>
int main(){
  setup();assert(!cfg::INTERFACE_CONFIRMED && !cfg::MECHANICS_CONFIRMED);
  command("JOG 100");assert(mode==IDLE && !pulse.enabled);
  command("HOME");assert(mode==IDLE && !pulse.enabled);
  command("ENROLL OUTER 1");assert(enrollReader==0 && enrollSlot==0);
  assert(Serial.output.find("CONFIG_LOCKED")!=std::string::npos);
  std::cout<<"PASS: default hardware gates block motion but allow enrollment\n";
}
