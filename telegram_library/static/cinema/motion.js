
if(!matchMedia('(prefers-reduced-motion: reduce)').matches && document.querySelector('#space')){
 try{
 const T=await import('https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js');
 const renderer=new T.WebGLRenderer({canvas:document.querySelector('#space'),alpha:true,antialias:false});
 const low=matchMedia('(pointer: coarse)').matches||innerWidth<800;
 renderer.setPixelRatio(Math.min(devicePixelRatio,low?1:1.5));
 const scene=new T.Scene(),camera=new T.PerspectiveCamera(65,1,.1,100);camera.position.z=12;
 const geo=new T.BufferGeometry(),p=new Float32Array((low?350:1000)*3);
 for(let i=0;i<p.length;i++)p[i]=(Math.random()-.5)*40;
 geo.setAttribute('position',new T.BufferAttribute(p,3));
 const stars=new T.Points(geo,new T.PointsMaterial({color:0xa9d8ff,size:.045,transparent:true,opacity:.65}));scene.add(stars);
 const rings=new T.Group();for(let i=0;i<3;i++){const ring=new T.Mesh(new T.TorusGeometry(2+i*.65,.025,8,64),new T.MeshBasicMaterial({color:0x729aff,transparent:true,opacity:.24}));ring.rotation.x=.6+i*.5;ring.rotation.y=i*.7;rings.add(ring)}rings.position.set(4,1,-3);scene.add(rings);
 function resize(){renderer.setSize(innerWidth,innerHeight);camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix()}resize();addEventListener('resize',resize);
 let x=0,y=0,last=0;addEventListener('pointermove',e=>{x=(e.clientX/innerWidth-.5)*.4;y=(e.clientY/innerHeight-.5)*.4},{passive:true});
 function frame(t){if(t-last<(low?32:15))return;last=t;stars.rotation.y+=.001;rings.rotation.y+=.004;camera.position.x+=(x-camera.position.x)*.03;camera.position.y+=(-y-camera.position.y)*.03;renderer.render(scene,camera)}
 function visibility(){renderer.setAnimationLoop(document.hidden?null:frame)}document.addEventListener('visibilitychange',visibility);visibility();
 }catch(e){console.info('WebGL unavailable; static art remains.',e)}
}
