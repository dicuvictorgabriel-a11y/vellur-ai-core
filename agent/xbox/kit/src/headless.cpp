// NOVA Xbox Kit — logging for the headless test host (Linux).
#include <cstdarg>
#include <cstdio>
#include "nova/kit.h"

void nova::log(const char* fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  std::vfprintf(stderr, fmt, ap);
  va_end(ap);
  std::fputc('\n', stderr);
}
