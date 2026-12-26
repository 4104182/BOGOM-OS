# SPDX-License-Identifier: AGPL-3.0-only
"""Кинематические модели для демонстрации. Размеры задаются в локальной системе тела."""
import math
from math import sin,cos,atan2,hypot,degrees
def make(body,t=0):
    out=[]
    def add(k,p,size,rotation=(0,0,0)):
        out.append([k,*p,*size,*rotation])
    def box(x,y,z,w,h,d,a=0):
        add('box',(x,y,z),(w,h,d),(0,0,a))
    def axle(x,y,z,r,h,front=False):
        add('tube',(x,y,z),(r,h,r),(90 if front else 0,0,0))
    def joint(x,y,z,r,h):
        axle(x,y,z,r,h,True)
        for side in (-1,1):
            axle(x,y,z+side*h,r*.72,.018,True)
            add('ring',(x,y,z+side*(h+.021)),(r*.58,r*.58,r*.58),(90,0,0))
    def link(a,b,z,r,d):
        x,y=a;u,v=b
        box((x+u)/2,(y+v)/2,z,hypot(u-x,v-y)/2,r,d,degrees(atan2(v-y,u-x)))
    if body=='dog':
        y=.53+.025*cos(t*2)
        box(.03,y,0,.94,.25,.32)
        box(.04,y+.27,0,.67,.042,.28)
        box(-.98,y,0,.11,.21,.29,-8)
        box(-1.11,y+.02,0,.04,.113,.265,-8)
        for s in (-1,1):
            for i in (-1,1):
                z=s*.39
                a=(.68*i,y-.05)
                phase=t+math.pi*(s*i>0)
                c=(i*.84+.225*sin(phase),-.86+.14*max(0,cos(phase)))
                bx,by=(a[0]+c[0])/2,(a[1]+c[1])/2
                dx,dy=(c[0]-a[0])/2,(c[1]-a[1])/2
                f=math.sqrt(max(0,.82**2-dx**2-dy**2))/hypot(dx,dy)
                b=(bx-dy*f,by+dx*f)
                joint(*a,z,.235,.127)
                link(a,b,z,.122,.082)
                link(b,c,z,.063,.052)
                joint(*b,z,.113,.082)
                add('ball',(*c,z),(.095,.083,.073))
            for x in (-.58,.15,.4,.65):
                box(x,y,s*.33,.064,.105,.017,18)
            add('ball',(-1.15,y+.03,s*.152),(.055,.078,.078))
        axle(.47,y+.36,0,.146,.075)
        axle(.47,y+.45,0,.12,.026)
    elif body=='arm':
        for y,r,h in [(-1.04,.49,.07),(-.91,.37,.09),(-.812,.33,.041),(-.728,.288,.046)]:
            axle(-.44,y,0,r,h)
        a=(-.44,-.58)
        q=1.98+.10*sin(t)
        b=(a[0]+1.32*cos(q),a[1]+1.32*sin(q))
        r=.25+.18*cos(t)
        c=(b[0]+1.39*cos(r),b[1]+1.39*sin(r))
        d=(c[0]+.31,c[1]-.35)
        for p,r,s in [(a,.3,.24),(b,.237,.194),(c,.167,.162),(d,.115,.118)]:
            joint(*p,0,r,s)
        for start,end,w in [(a,b,.19),(b,c,.154),(c,d,.095)]:
            for z in (-1,1):link(start,end,z*w*.68,w,w*.36)
            link(start,end,0,w*.71,w*.36)
        x,y=d
        box(x,y-.15,0,.23,.069,.118)
        for i in (-1,1):
            u=(x+i*.118,y-.21)
            v=(x+i*(.25+.055*sin(t)),y-.405)
            w=(v[0]-i*.105,y-.624)
            link(u,v,0,.042,.084);link(v,w,0,.046,.078);axle(*v,0,.069,.096,True)
    elif body=='robot':
        add('profile/32/65/83/96/100/100/98/85/60/25',(0,.43,0),(.62,.67,.53))
        box(0,.445,.419,.501,.171,.12)
        for s in (-1,1):
            box(s*.26,.46,.56,.147,.045,.02)
            box(s*.38,.143,.36,.115,.142,.054,-s*27)
            for x,r,w in [(.57,.246,.076),(.66,.187,.041),(.705,.108,.015)]:
                add('tube',(s*x,.39,0),(r,w,r),(0,0,90))
            box(s*.514,.78,-.079,.066,.235,.079,s*-11)
            add('ball',(s*.88,-.874,-.08),(.324,.38,.404))
            box(s*.52,-.72,.079,.322,.24,.347,-s*18)
            box(s*.374,-.842,.442,.361,.081,.056,s*18)
        for i in range(4):axle(0,-.214-i*.073,0,.238+i*.016,.026)
        add('profile/76/93/100/92/48',(0,-.876,0),(.769,.371,.435))
        add('ring',(0,-.925,.45),(.198,.132,.198),(90,0,0))
        add('ball',(0,-.925,.45),(.11,.11,.11))
    else:raise ValueError(body)
    return [[row[0]]+[round(x,5) for x in row[1:]] for row in out]
