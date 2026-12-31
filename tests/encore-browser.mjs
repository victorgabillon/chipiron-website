/* Runs inside the existing browser harness; all YouTube requests are intercepted. */
import fs from 'node:fs';
import path from 'node:path';

export async function checkEncore({send,evaluate,wait,click,tapBoard,checks,youtubeRequests,output,port}) {
  const url = `http://127.0.0.1:${port}/ecosystem`;
  const assert = (ok, message) => {if (!ok) throw Error(message); checks.push(message);};
  const key = async (name, code) => {
    await send('Input.dispatchKeyEvent',{type:'keyDown',key:name,code:name,windowsVirtualKeyCode:code});
    await send('Input.dispatchKeyEvent',{type:'keyUp',key:name,code:name,windowsVirtualKeyCode:code});
  };
  const closed = () => wait("!document.querySelector('#encore-room').open && !document.querySelector('iframe') && location.hash!=='#encore' && document.activeElement.id==='encore-door'", 'cinema closes, destroys player and returns photo focus');
  const screenshot = async name => {
    const shot = await send('Page.captureScreenshot',{format:'png'});
    fs.writeFileSync(path.join(output, name+'.png'),Buffer.from(shot.data,'base64'));
  };
  await send('Page.navigate',{url});
  await wait("document.querySelector('#encore-door img')?.naturalWidth===720", 'original expedition photo loaded');
  assert(youtubeRequests.length===0, 'No YouTube request before discovery');
  for (const width of [1440,768,390,320]) {
    await send('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width<600});
    await evaluate('scrollTo(0,0)');
    assert(await evaluate(`document.documentElement.scrollWidth<=${width} && document.querySelectorAll('.project-card').length===6`), `six cards and no page overflow at ${width}px`);
    const photo = await evaluate("parseFloat(getComputedStyle(document.querySelector('#encore-door')).width)");
    assert(width<600 ? photo===84 : photo>=140 && photo<=165, `photo width ${photo}px at ${width}px`);
    await screenshot(`encore-ecosystem-${width}`);
    await tapBoard('#encore-door', width<600);
    await wait("document.querySelector('#encore-room').open && !document.querySelector('iframe')", `photo opens poster only at ${width}px`);
    await wait("document.querySelector('.encore-poster img').naturalWidth===1600", 'original film poster loaded');
    assert(youtubeRequests.length===0, 'Discovering cinema does not contact YouTube');
    assert(await evaluate(`document.querySelector('#encore-room').scrollWidth<=${width} && [...document.querySelectorAll('.encore-acts button,.encore-exit')].every(e=>{const r=e.getBoundingClientRect();return r.width>=44&&r.height>=44&&r.left>=0&&r.right<=${width}})`), `cinema fits and touch targets >=44px at ${width}px`);
    await screenshot(`encore-cinema-${width}`);
    await click('.encore-exit'); await closed();
  }
  await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await evaluate("document.querySelector('#encore-door').focus()");
  await key('Enter',13);
  await wait("document.querySelector('#encore-room').open && document.activeElement.classList.contains('encore-poster')", 'keyboard Enter opens dialog with poster focus');
  await key('Tab',9);
  assert(await evaluate("document.activeElement.dataset.start==='0'"), 'Tab reaches first chapter');
  await key('Tab',9);
  assert(await evaluate("document.activeElement.dataset.start==='180'"), 'Tab reaches second chapter');
  await key('Tab',9);
  assert(await evaluate("document.querySelector('#encore-room').contains(document.activeElement) || document.activeElement===document.body"), 'Tab cannot focus inert page controls (browser chrome remains accessible)');
  await tapBoard('[data-start="180"]',true);
  await wait("document.querySelector('iframe')?.src.includes('start=180')", 'touch chapter II starts at 180 seconds');
  await wait('document.querySelector("iframe").contentWindow!==null', 'embedded frame created');
  assert(await evaluate("document.querySelector('iframe').allowFullscreen && document.querySelector('iframe').referrerPolicy==='strict-origin-when-cross-origin' && document.querySelector('iframe').src.includes('controls=1') && document.querySelector('iframe').getBoundingClientRect().height>=200"), 'native controls/fullscreen/origin referrer and minimum player size');
  await click('[data-start="0"]:not(.encore-poster)');
  await wait("document.querySelectorAll('iframe').length===1 && document.querySelector('iframe').src.includes('start=0')", 'chapter I replaces player at zero');
  assert(await evaluate("document.activeElement.classList.contains('encore-exit')"), 'play retains site close focus; cross-origin keyboard is not intercepted');
  await key('Escape',27); await closed();
  await click('#encore-door');
  await click('.encore-poster');
  await wait("document.querySelector('iframe')?.src.includes('start=0')", 'Voir le film starts at zero');
  await evaluate('history.back()'); await closed();
  await evaluate('history.forward()');
  await wait("document.querySelector('#encore-room').open && !document.querySelector('iframe')", 'Forward restores poster without replay');
  await click('.encore-exit'); await closed();
  await evaluate("history.replaceState(null,'','#retained')");
  await click('#encore-door');
  await key('Escape',27); await closed();
  assert(await evaluate("location.hash==='#retained'"), 'closing preserves previous page fragment');
  await send('Page.navigate',{url:url+'#encore'});
  await wait("document.querySelector('#encore-room').open && !document.querySelector('iframe')", 'shared direct URL opens poster without playback');
  await click('.encore-poster');
  await wait("Boolean(document.querySelector('iframe'))", 'player before leaving page');
  await send('Page.navigate',{url:`http://127.0.0.1:${port}/about`});
  await wait("document.querySelector('.search-illustration')!==null", 'navigate away from active cinema');
  await evaluate('history.back()');
  await wait("document.querySelector('#encore-room')?.open && !document.querySelector('iframe')", 'document Back/BFcache restores cinema without playback');
  await click('.encore-exit'); await closed();
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  await evaluate("document.querySelector('#encore-door').focus()");
  assert(await evaluate("getComputedStyle(document.querySelector('#encore-door'),'::after').animationName==='none' && getComputedStyle(document.querySelector('#encore-door')).transform==='none'"), 'reduced motion disables reflection and movement');
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'no-preference'}]});
  await evaluate("document.querySelector('#encore-door').blur();document.querySelector('#encore-door').focus()");
  assert(await evaluate("getComputedStyle(document.querySelector('#encore-door'),'::after').animationIterationCount==='1'"), 'reflection animation runs once, not continuously');
  assert(await evaluate("document.querySelector('#encore-door').getAnimations({subtree:true}).some(a=>a.animationName==='encore-glint' && a.effect.getKeyframes().filter(k=>Number(k.opacity)>.9).length===2)"), 'lens animation contains exactly two brief reflections');
  await click('#encore-door');
  await send('Emulation.setDeviceMetricsOverride',{width:768,height:320,deviceScaleFactor:1,mobile:true});
  assert(await evaluate("[...document.querySelectorAll('.encore-acts button,.encore-top')].every(e=>e.getBoundingClientRect().height>0) && document.querySelector('#encore-room').scrollWidth<=768"), 'short landscape retains title and both chapters');
  // Contrast uses the darkest foreground against the brightest possible room background.
  const luminance = hex => {const a=hex.match(/../g).map(x=>parseInt(x,16)/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);return .2126*a[0]+.7152*a[1]+.0722*a[2];};
  for (const [fg,bg,min,label] of [['e4ba78','265553',4.5,'chapter numerals'],['ffeaca','265553',4.5,'chapter text'],['ffe39c','265553',3,'cinema focus'],['006757','f8f6ef',3,'photo focus']]) {
    const ratio=(luminance(fg)+.05)/(luminance(bg)+.05);
    assert(Math.max(ratio,1/ratio)>=min, `${label} contrast >=${min}:1`);
  }
  await click('.encore-exit'); await closed();
  assert(youtubeRequests.length>=3 && youtubeRequests.every(x=>x.startsWith('https://www.youtube-nocookie.com/embed/_-OYOEZ-cIw?')), 'only exact nocookie film URL requested; all requests intercepted');
  const requested = youtubeRequests.length;
  await send('Emulation.setScriptExecutionDisabled',{value:true});
  await send('Page.navigate',{url});
  await wait("document.querySelector('noscript a')?.getBoundingClientRect().height>0", 'no-JavaScript fallback visibly available');
  assert(await evaluate("document.querySelector('noscript a').href==='https://www.youtube.com/watch?v=_-OYOEZ-cIw' && !document.querySelector('iframe')"), 'no-JavaScript exact YouTube fallback, no embed');
  assert(youtubeRequests.length===requested, 'no-JavaScript page makes no YouTube request');
  await send('Emulation.setScriptExecutionDisabled',{value:false});
}
