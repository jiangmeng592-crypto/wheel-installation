#pragma once
#include <map>
#include "Arduino.h"
class Preferences {
  std::map<std::string,std::string> items;
public:
  void begin(const char*,bool){}
  String getString(const char*k,const char*d){auto i=items.find(k);return String(i==items.end()?d:i->second.c_str());}
  void putString(const char*k,const char*v){items[k]=v;}
};
