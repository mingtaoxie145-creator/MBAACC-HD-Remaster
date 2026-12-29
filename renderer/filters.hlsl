/* MBAACC HD – original Shader Model 3 filters. No frame history, so no trails. */
sampler2D art:register(s0);
float4 pixel:register(c0);
float4 scope:register(c1);
struct V { float4 c:COLOR0; float4 sp:COLOR1; float2 uv:TEXCOORD0; };
float brightness(float3 rgb) { return dot(rgb,float3(0.26,0.62,0.12)); }
float4 coverage(float4 a) {return float4(a.rgb*a.a,a.a);}
float4 unpremultiply(float4 c){return float4(c.rgb/max(c.a,0.00001),c.a);}
float diff(float4 x,float4 y) {
    float4 d=abs(x-y);
    return dot(d,float4(.28,.54,.18,.7));
}
float4 cell(float2 p) { return coverage(tex2D(art,clamp(p,scope.xy,scope.zw))); }
// Structure tensor for premultiplied colour and coverage. The eigenvector gives
// a continuous direction even for shallow slopes. No temporal or palette changes.
float3 slopes(float4 x,float4 y) {
    float4 coeff=float4(.29,.56,.15,.81);
    float a=dot(x*x,coeff),b=dot(y*y,coeff),c=dot(x*y,coeff);
    return float3(a-b,2*c,a+b);
}
float kernel(float2 v,float3 ellipse) {
    float t=saturate(1-dot(float3(v.x*v.x,v.y*v.y,v.x*v.y),ellipse));
    return t*t*t;
}
float4 sprite(V v):COLOR {
    float2 t=v.uv/pixel.xy-.5;
    float2 p=(floor(t)+.5)*pixel.xy;
    float2 dx=float2(pixel.x,0),dy=float2(0,pixel.y);
    float4 a=cell(p), b=cell(p+dx), c=cell(p+dy), d=cell(p+dx+dy);
    float4 an=cell(p-dy),bn=cell(p+dx-dy),cs=cell(p+dy*2),ds=cell(p+dx+dy*2);
    float4 aw=cell(p-dx),cw=cell(p-dx+dy),be=cell(p+dx*2),de=cell(p+dx*2+dy);
    float2 f=frac(t);
    float3 tl=slopes(b-aw,c-an),tr=slopes(be-a,d-bn);
    float3 bl=slopes(d-cw,cs-a),br=slopes(de-c,ds-b);
    float3 ten=lerp(lerp(tl,tr,f.x),lerp(bl,br,f.x),f.y);
    float norm=sqrt(dot(ten.xy,ten.xy)+.0000001);
    float coherence=saturate(norm/(ten.z+.003));
    float2 direction=ten.xy/norm;
    float across=1.04,along=.265;
    float2 orient=(across-along)*direction;
    float3 ellipse=float3(float2(across+along+orient.x,across+along-orient.x)*.5,orient.y);
    float4 w0=float4(kernel(f,ellipse),kernel(f-float2(1,0),ellipse),kernel(f-float2(0,1),ellipse),kernel(f-1,ellipse));
    float4 w1=float4(kernel(f+float2(0,1),ellipse),kernel(f+float2(-1,1),ellipse),kernel(f-float2(0,2),ellipse),kernel(f-float2(1,2),ellipse));
    float4 w2=float4(kernel(f+float2(1,0),ellipse),kernel(f+float2(1,-1),ellipse),kernel(f-float2(2,0),ellipse),kernel(f-float2(2,1),ellipse));
    float4 total=(a*w0.x+b*w0.y+c*w0.z+d*w0.w)+(an*w1.x+bn*w1.y+cs*w1.z+ds*w1.w)
                +(aw*w2.x+cw*w2.y+be*w2.z+de*w2.w);
    float4 directed=total/max(.0001,dot(w0+w1+w2,1.0));
    f=lerp(f,smoothstep(.04,.96,f),.52);
    float4 base=lerp(lerp(a,b,f.x),lerp(c,d,f.x),f.y);
    float ad=diff(a,d),bc=diff(b,c);
    float strength=saturate((abs(ad-bc)-.05)*2.7);
    float4 diag=lerp(a,d,(f.x+f.y)*.5);
    float4 crossLine=lerp(b,c,(1-f.x+f.y)*.5);
    float k=4.0*min(f.x,1.0-f.x)*min(f.y,1.0-f.y);
    float4 safe=lerp(base,ad<bc?diag:crossLine,strength*k*.74);
    float variation=max(max(diff(a,b),diff(c,d)),max(diff(a,c),diff(b,d)));
    float detail=(1-smoothstep(.45,.86,coherence))*saturate(variation*2.4);
    float4 nearest=f.x<.5?(f.y<.5?a:c):(f.y<.5?b:d);
    float4 local=lerp(safe,nearest,detail*.095);
    float4 edge=lerp(local,directed,smoothstep(.41,.95,coherence)*.94);
    return unpremultiply(edge)*v.c+v.sp;
}
// The central, supersampled frame is already rendered at high resolution.
// Resolve the subpixel footprint, suppress staircase corners, preserve thin lines.
float4 resolve(V v):COLOR {
    float2 uv=clamp(v.uv,scope.xy,scope.zw);
    float2 dx=float2(pixel.x,0),dy=float2(0,pixel.y);
    float2 tap=pixel.xy*min(.66,max(.18,pixel.z*.245));
    float3 tl=tex2D(art,clamp(uv-tap,scope.xy,scope.zw)).rgb;
    float3 tr=tex2D(art,clamp(uv+float2(tap.x,-tap.y),scope.xy,scope.zw)).rgb;
    float3 bl=tex2D(art,clamp(uv+float2(-tap.x,tap.y),scope.xy,scope.zw)).rgb;
    float3 br=tex2D(art,clamp(uv+tap,scope.xy,scope.zw)).rgb;
    float3 mid=tex2D(art,uv).rgb;
    float3 box=(tl+tr+bl+br)*.25;
    float3 n=tex2D(art,max(uv-dy,scope.xy)).rgb;
    float3 s=tex2D(art,min(uv+dy,scope.zw)).rgb;
    float3 l=tex2D(art,max(uv-dx,scope.xy)).rgb;
    float3 r=tex2D(art,min(uv+dx,scope.zw)).rgb;
    float yn=brightness(n),ys=brightness(s),yl=brightness(l),yr=brightness(r),ym=brightness(mid);
    float lo=min(min(yn,ys),min(yl,yr)),hi=max(max(yn,ys),max(yl,yr));
    float2 edge=float2(yn-ys,yr-yl);
    float inv=rsqrt(dot(edge,edge)+.001);
    float2 stepv=edge*inv*pixel.xy;
    float3 along=(tex2D(art,clamp(uv+stepv,scope.xy,scope.zw)).rgb+
                  tex2D(art,clamp(uv-stepv,scope.xy,scope.zw)).rgb)*.5;
    float strength=saturate((hi-lo-.048)*3.5);
    float corner=1-abs(abs(edge.x)-abs(edge.y))*inv;
    float3 clean=lerp(mid,box,saturate((pixel.z-.90)*1.62));
    float3 col=lerp(clean,along,clamp(corner,0,1)*strength*pixel.w);
    float peak=saturate((max(ym-hi,lo-ym)) * 5);
    col=lerp(col,clean,peak);
    return float4(col,1)*v.c+v.sp;
}
