/* Local controls only: YouTube is contacted after an explicit play gesture. */
(() => {
  const door = document.getElementById('encore-door');
  const room = document.getElementById('encore-room');
  if (!door || !room || !/^[a-zA-Z0-9_-]{11}$/.test(room.dataset.video)) return;
  const screen = room.querySelector('.encore-screen');
  const poster = room.querySelector('.encore-poster');
  const resetPlayer = () => {
    screen.replaceChildren();
    poster.hidden = false;
  };
  const closeRoom = () => {
    resetPlayer();
    if (room.open) room.close();
    door.focus({preventScroll: true});
  };
  const syncLocation = () => {
    if (location.hash === '#encore') {
      if (!room.open) room.showModal();
    } else if (room.open) closeRoom();
  };
  const dismiss = () => {
    closeRoom();
    if (location.hash !== '#encore') return;
    if (history.state?.chipironEncore) history.back();
    else history.replaceState(history.state, '', location.pathname + location.search);
  };
  door.addEventListener('click', event => {
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (location.hash !== '#encore') {
      history.pushState({...history.state, chipironEncore: true}, '', door.href);
    }
    syncLocation();
  });
  room.querySelectorAll('[data-start]').forEach(button => {
    button.addEventListener('click', () => {
      const start = button.dataset.start;
      if (start !== '0' && start !== '180') return;
      const frame = document.createElement('iframe');
      frame.title = start === '180' ? 'Encore ! — II · Entre nous' : 'Encore ! — I · L’Expédition';
      frame.src = `https://www.youtube-nocookie.com/embed/${room.dataset.video}?autoplay=1&controls=1&fs=1&playsinline=1&start=${start}`;
      frame.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
      frame.allowFullscreen = true;
      frame.referrerPolicy = 'strict-origin-when-cross-origin';
      poster.hidden = true;
      screen.replaceChildren(frame);
      // Keep Escape available in the room; native player controls remain reachable.
      room.querySelector('.encore-exit').focus({preventScroll: true});
    });
  });
  room.querySelector('.encore-exit').addEventListener('click', dismiss);
  room.addEventListener('cancel', event => {
    event.preventDefault();
    dismiss();
  });
  room.addEventListener('close', () => {
    if (!room.open) {
      resetPlayer();
      door.focus({preventScroll: true});
    }
  });
  window.addEventListener('hashchange', syncLocation);
  window.addEventListener('popstate', syncLocation);
  window.addEventListener('pagehide', closeRoom);
  window.addEventListener('pageshow', syncLocation);
  syncLocation();
})();
