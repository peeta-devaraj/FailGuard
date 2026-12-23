// Draw the calculated poses in the Experimental Lab's own scene and save them as video. Runs no physics.
// node draw.mjs <viewer address> <pose folder> <output folder> <clip> [first last]
// With first and last it saves only those pictures, to check the framing.
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const [address, poses, out, clip, first, last] = process.argv.slice(2);
const WIDTH = 1296, HEIGHT = 1080, FPS = 20;
// The Lab's view cuts off the arm when the learned policy lifts it high. These clips use the same camera position with a
// slightly wider view, so the whole robot stays in the picture. The Lab's scene file itself is not changed.
const LAB_VIEW = 'focus:[-.21,.076,.223],vertical:35.3', WIDE_VIEW = 'focus:[-.21,.076,.285],vertical:39';
const chrome = process.env.CHROME ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const work = mkdtempSync(path.join(tmpdir(), 'm9-draw-'));
mkdirSync(out, { recursive: true });
const run = JSON.parse(readFileSync(path.join(poses, clip + '.json'), 'utf8'));
const browser = spawn(chrome, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${work}/profile`, '--no-first-run',
  '--disable-background-networking', '--disable-sync', 'about:blank'], { stdio: 'ignore' });
try {
  const portFile = work + '/profile/DevToolsActivePort';
  for (let i = 0; i < 100 && !existsSync(portFile); i++) await wait(100);
  const port = readFileSync(portFile, 'utf8').split('\n')[0];
  const page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(item => item.type === 'page');
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise(resolve => { socket.onopen = resolve; });
  const waiting = new Map();
  let count = 0;
  socket.onmessage = message => { const data = JSON.parse(message.data); waiting.get(data.id)?.(data); };
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    waiting.set(++count, data => data.error ? reject(new Error(data.error.message)) : resolve(data.result));
    socket.send(JSON.stringify({ id: count, method, params }));
  });
  const evaluate = async expression => {
    const answer = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (answer.exceptionDetails) throw new Error(answer.exceptionDetails.exception?.description ?? answer.exceptionDetails.text);
    return answer.result.value;
  };
  await send('Page.enable');
  await send('Page.setBypassCSP', { enabled: true });
  await send('Emulation.setDeviceMetricsOverride', { width: WIDTH, height: HEIGHT, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: address + '/404.html' });
  await wait(700);
  const { frameTree } = await send('Page.getFrameTree');
  await send('Page.setDocumentContent', { frameId: frameTree.frame.id, html: `<!doctype html><style>body{margin:0}canvas{display:block;width:${WIDTH}px;height:${HEIGHT}px}</style>
    <script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script><canvas></canvas>` });
  await evaluate(`(async()=>{
    const scene=await (await fetch('/bench-scene.mjs')).text();
    if(scene.split('${LAB_VIEW}').length!==2)throw new Error('The Lab view was not found in the scene file.');
    const code=URL.createObjectURL(new Blob([scene.replace('${LAB_VIEW}','${WIDE_VIEW}')],{type:'text/javascript'}));
    const [{createBench},setup]=await Promise.all([import(code),fetch('/api/setup').then(answer=>answer.json())]);
    const canvas=document.querySelector('canvas');
    window.bench=await createBench(canvas,document.body,setup.panda_rig,{single:true});
    window.pair={id:'m9',runs:[${JSON.stringify(run)}]};
    window.picture=frame=>{bench.draw(pair,frame,false,false,'balanced',false,false);return canvas.toDataURL('image/png').split(',')[1];};
    picture(0);})()`);
  await wait(300);
  const from = first === undefined ? 0 : Number(first);
  const to = last === undefined ? run.frames.length - 1 : Number(last);
  const save = async (frame, file) => writeFileSync(file, Buffer.from(await evaluate(`picture(${frame})`), 'base64'));
  if (first !== undefined) for (const frame of new Set([from, to])) await save(frame, path.join(out, `${clip}-${frame}.png`));
  else {
    for (let frame = from; frame <= to; frame++) await save(frame, `${work}/${String(frame).padStart(4, '0')}.png`);
    const encode = (...options) => {
      const done = spawnSync('ffmpeg', ['-y', '-v', 'error', ...options]);
      if (done.status) throw new Error('ffmpeg: ' + done.stderr);
    };
    // A key frame twice a second keeps jumps along the clock quick.
    encode('-framerate', String(FPS), '-i', work + '/%04d.png', '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-c:v', 'libx264', '-preset', 'slow', '-crf', '21', '-g', '10',
      '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', path.join(out, clip + '.mp4'));
    encode('-i', work + '/0000.png', '-q:v', '3', path.join(out, clip + '.jpg'));
    console.log(clip, run.frames.length, 'frames', await evaluate('JSON.stringify(bench.metrics().buffer)'));
  }
  await Promise.race([send('Browser.close'), wait(1500)]);
} finally {
  browser.kill();
  await wait(300);
  rmSync(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
}
