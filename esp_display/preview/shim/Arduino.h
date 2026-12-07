#pragma once
#include <string>
#include <cstring>
#include <cstdlib>
#include <cctype>
#include <cstdint>
#define PROGMEM
#define memcpy_P memcpy
#define pgm_read_byte(p) (*(const uint8_t*)(p))
extern unsigned long fakeMillis;
inline unsigned long millis(){return fakeMillis;}
class String { public: std::string s;
 String(){} String(const char*c):s(c){} String(const std::string&x):s(x){}
 unsigned length()const{return s.size();} const char*c_str()const{return s.c_str();}
 char operator[](unsigned i)const{return s[i];}
 String substring(unsigned a)const{return s.substr(a);} String substring(unsigned a,unsigned b)const{return s.substr(a,b-a);}
 void remove(unsigned i){s.erase(i);} long toInt()const{return atol(s.c_str());}
 void toUpperCase(){for(auto&c:s)c=toupper((unsigned char)c);}
 bool operator==(const char*o)const{return s==o;} bool operator==(const String&o)const{return s==o.s;}
 String operator+(const char*o)const{return s+o;} String operator+(const String&o)const{return s+o.s;}
 String& operator+=(const char*o){s+=o;return *this;} String& operator+=(char c){s+=c;return *this;}
};
