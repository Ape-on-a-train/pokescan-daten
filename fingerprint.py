import cv2,numpy as np
W,H=64,88
def name(job):
    """Dateiname im Zwischenspeicher: Sprache und Karten-ID."""
    return (job[0]+'_'+job[1]).replace('/','_')+'.webp'
def feats(bgr):
    """Farbraster (Lab, normiert) + Kantenrichtungen (8x11 Zellen, 8 Richtungen)."""
    s=cv2.resize(bgr,(W,H),interpolation=cv2.INTER_AREA)
    lab=cv2.cvtColor(s,cv2.COLOR_BGR2LAB).astype(np.float32)
    col=lab.reshape(11,8,8,8,3).mean((1,3))            # 11x8x3
    col=col-col.mean((0,1),keepdims=True)
    col[...,0]/=col[...,0].std()+8; ab=col[...,1:]; ab/=ab.std()+4
    g=lab[...,0]; gx=np.zeros_like(g);gy=np.zeros_like(g)
    gx[:,1:-1]=g[:,2:]-g[:,:-2]; gy[1:-1]=g[2:]-g[:-2]
    m=np.sqrt(gx*gx+gy*gy); a=np.arctan2(gy,gx); a[a<0]+=np.pi
    b=np.minimum((a/np.pi*8).astype(int),7)
    h=np.zeros((11,8,8),np.float32); yy,xx=np.mgrid[0:H,0:W]
    np.add.at(h,(yy//8,xx//8,b),m)
    h=np.sqrt(h/(h.sum(2,keepdims=True)+40))
    c=col.ravel(); c=c/(np.linalg.norm(c)+1e-6); k=h.ravel()-h.mean(); k=k/(np.linalg.norm(k)+1e-6)
    return np.concatenate([c,k*1.2])
def load(p):
    im=cv2.imread(p,cv2.IMREAD_UNCHANGED)
    if im is None: return None
    if im.ndim==2: im=cv2.cvtColor(im,cv2.COLOR_GRAY2BGR)
    if im.shape[2]==4:
        a=im[...,3:]/255.; im=(im[...,:3]*a+128*(1-a)).astype(np.uint8)
    return im
def camera(im,r,err=.02):
    """Simulierter Kamera-Ausschnitt: Randfehler, Licht, Farbstich, Glanz, Unschärfe, Finger."""
    h,w=im.shape[:2]; o=300; big=cv2.copyMakeBorder(im,o,o,o,o,cv2.BORDER_CONSTANT,value=[int(x) for x in r.integers(0,255,3)])
    src=np.float32([[0,0],[w,0],[w,h],[0,h]])+r.uniform(-err,err,(4,2))*[w,h]+o
    M=cv2.getPerspectiveTransform(np.float32(src),np.float32([[0,0],[250,0],[250,350],[0,350]]))
    x=cv2.warpPerspective(big,M,(250,350),flags=cv2.INTER_AREA).astype(np.float32)
    x=cv2.GaussianBlur(x,(0,0),r.uniform(.4,1.6))
    x=255*(x/255)**r.uniform(.7,1.5); x*=r.uniform(.55,1.1)*r.uniform(.85,1.15,3)
    yy,xx=np.mgrid[0:350,0:250]; t=r.uniform(0,6.28); x*=(1+r.uniform(0,.3)*((xx/250-.5)*np.cos(t)+(yy/350-.5)*np.sin(t)))[...,None]
    if r.random()<.6:
        c=r.uniform([0,0],[250,350]); d=((xx-c[0])**2/r.uniform(20,70)**2+(yy-c[1])**2/r.uniform(20,70)**2)
        x+=(r.uniform(60,220)*np.exp(-d))[...,None]
    if r.random()<.4:
        cv2.ellipse(x,(int(r.choice([0,250])),int(r.uniform(60,320))),(int(r.uniform(15,45)),18),0,0,360,(125,160,210),-1)
    return np.clip(x+r.normal(0,5,x.shape),0,255).astype(np.uint8)
