#pragma once
#include "Arduino.h"
using gpio_num_t=int;
inline int gpio_get_level(int p){return pins[p];}
inline void gpio_set_level(int p,int v){pins[p]=v;}
