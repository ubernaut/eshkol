#include <stdint.h>
#include <stdlib.h>
#include <time.h>

#if defined(__linux__)
#include <sys/random.h>
#endif

#if defined(__GLIBC__)
#include <features.h>
#endif

#if defined(__linux__) && (!defined(__GLIBC__) || !__GLIBC_PREREQ(2, 38))
long __isoc23_strtol(const char* nptr, char** endptr, int base) {
    return strtol(nptr, endptr, base);
}

long long __isoc23_strtoll(const char* nptr, char** endptr, int base) {
    return strtoll(nptr, endptr, base);
}

unsigned long long __isoc23_strtoull(const char* nptr, char** endptr, int base) {
    return strtoull(nptr, endptr, base);
}
#endif

#if defined(__linux__) && (!defined(__GLIBC__) || !__GLIBC_PREREQ(2, 36))
unsigned int arc4random(void) {
    unsigned int value = 0;
    if (getrandom(&value, sizeof(value), 0) == (ssize_t)sizeof(value)) {
        return value;
    }

    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    srand((unsigned int)(ts.tv_nsec ^ ts.tv_sec ^ (uintptr_t)&value));
    return (unsigned int)rand();
}
#endif
