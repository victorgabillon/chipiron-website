/* Local preview with the conditional fake store. No real video/network/engine evidence. */
import fs from 'node:fs';
import path from 'node:path';

export async function checkEditorial({send,evaluate,wait,click,checks,youtubeRequests,output,port}) {
  const origin = `http://127.0.0.1:${port}`;
  const navigate = async route => {await send('Page.navigate',{url:origin+route}); await wait("document.readyState==='complete' && location.pathname==="+JSON.stringify(route.split('#')[0])+" && document.querySelector('.editorial-copy')", 'editable page and styles loaded');};
  const edit = operation => evaluate(`fetch('/_fixtures/editorial',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:${JSON.stringify(operation)}})}).then(r=>r.json())`);
  await navigate('/about');
  await edit('copy');
  await edit('video');
  await new Promise(resolve=>setTimeout(resolve,12500));
  await navigate('/about');
  const copy = 'Un café, « Bonjour » et "hello".\nChoose a local game.';
  await wait('document.querySelector(".editorial-copy").textContent === ' + JSON.stringify(copy), 'accents, quotes and multiline text survive a real cache refresh');
  if (!await evaluate("getComputedStyle(document.querySelector('.editorial-copy')).whiteSpace==='pre-line' && !document.querySelector('.editorial-copy script')")) throw Error('Copy is not safe multiline text');
  for (const width of [1280,320]) {
    await send('Emulation.setDeviceMetricsOverride',{width,height:800,deviceScaleFactor:1,mobile:width<600});
    if (!await evaluate(`document.documentElement.scrollWidth<=${width}`)) throw Error('Editorial copy overflow');
    const shot=await send('Page.captureScreenshot',{format:'png'});
    fs.writeFileSync(path.join(output,`rapid-editorial-learn-${width}.png`),Buffer.from(shot.data,'base64'));
  }
  const before = youtubeRequests.length;
  await navigate('/ecosystem#encore');
  await wait("document.querySelector('#encore-room').open && document.querySelector('#encore-room').dataset.video==='abcdefghijk'", 'replacement film uses the approved snapshot');
  if (youtubeRequests.length!==before) throw Error('YouTube requested before play');
  await click('[data-start="180"]');
  await wait("document.querySelector('iframe')?.src.includes('/abcdefghijk?') && document.querySelector('iframe').src.includes('start=180')", 'replacement second chapter uses same ID and fixed offset');
  await click('[data-start="0"]:not(.encore-poster)');
  await wait("document.querySelector('iframe')?.src.includes('/abcdefghijk?') && document.querySelector('iframe').src.includes('start=0')", 'replacement first chapter uses same ID and fixed offset');
  await click('.encore-exit');
  await wait("!document.querySelector('iframe') && document.activeElement.id==='encore-door'", 'replacement closes and restores focus');
  const response = await evaluate("fetch('/ecosystem').then(async r=>({generation:r.headers.get('X-Content-Generation'),state:r.headers.get('X-Content-State'),csp:r.headers.get('Content-Security-Policy'),html:await r.text()}))");
  if (response.generation!=='3' || response.state!=='fresh' || !response.html.includes('watch?v=abcdefghijk') || !response.csp.includes('frame-src https://www.youtube-nocookie.com')) throw Error('Replacement snapshot/no-JS/CSP incoherent');
  await edit('disable');
  await new Promise(resolve=>setTimeout(resolve,12500));
  await navigate('/ecosystem');
  await wait("document.querySelector('.encore-door').disabled && !document.querySelector('dialog')", 'explicit disable converges through the real cache');
  const disabled = await evaluate("fetch('/ecosystem').then(async r=>({csp:r.headers.get('Content-Security-Policy'),html:await r.text()}))");
  if (disabled.csp.includes('frame-src') || disabled.html.includes('youtube')) throw Error('Disabled film resurrected');
  await edit('restore');
  await new Promise(resolve=>setTimeout(resolve,12500));
  await navigate('/ecosystem');
  await wait("document.querySelector('#encore-room')?.dataset.video==='_-OYOEZ-cIw' && !document.querySelector('iframe')", 'reviewed rollback restores original film without playback');
  const restored = await evaluate("fetch('/about').then(async r=>({generation:r.headers.get('X-Content-Generation'),html:await r.text()}))");
  if (restored.generation!=='5' || !restored.html.includes('Play chess or 8×8 checkers') || restored.html.includes('Un café')) throw Error('Rollback did not restore both text and film');
  checks.push('real 12-second copy/video/disable propagation; no preplay request; coherent fallback and CSP');
}
