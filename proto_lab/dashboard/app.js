'use strict';
const $=id=>document.getElementById(id), esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const hex=a=>a.map(n=>n.toString(16).padStart(4,'0').toUpperCase()).join('  ')||'—';
let db, mode='rtl', n=10, busy=false, current, last={}, historyList=[];
let zoom=1, markers=[], hover, axis, lanes={}, end=1;
const colors=['#4de4cd','#ffc775','#93b2ff','#f595be','#bdabff','#fff'];
const valueKey=()=>mode==='rtl'?'rtl':$('bench').value+'-'+$('esp').value+'-';
function list(){
 let q=$('filter').value.toLowerCase();
 $('list').innerHTML=['Interactive','Planned'].map((g,i)=>{
  const rows=db.order.filter(k=>!!db.cards[k].plan===!!i && (`${k} ${db.cards[k].name}`).toLowerCase().includes(q));
  return !rows.length?'':`<h4>${g} · ${rows.length}</h4>`+rows.map(k=>
  `<button data-id="${k}" class="${k===n?'sel':''} ${i?'todo':''}"><small>${String(k).padStart(2,'0')}</small>${esc(db.cards[k].name)}${i?'':`<i class="${last[valueKey()+k]?.result||''}"></i>`}</button>`).join('');
 }).join('')||'<p>No matches</p>';
}
function updateControls(){
 const blocked=mode==='board'&&(!$('esp').value||$('esp').value===$('la').value);
 for(const el of document.querySelectorAll('#fields input, #ports select, #list button, #refresh, #rtl, #board, #suite, #run, #history, #all'))el.disabled=busy;
 if(!busy){for(const id of ['run','all','suite'])$(id).disabled=blocked}
 $('suite').hidden=mode==='rtl'||!db.cards[n].suite;
 $('run').textContent=busy?'Running…':'▶  Run test';
 $('help').textContent=mode==='rtl'?'Icarus runs the checked-in PIO Verilog. Slow stimuli and clock dividers are scaled together.':
 blocked?'Select a connected ESP32 and a different optional Basys 3 port. Close any serial monitors.':
 n===13?'JC1 → GPIO34. The ESP32 measures the FPGA output with RMT.':
 n===12?'GPIO26 → JXADC1 and GPIO27 → JXADC2. Use the Basys port for a measured waveform.':
 'GPIO26 → JXADC1. Disconnect external sensors. The Basys port adds a measured pin trace.';
}
function select(k,restore=null){
 n=k;list();const c=db.cards[k];$('title').textContent=c.name;
 $('cat').textContent=`${String(k).padStart(2,'0')}   /   ${c.kind?.toUpperCase()||'PLANNED'}`;
 $('scope').textContent=c.scope||'No interactive FPGA program is available yet.';
 $('usage').innerHTML=c.size?`SM0 · ${c.size} / 32 instructions<div><b style="width:${c.size/32*100}%"></b></div>`:'';
 $('alert').hidden=true;$('pending').hidden=!c.plan;$('work').hidden=!!c.plan;
 if(c.plan){
  $('pending').innerHTML=c.plan.map((v,i)=>`<h3>${['Planned pins','Simulation','ESP32 feasibility','Reference device'][i]}</h3><p>${esc(v)}</p>`).join('');return
 }
 $('fields').innerHTML=c.fields.map((f,i)=>{
  let value=restore?.args?.[i]??f.value;
  let type=typeof f.value==='number'?`type="number" min="${f.low}" max="${f.high}"`:f.value.startsWith('#')?'type="color"':`type="text" maxlength="${f.value.length}"`;
  return `<label>${esc(f.label)}${type.includes('text')&&!f.label.includes('hex')?' (hex)':''}<input ${type} value="${esc(value)}"></label>`;
 }).join('');
 const prev=restore||last[valueKey()+n];
 if(prev?.args)Array.from($('fields').querySelectorAll('input')).forEach((e,i)=>e.value=prev.args[i]);
 show(prev);updateControls();
}
function show(r){
 current=r;
 const c=db.cards[n];
 $('source').innerHTML=r?.lanes?`${r.capture?'<option value="measured">Basys 3 capture</option>':''}<option value="main">${esc(r.source)}</option>${r.spi?'<option value="spi">RTL SPI readback</option>':''}`:'<option>No trace</option>';
 $('vcd').disabled=!r?.lanes;
 if(!r){
  $('details').innerHTML=`<strong>Ready for ${mode==='rtl'?'RTL simulation':'a board transaction'}</strong><p class="sub">Set the input values and run a test to see the returned words and decoded data.</p>`;
 }else{
  const label=r.mode==='Hardware'&&n===13?'RMT readback':n===13?'Pin decode':'FPGA RX';
  const stats=r.lanes?`<div class="stats">${[['Expected',hex(r.expected)],[r.mode==='RTL'&&n!==13?'RTL RX':label,hex(r.actual)],['Decoded',esc(r.decoded)]].map(([h,v])=>`<div><p class="sub">${h}</p><code>${v}</code></div>`).join('')}</div>`:'';
  $('details').innerHTML=`<div class="line"><strong>${r.log?'Card suite':'Transaction result'}</strong><span class="badge ${r.result}">${r.result}</span><span class="sub">${esc(r.mode)} · ${esc(r.port||'Icarus')} · ${r.time.slice(11,19)}</span><span class="spacer"></span><button id="export">↓ JSON</button></div>${stats}`+
   [...r.issues,...(r.warnings||[])].map(x=>`<p class="issue">${esc(x)}</p>`).join('')+
   (r.log?`<pre>${esc(r.log.join('\n'))}</pre>`:`<details><summary>Program, settings and FIFO ${r.scale>1?'· timing scaled 1/'+Number(r.scale.toFixed(2)):''}</summary>
   <pre>SM0 program (hex)\n${hex(r.program)}\n\nSettings [SM, selector, value]\n${esc(JSON.stringify(r.settings))}\n\nAll RX words   ${hex(r.words)}\nStatus         0x${r.status.toString(16).padStart(2,'0')}\n${esc(c.scope)}</pre></details>`);
  $('export').onclick=()=>download(JSON.stringify(r,null,2),'json')
 }
 source();
}
function source(){
 const cap=$('source').value==='measured';
 lanes=$('source').value==='spi'?current.spi:cap?current.capture.lanes:current?.lanes||{};
 end=Math.max(1,...Object.values(lanes).map(s=>s.reduce((t,x)=>t+x[1],0)));
 fit()
}
function fit(){zoom=1;markers=[];hover=null;$('pan').value=0;draw()}
const fmt=t=>Math.abs(t)>=1000?`${+(t/1000).toFixed(3)} ms`:`${+t.toFixed(3)} µs`;
function draw(){
 const canvas=$('trace'), w=canvas.clientWidth;if(w<1)return;
 const h=Object.keys(lanes).length>2?325:205;
 const d=window.devicePixelRatio||1;canvas.width=w*d;canvas.height=h*d;canvas.style.height=h+'px';
 const ctx=canvas.getContext('2d');ctx.scale(d,d);ctx.font='12px Consolas,monospace';
 const l=Math.min(110,w*.27),right=w-24,span=end/zoom,start=(end-span)*$('pan').value/1000;
 const x=t=>l+(right-l)*(t-start)/span;axis=z=>start+(z-l)*span/(right-l);
 function line(x1,y1,x2,y2,col){ctx.strokeStyle=col;ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke()}
 const rows=Object.entries(lanes),rh=(h-38)/rows.length;
 $('pan').disabled=zoom===1;
 $('extent').textContent=rows.length?`${fmt(span)} view · ${zoom}×`:'No samples';
 $('cursor').textContent=markers.length===2?'Δ '+fmt(Math.abs(markers[1]-markers[0])):hover!=null?fmt(hover):'Click twice to measure';
 if(!rows.length){ctx.fillStyle='#aac0e2';ctx.textAlign='center';ctx.fillText('Run a transaction to view its waveform',w/2,h/2);return}
 let ticks=Math.max(1,Math.floor((right-l)/125));
 for(let j=0;j<=ticks;j++){
  const t=start+j*span/ticks;line(x(t),33,x(t),h-9,'#293d58');ctx.fillStyle='#97abc7';
  ctx.textAlign=j===ticks?'right':j===0?'left':'center';ctx.fillText(fmt(t),x(t),22)
 }
 rows.forEach(([name,segments],i)=>{
  const y=36+(i+.5)*rh,amp=Math.min(36,rh*.29),color=colors[i];
  ctx.textAlign='left';ctx.fillStyle=color;ctx.fillText(name,12,y+4);
  for(let v=0;v<2;v++){let yy=y+amp*(1-2*v);line(l,yy,right,yy,'#23344c');if(rh>70)ctx.fillText(v,l-17,yy+3)}
  ctx.save();ctx.beginPath();ctx.rect(l,32,right-l,h-32);ctx.clip();ctx.beginPath();let t=0;
  for(const [v,dur] of segments){let yy=y+amp*(1-2*v);ctx.lineTo(x(t),yy);t+=dur;ctx.lineTo(x(t),yy)}
  ctx.strokeStyle=color;ctx.lineWidth=1.7;ctx.stroke();ctx.restore()
 });
 const trigger=$('source').value==='measured'?current.capture.trigger:null;
 for(let t of [...markers,hover,trigger])if(t!=null&&t>=start&&t<=start+span)line(x(t),32,x(t),h-8,t===trigger?'#fc8e98':t===hover?'#96a5be':'#ffd05f')
}
function changeZoom(amount){
 const center=(1-1/zoom)*$('pan').value/1000+.5/zoom;
 zoom=Math.min(1024,Math.max(1,zoom*amount));$('pan').value=zoom===1?0:1000*(center-.5/zoom)/(1-1/zoom);draw()
}
$('trace').onmousemove=e=>{hover=axis?.(e.offsetX);draw()};
$('trace').onmouseleave=()=>{hover=null;draw()};
$('trace').onclick=e=>{if(markers.length===2)markers=[];markers.push(Math.max(0,Math.min(end,axis(e.offsetX))));draw()};
$('plus').onclick=()=>changeZoom(2);$('minus').onclick=()=>changeZoom(.5);$('fit').onclick=fit;
$('pan').oninput=draw;$('source').onchange=source;window.onresize=draw;
function download(data,ext){
 let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type:'text/plain'}));
 a.download=`pio-${current.n}-${current.mode}-${Date.now()}.${ext}`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
$('vcd').onclick=()=>{
 let events=[],text=`$comment ${current.mode} ${$('source').selectedOptions[0].text} $end\n$timescale 1 ns $end\n$scope module bench $end\n`;
 Object.entries(lanes).forEach(([name,segments],i)=>{
  const id=String.fromCharCode(65+i);text+=`$var wire 1 ${id} ${name.replace(/\W+/g,'_')} $end\n`;
  let t=0;for(let [v,d] of segments){events.push([Math.round(t*1000),v+id]);t+=d}
 });
 text+='$upscope $end\n$enddefinitions $end\n';
 for(let [t,v] of events.sort((a,b)=>a[0]-b[0]))text+=`#${t}\n${v}\n`;
 download(text+`#${Math.round(end*1000)}\n`,'vcd')
};
function alertMsg(msg){$('alert').hidden=!msg;$('alert').textContent=msg}
async function run(which){
 if(busy)return;
 const batch=which==='all',jobs=batch?db.order.filter(k=>!db.cards[k].plan):[n];
 busy=true;updateControls();alertMsg('');
 try{
  for(let k of jobs){
   $('run').textContent=batch?`Testing ${jobs.indexOf(k)+1}/${jobs.length}`:'Running…';
   let args=batch?db.cards[k].fields.map(f=>f.value):Array.from($('fields').querySelectorAll('input'),e=>e.type==='number'?e.valueAsNumber:e.value);
   const res=await fetch('/run',{method:'POST',headers:{'Content-Type':'application/json','X-PIO':'1'},body:JSON.stringify({
    n:k,mode:which==='suite'?'suite':mode,port:$('esp').value,la:$('la').value,args})});
   const r=await res.json();if(!res.ok)throw Error(`${db.cards[k].name} — ${r.error}`);
   r.bench=$('bench').selectedIndex;
   historyList.unshift(r);historyList.length=Math.min(historyList.length,80);
   last[valueKey()+k]=r;
   list();updateControls();
   if(k===n){show(r);if(batch)Array.from($('fields').querySelectorAll('input')).forEach((e,i)=>e.value=args[i])}
  }
  if(batch)history()
 }catch(e){alertMsg(e.message+' Any visible result is from an earlier run.')}
 finally{busy=false;updateControls()}
}
function dialog(title,html){$('dialogTitle').textContent=title;$('content').innerHTML=html;$('drawer').showModal()}
function history(){
 dialog('Run history',`<p class="sub">Last 80 transactions in this tab. Select a run to inspect or export it before closing the tab.</p>`+
 (historyList.map((r,i)=>`<div class="line"><span class="badge ${r.result}">${r.result}</span><b>${esc(r.name)}</b>
 <span class="sub">${r.time.slice(11,19)} · ${esc(r.mode)} ${esc(r.port||'')}</span><span class="spacer"></span><button data-run="${i}">Inspect</button></div>`).join('')||'No runs yet.')+
 '<h3>Previous team results · RESULTS.md</h3>'+db.prior.map(row=>`<details><summary>${esc([row[0],row[2],row[3],row[5]].join(' · '))}</summary>${esc(row[7]||'No notes')}</details>`).join(''))
}
$('content').onclick=e=>{
 let i=e.target.dataset.run;if(i==null)return;
 const r=historyList[i];$('drawer').close();$('bench').selectedIndex=r.bench;
 setMode(r.mode==='RTL'?'rtl':'board');select(r.n,r)
};
$('guide').onclick=()=>dialog('Connect a test bench',`
<h3>1 · Load the existing firmware</h3><p>Program Basys 3 with basys3_pio/out/basys3_pio.bit. Flash proto_lab/esp32/pio_bridge/pio_bridge.ino on the ESP32 Dev Module. Close Arduino Serial Monitor. Use the protocol harness only, with the older UART and ultrasonic wiring disconnected.</p>
<h3>2 · Wire logic at 3.3 V with common ground</h3>
<pre>ESP32                  Basys 3
5 / 18 / 23 / 19       JA1 / JA2 / JA3 / JA4
GND                    JA5
26  →                  JXADC1  (data or A)
27  →                  JXADC2  (B)
34  ←                  JC1     (WS2812B)</pre>
<p>Use GPIO26 alone for all single-input envelopes, including DHT22 response injection. Never connect a physical sensor to an ESP32-driven line.</p>
<h3>3 · Choose the ESP32 port</h3><p>The ESP32 handles 115200 baud serial and 1 MHz management SPI. Results come back from FPGA SM0, except for LED output which the ESP32 captures. Each test replaces the program on the board.</p>
<h3>4 · Optional measured traces</h3><p>Choose the Basys USB-UART as the analyzer. Its 8192 samples include 1024 before the trigger. A maximum 5.12 µs sample period limits post-trigger coverage to about 36.7 ms. Slower captures can alias SPI. Without this port, input waveforms are commanded stimuli.</p>
<h3>5 · Run tests</h3><p>Run test uses the editable fields. Test all 10 uses defaults on the selected bench. Run card suite repeats the original fixed cases where available. A pass applies only to the selected transaction. Select a separate saved bench for each board pair.</p>`);
$('history').onclick=history;$('close').onclick=()=>$('drawer').close();
function setMode(m){
 mode=m;$('ports').hidden=m==='rtl';
 for(const id of ['rtl','board'])$(id).classList.toggle('sel',m===id);
 loadPorts();select(n)
}
function loadPorts(){
 const saved=JSON.parse(localStorage.getItem('pio-'+$('bench').value)||'{}');
 for(let id of ['esp','la']){
  $(id).innerHTML=`<option value="">${id==='esp'?'Select ESP32':'Off'}</option>`+db.ports.map(p=>`<option value="${esc(p.id)}">${esc(p.id)} · ${esc(p.name)}</option>`).join('');
  if(db.ports.some(p=>p.id===saved[id]))$(id).value=saved[id]
 }
 updateControls()
}
$('refresh').onclick=async()=>{db.ports=(await (await fetch('/ports')).json()).ports;loadPorts()};
$('bench').onchange=()=>{loadPorts();select(n)};
for(let id of ['esp','la'])$(id).onchange=()=>{
 localStorage.setItem('pio-'+$('bench').value,JSON.stringify({esp:$('esp').value,la:$('la').value}));select(n)
};
$('rtl').onclick=()=>setMode('rtl');$('board').onclick=()=>setMode('board');
$('fields').oninput=()=>{if(current)alertMsg('Inputs changed. Run again to update the result and waveform.')};
$('filter').oninput=list;
$('list').onclick=e=>{const b=e.target.closest('button');if(b&&!busy)select(+b.dataset.id)};
$('run').onclick=()=>run('single');$('suite').onclick=()=>run('suite');$('all').onclick=()=>run('all');
fetch('/api').then(res=>res.json()).then(obj=>{db=obj;loadPorts();select(n);run('single')}).catch(e=>alertMsg(e.message))
