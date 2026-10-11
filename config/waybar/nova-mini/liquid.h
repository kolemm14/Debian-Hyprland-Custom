/* Display-independent Liquid Flow motion. Seconds and logical pixels. */
#ifndef NOVA_LIQUID_H
#define NOVA_LIQUID_H
#include <math.h>
#include <stdbool.h>
typedef enum { HIDDEN, SLIME_APPEARING, MINI_BAR, NOVA_EXPANDING,
               NOVA_FULL, NOVA_COLLAPSING, SLIME_RETRACTING } LiquidState;
static const char *const liquid_names[] = {"HIDDEN", "SLIME_APPEARING", "MINI_BAR",
    "NOVA_EXPANDING", "NOVA_FULL", "NOVA_COLLAPSING", "SLIME_RETRACTING"};
typedef struct { double x, v, start, velocity, target, elapsed, duration; } LiquidMotion;
static inline void liquid_target(LiquidMotion *m, double target, double duration) {
    if (m->target == target && m->duration > 0) return;
    if (m->x == target && m->v == 0) { m->target=target; m->duration=0; return; }
    m->start=m->x; m->velocity=m->v; m->target=target;
    m->elapsed=0; m->duration=duration;
}
/* Hermite retargeting preserves BOTH position and velocity on interruption. */
static inline bool liquid_step(LiquidMotion *m, double dt) {
    m->elapsed+=dt;
    if (m->duration<=0 || m->elapsed>=m->duration) {
        m->x=m->target; m->v=0; return false;
    }
    double t=m->elapsed/m->duration, d=m->duration;
    m->x=(2*t*t*t-3*t*t+1)*m->start+(t*t*t-2*t*t+t)*d*m->velocity+
         (-2*t*t*t+3*t*t)*m->target;
    m->v=((6*t*t-6*t)*m->start+(-6*t*t+6*t)*m->target)/d+
         (3*t*t-4*t+1)*m->velocity;
    return true;
}
typedef struct { double x,v,target,age,wait,duration,amplitude,damping; bool active,rebound; } LiquidSpring;
static inline void liquid_spring_target(LiquidSpring *s,double target,double duration,double wait,double amplitude) {
    if (s->active && s->target==target) return;
    if (s->x==target && s->v==0) { s->target=target; s->active=false; return; }
    double distance=fmax(fabs(target-s->x),.0001);
    double ratio=fmin(.08,fmax(.0001,amplitude/distance));
    double l=log(ratio);
    s->damping=amplitude>0 ? -l/sqrt(9.869604401+l*l) : .999;
    if (s->active) wait=0; /* Never freeze a moving module on reversal. */
    s->target=target; s->age=0; s->wait=wait; s->duration=duration;
    s->amplitude=amplitude; s->active=true; s->rebound=false;
}
/* Exact damped harmonic oscillator; stable even after a missed frame. */
static inline bool liquid_spring_step(LiquidSpring *s,double dt) {
    if (!s->active) return false;
    if (s->wait>0) { double consumed=fmin(dt,s->wait); s->wait-=consumed; dt-=consumed; }
    if (dt<=0) return true;
    s->age+=dt;
    if (s->duration<=0 || s->age>=s->duration) {
        s->x=s->target; s->v=0; s->active=false; return false;
    }
    double z=s->damping;
    double old_v=s->v;
    double w=(s->rebound?18:12)/fmax(.05,s->duration), a=z*w, b=w*sqrt(1-z*z);
    double y=s->x-s->target, c=(s->v+a*y)/b, e=exp(-a*dt);
    double co=cos(b*dt), si=sin(b*dt);
    s->x=s->target+e*(y*co+c*si);
    s->v=e*((-a*y+b*c)*co+(-a*c-b*y)*si);
    /* Keep the bounded first overshoot, then release damping at its turning
     * point. Position/velocity stay continuous; the smaller return is visible. */
    if (!s->rebound && s->amplitude>0 &&
        ((s->x>s->target && old_v>0 && s->v<=0) ||
         (s->x<s->target && old_v<0 && s->v>=0))) {
        s->damping=.40; s->rebound=true;
    }
    return true;
}
static inline LiquidState liquid_state(double show,double spread,bool moving_show,bool moving_spread,int target) {
    if (moving_spread) return target==2 ? NOVA_EXPANDING : NOVA_COLLAPSING;
    if (moving_show) return target ? SLIME_APPEARING : SLIME_RETRACTING;
    if (spread==1) return NOVA_FULL;
    return show==0 ? HIDDEN : MINI_BAR;
}
#endif
