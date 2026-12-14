"""Browser demo: talk to the LOCAL stack with mic/speaker over a PCM WebSocket bridge.

GET /demo      -> single-file web page (mic capture, playback, barge-in, latency)
GET /demo/ws   -> binary uplink = PCM16k mono; binary downlink = PCM24k mono;
                  JSON control/events: start/abort/stop, tts_start/tts_stop/stt.

This bypasses Opus/xiaozhi framing for simplicity (browser <-> gateway is raw PCM);
the local model pipeline (VAD -> ASR -> LLM -> sentence TTS) is exactly the same
as the device path. Requires PROVIDER=local.

NOTE: browsers only allow mic on secure contexts — open via http://localhost:8000/demo
(e.g. SSH tunnel) or on the mini itself.
"""
from __future__ import annotations

import asyncio
import dataclasses
import logging
import time
import uuid

from aiohttp import web, WSMsgType

from .events import (AudioDelta, CancelAck, ResponseFinished, ResponseStarted,
                     Transcript)
from .opus_codec import Reframer
from .providers import create_provider

log = logging.getLogger(__name__)


async def providers_info(request: web.Request) -> web.Response:
    cfg = request.app["cfg"]
    avail = ["mock", "local"]
    if cfg.doubao_api_key:
        avail.append("doubao")
    if cfg.qwen_api_key:
        avail.append("qwen")
    return web.json_response({"available": avail, "current": cfg.provider})


async def demo_page(request: web.Request) -> web.Response:
    return web.Response(text=DEMO_HTML, content_type="text/html")


async def demo_ws(request: web.Request) -> web.WebSocketResponse:
    cfg = request.app["cfg"]
    name = request.query.get("provider", cfg.provider)
    if name not in ("mock", "local", "doubao", "qwen"):
        return web.Response(status=400, text="unknown provider")
    if name == "doubao" and not cfg.doubao_api_key:
        return web.Response(status=400, text="DOUBAO_API_KEY not configured")
    if name == "qwen" and not cfg.qwen_api_key:
        return web.Response(status=400, text="QWEN_API_KEY not configured")
    ws = web.WebSocketResponse(heartbeat=30.0, max_msg_size=4 * 1024 * 1024)
    await ws.prepare(request)

    pcfg = dataclasses.replace(cfg, provider=name)
    stack = request.app.get("local_stack") if name == "local" else None
    events: asyncio.Queue = asyncio.Queue()
    provider = create_provider(pcfg, events.put_nowait, stack=stack)
    await provider.connect()  # prewarm / open cloud session

    # reframe browser PCM (100ms) to the provider's required chunk size,
    # with strict real-time pacing for Doubao (20ms/640B)
    reframer = Reframer(provider.uplink_frame_bytes)
    up_queue: asyncio.Queue = asyncio.Queue()

    async def up_sender():
        deadline = None
        while True:
            chunk = await up_queue.get()
            if chunk is None:
                break
            if provider.strict_pacing:
                now = time.monotonic()
                if deadline is None or now - deadline > 0.2:
                    deadline = now
                wait = deadline - now
                if wait > 0:
                    await asyncio.sleep(wait)
                deadline += provider.uplink_frame_ms / 1000.0
            try:
                await provider.send_audio(chunk)
            except Exception as e:
                log.warning("demo uplink send error: %s", e)

    up_task = asyncio.create_task(up_sender())

    speaking = False
    t_last_up = None
    t_trigger_up = None
    t_first_down = None
    lock = asyncio.Lock()

    async def send_json(obj):
        if not ws.closed:
            async with lock:
                await ws.send_json(obj)

    async def send_bytes(data):
        if not ws.closed:
            async with lock:
                await ws.send_bytes(data)

    async def event_worker():
        nonlocal speaking, t_trigger_up, t_first_down
        while True:
            ev = await events.get()
            if ev is None:
                break
            try:
                if isinstance(ev, ResponseStarted):
                    speaking = True
                    t_trigger_up = t_last_up
                    t_first_down = None
                    await send_json({"type": "tts_start"})
                elif isinstance(ev, AudioDelta):
                    if speaking:
                        if t_first_down is None:
                            t_first_down = time.monotonic()
                        await send_bytes(ev.pcm)
                elif isinstance(ev, Transcript):
                    await send_json({"type": "stt", "text": ev.text})
                elif isinstance(ev, (ResponseFinished, CancelAck)):
                    speaking = False
                    lat = None
                    if t_first_down and t_trigger_up:
                        lat = round((t_first_down - t_trigger_up) * 1000)
                    await send_json({"type": "tts_stop", "latency_ms": lat,
                                     "aborted": isinstance(ev, CancelAck)})
            except Exception as e:
                log.warning("demo event error: %s", e)

    worker = asyncio.create_task(event_worker())
    try:
        async for msg in ws:
            if msg.type == WSMsgType.BINARY:
                t_last_up = time.monotonic()
                for chunk in reframer.push(msg.data):
                    up_queue.put_nowait(chunk)
            elif msg.type == WSMsgType.TEXT:
                import json
                m = json.loads(msg.data)
                if m.get("type") == "abort":
                    speaking = False
                    while True:
                        try:
                            events.get_nowait()
                        except asyncio.QueueEmpty:
                            break
                    await provider.cancel_response()
                    await send_json({"type": "tts_stop", "aborted": True})
                elif m.get("type") == "stop":
                    break
            elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSED):
                break
    finally:
        events.put_nowait(None)
        up_queue.put_nowait(None)
        worker.cancel()
        up_task.cancel()
        await provider.close()
        log.info("demo session closed (provider=%s)", name)
    return ws


DEMO_HTML = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>小智 · 本地语音 Demo</title>
<style>
 body{font-family:system-ui,-apple-system,sans-serif;max-width:680px;margin:2rem auto;padding:0 1rem;color:#222}
 h1{font-size:1.3rem} #state{font-weight:600}
 #subs{min-height:3.5em;border:1px solid #ddd;border-radius:8px;padding:.6rem;margin:1rem 0;background:#fafafa}
 button{font-size:1rem;padding:.5rem 1.2rem;margin-right:.5rem;border-radius:8px;border:1px solid #bbb;background:#fff;cursor:pointer}
 button:disabled{opacity:.4;cursor:default} #start{background:#1a7f37;color:#fff;border-color:#1a7f37}
 .warn{color:#b00;display:none;margin:.5rem 0}
 .meta{color:#666;font-size:.9rem}
</style></head><body>
<h1>小智 · 本地语音 Demo（Mac mini 全本地，API ¥0）</h1>
<p class="warn" id="securewarn">当前是非安全上下文（http 且非 localhost），浏览器禁用麦克风。两种解法：<br>
① 推荐：<a id="tlslink" href="#">改用 HTTPS 访问</a>（自签证书，点「高级 → 继续访问」一次即可）<br>
② 或 SSH 隧道后访问 http://localhost:8000/demo：<code>ssh -L 8000:127.0.0.1:8000 &lt;user&gt;@&lt;mini-LAN-IP&gt;</code></p>
<p>状态：<span id="state">未连接</span> ｜ 上一轮首响：<span id="lat">-</span> ms
<span class="meta">（说完话到听见回复；含 0.6s 断句静音）</span></p>
<p>引擎：<select id="provider"></select> <span class="meta" id="provhint"></span></p>
<div id="subs">点「开始对话」，允许麦克风，然后直接说话。AI 说话时你可以直接插话打断。</div>
<button id="start">开始对话</button><button id="barge" disabled>打断</button><button id="stop" disabled>结束</button>
<script>
let ws=null,micCtx=null,playCtx=null,proc=null,micStream=null,gainNode=null;
let sources=[],nextTime=0,playing=false,sendBuf=new Int16Array(0),energySince=0;
const $=id=>document.getElementById(id);
const LABELS={local:'本地 mini（¥0）',doubao:'豆包云端（vv 音色）',qwen:'千问云端',mock:'模拟（测试）'};
async function loadProviders(){
 try{const r=await fetch('/providers');const d=await r.json();const sel=$('provider');sel.innerHTML='';
  for(const p of ['local','doubao','qwen','mock']){const o=document.createElement('option');o.value=p;
   o.textContent=LABELS[p]+(d.available.includes(p)?'':'（未配置 Key）');o.disabled=!d.available.includes(p);
   if(p===d.current)o.selected=true;sel.appendChild(o);}
 }catch(e){}
}
loadProviders();
$('provider').onchange=()=>{if(ws&&ws.readyState===1){ws.close();}cleanup();setState('未连接');
 $('provhint').textContent='已切换，点「开始对话」生效';};
function setState(s){$('state').textContent=s;}
function resample(f,from,to){if(from===to)return f;const r=to/from,n=Math.floor(f.length*r),o=new Float32Array(n);
 for(let i=0;i<n;i++){const p=i/r,i0=Math.floor(p),fr=p-i0;o[i]=f[i0]*(1-fr)+(f[i0+1]!==undefined?f[i0+1]:f[i0])*fr;}return o;}
function playChunk(buf){const i16=new Int16Array(buf);const f=new Float32Array(i16.length);
 for(let i=0;i<i16.length;i++)f[i]=i16[i]/32768;
 const r=resample(f,24000,playCtx.sampleRate);
 const b=playCtx.createBuffer(1,r.length,playCtx.sampleRate);b.copyToChannel(r,0);
 const s=playCtx.createBufferSource();s.buffer=b;s.connect(playCtx.destination);
 const t=Math.max(playCtx.currentTime+0.12,nextTime);s.start(t);nextTime=t+b.duration;sources.push(s);
 s.onended=()=>{sources=sources.filter(x=>x!==s);};}
function stopPlayback(){sources.forEach(s=>{try{s.stop();}catch(e){}});sources=[];nextTime=0;playing=false;}
function doBarge(){if(!playing)return;stopPlayback();setState('聆听中（已打断）');$('barge').disabled=true;
 if(ws&&ws.readyState===1)ws.send(JSON.stringify({type:'abort'}));}
async function start(){
 if(!window.isSecureContext){$('securewarn').style.display='block';return;}
 $('start').disabled=true;
 ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/demo/ws?provider='+encodeURIComponent($('provider').value||'local'));
 ws.binaryType='arraybuffer';
 ws.onopen=async()=>{
  try{micStream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});}
  catch(e){setState('麦克风被拒绝');$('start').disabled=false;return;}
  micCtx=new AudioContext();playCtx=new AudioContext();
  const src=micCtx.createMediaStreamSource(micStream);
  proc=micCtx.createScriptProcessor(4096,1,1);
  gainNode=micCtx.createGain();gainNode.gain.value=0;
  proc.onaudioprocess=ev=>{
   const f=ev.inputBuffer.getChannelData(0);
   let sum=0;for(let i=0;i<f.length;i++)sum+=f[i]*f[i];
   const rms=Math.sqrt(sum/f.length);
   if(playing&&rms>0.035){if(!energySince)energySince=performance.now();
    else if(performance.now()-energySince>160)doBarge();}else energySince=0;
   const r=resample(f,micCtx.sampleRate,16000);
   const m=new Int16Array(sendBuf.length+r.length);m.set(sendBuf);
   for(let i=0;i<r.length;i++)m[sendBuf.length+i]=Math.max(-32768,Math.min(32767,Math.round(r[i]*32767)));
   sendBuf=m;
   while(sendBuf.length>=1600){const c=sendBuf.slice(0,1600);sendBuf=sendBuf.slice(1600);
    if(ws.readyState===1)ws.send(c.buffer);}
  };
  src.connect(proc);proc.connect(gainNode);gainNode.connect(micCtx.destination);
  setState('聆听中');$('stop').disabled=false;
 };
 ws.onmessage=e=>{
  if(typeof e.data==='string'){const m=JSON.parse(e.data);
   if(m.type==='tts_start'){playing=true;setState('说话中');$('barge').disabled=false;}
   else if(m.type==='tts_stop'){playing=false;$('barge').disabled=true;
    setState(m.aborted?'聆听中（已打断）':'聆听中');
    if(m.latency_ms!=null)$('lat').textContent=m.latency_ms;}
   else if(m.type==='stt'){$('subs').textContent='你：'+m.text;}
  }else playChunk(e.data);
 };
 ws.onclose=()=>{setState('已断开');cleanup();};
}
function cleanup(){stopPlayback();
 if(proc){proc.disconnect();proc=null;}if(gainNode){gainNode.disconnect();gainNode=null;}
 if(micStream){micStream.getTracks().forEach(t=>t.stop());micStream=null;}
 if(micCtx){micCtx.close();micCtx=null;}if(playCtx){playCtx.close();playCtx=null;}
 $('start').disabled=false;$('stop').disabled=true;$('barge').disabled=true;}
$('start').onclick=start;
$('barge').onclick=doBarge;
$('stop').onclick=()=>{if(ws){ws.send(JSON.stringify({type:'stop'}));ws.close();}cleanup();setState('未连接');};
document.getElementById('tlslink').href='https://'+location.hostname+':8443/demo';
</script></body></html>
"""
