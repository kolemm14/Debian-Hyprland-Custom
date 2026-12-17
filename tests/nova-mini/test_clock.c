#include "../../config/waybar/nova-mini/module.c"
#include <assert.h>
int main(void) {
    g_setenv("TZ","UTC",TRUE);
    clock_start();
    assert(clock_fd>=0);
    time_t now=time(NULL);struct tm local;localtime_r(&now,&local);
    char expected[6];strftime(expected,sizeof(expected),"%H:%M",&local);
    assert(!strcmp(clock_text,expected));
    struct itimerspec alarm;assert(timerfd_gettime(clock_fd,&alarm)==0);
    assert(alarm.it_value.tv_sec>=0&&alarm.it_value.tv_sec<=60);
    gint64 changed=clock_changed;clock_update();assert(clock_changed==changed);
    char previous[6];memcpy(previous,clock_text,6);
    g_setenv("TZ","UTC-2",TRUE);clock_update();
    assert(strcmp(previous,clock_text));assert(!strcmp(previous,clock_old));
    assert(clock_progress(clock_changed)==0);
    assert(clock_progress(clock_changed+110000)==.5);
    assert(clock_progress(clock_changed+220000)==1);
    reduced=TRUE;assert(clock_progress(clock_changed)==1);
    clock_stop();assert(clock_fd==-1&&!clock_source&&!clock_frame);
    puts("PASS local 24h time, timezone correction, minute deadline, 220ms transition, reduced motion, cleanup");
}
