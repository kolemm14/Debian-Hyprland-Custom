#include "../../config/waybar/nova-mini/liquid.h"
#include <assert.h>
#include <stdio.h>
static void finish(LiquidMotion *m) { for(int i=0;i<300;i++) liquid_step(m,1./120); }
int main(void) {
    LiquidMotion show={0}, spread={0};
    assert(liquid_state(0,0,false,false,0)==HIDDEN);
    liquid_target(&show,1,.38);
    assert(liquid_state(show.x,spread.x,true,false,1)==SLIME_APPEARING);
    finish(&show); assert(show.x==1 && show.v==0);
    assert(liquid_state(show.x,0,false,false,1)==MINI_BAR);
    liquid_target(&spread,1,.45); liquid_step(&spread,.12);
    double x=spread.x,v=spread.v;
    liquid_target(&spread,0,.4); assert(spread.x==x && spread.v==v);
    liquid_step(&spread,.000001); assert(fabs(spread.x-x-v*.000001)<1e-8);
    assert(liquid_state(1,spread.x,false,true,1)==NOVA_COLLAPSING);
    liquid_target(&spread,1,.45); finish(&spread);
    assert(liquid_state(1,spread.x,false,false,2)==NOVA_FULL);
    liquid_target(&spread,0,.4); finish(&spread);
    assert(liquid_state(1,0,false,false,1)==MINI_BAR);
    liquid_target(&show,0,.35); liquid_step(&show,.12); x=show.x;v=show.v;
    liquid_target(&show,1,.38); assert(show.x==x&&show.v==v); finish(&show);
    liquid_target(&show,0,.35); finish(&show);
    assert(liquid_state(show.x,0,false,false,0)==HIDDEN);
    for(int distance=40;distance<=1200;distance+=40) {
        LiquidSpring s={0}; liquid_spring_target(&s,1,.63,.018,4./distance);
        liquid_spring_step(&s,.01); assert(s.x==0); double max=0;
        for(int n=0;n<1000;n++) { liquid_spring_step(&s,.001); if(s.x>max) max=s.x; assert(isfinite(s.x)&&isfinite(s.v)); }
        assert(s.x==1&&s.v==0&&!s.active);
        assert((max-1)*distance<=4.01);
        assert(max>1);
        liquid_spring_target(&s,0,.58,0,4./distance);liquid_spring_step(&s,.1);
        x=s.x;v=s.v;liquid_spring_target(&s,1,.63,0,4./distance);
        assert(s.x==x&&s.v==v);
    }
    for (int hz=30;hz<=144;hz+=19) {
        LiquidSpring arrival={0};liquid_spring_target(&arrival,1,.63,0,4./900);
        double peak=0,back=0;bool crossed=false;
        for(int n=0;n<hz;n++) {
            liquid_spring_step(&arrival,1./hz);
            double pixels=(arrival.x-1)*900;
            if(pixels>0) crossed=true;
            if(pixels>peak) peak=pixels;
            if(crossed&&pixels<back) back=pixels;
        }
        assert(peak>2&&peak<=4.01);assert(back<-.2&&back>-2);
        assert(arrival.x==1&&arrival.v==0&&!arrival.active);
    }
    puts("PASS bounded arrival overshoot and visible damped return at 30..144 Hz");
    puts("PASS states, exact endpoints, interruption position/velocity, stagger, damped overshoot <=4px");
}
