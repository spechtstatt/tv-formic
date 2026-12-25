(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const els = {
    content: $('content'), list: $('channel-list'), title: $('title'),
    eyebrow: $('eyebrow'), counter: $('counter'), help: $('help'),
    notice: $('notice'), player: $('player'), playerLabel: $('player-label'),
    playerName: $('player-name'), simulated: $('simulated'),
    playerHelp: $('player-help'), language: $('language'), connection: $('connection'),
  };
  const defaults = {
    title: 'Channels', playing: 'Playing', available: 'Available',
    unavailable: 'Unavailable', unknown: 'Status unknown', loading: 'Connecting…',
    stale: 'Status needs a refresh',
    simulated: 'Playback is simulated', direct_mode: 'TV mode · direct sources',
    direct_playing: 'Playing', direct_available: 'Available', unsupported: 'This source is not supported yet',
    connected: 'Connected', disconnected: 'Disconnected',
    help_menu: '↑ ↓ Select · Enter Tune in · M Menu',
    help_playing: 'Home Return to channels · Back',
    help_unavailable: 'Enter Retry · Home Return to channels',
    help_unsupported: 'Home Return to channels',
    manual: 'Confirm playback in the player', browser_unavailable: 'Firefox is not ready',
    help_manual: 'Select Play or press Space · Home Return to channels',
    help_unknown: 'Enter Retry · Home Return to channels',
    help_browser: 'Home Return to channels',
  };
  let state = null;
  let pendingCount = 0;
  let queue = Promise.resolve();

  function initials(name) {
    return String(name || '?').trim().split(/\s+/).slice(0, 2)
      .map(part => Array.from(part)[0] || '').join('').toUpperCase() || '?';
  }

  function disconnected() {
    els.connection.textContent = '○';
    els.connection.setAttribute('aria-label', state?.strings?.disconnected || defaults.disconnected);
  }

  function render() {
    if (!state) return;
    const strings = {...defaults, ...(state.strings || {})};
    const channels = Array.isArray(state.channels) ? state.channels : [];
    const selected = Number.isInteger(state.selected_index) ? state.selected_index : -1;
    const playing = state.view === 'playing';

    els.language.textContent = state.language || '';
    if (state.language) document.documentElement.lang = state.language;
    els.connection.textContent = '●';
    els.connection.setAttribute('aria-label', strings.connected);
    els.content.hidden = playing;
    els.player.hidden = !playing;

    if (playing) {
      const channel = channels[selected];
      els.playerLabel.textContent = state.playback_error === 'browser_control_unavailable' ? strings.browser_unavailable
        : state.playback_state === 'unsupported' ? strings.unsupported
        : state.playback_state === 'manual' ? strings.manual
        : state.playback_state === 'unknown' ? strings.unknown
        : channel?.status === 'loading' ? strings.loading
        : channel?.status === 'unavailable' ? strings.unavailable
        : state.mode === 'simulation' ? strings.playing : strings.direct_playing;
      els.playerName.textContent = channel?.name || '';
      els.simulated.hidden = state.mode !== 'simulation';
      els.simulated.textContent = strings.simulated;
      els.playerHelp.textContent = state.playback_error === 'browser_control_unavailable' ? strings.help_browser
        : state.playback_state === 'unsupported' ? strings.help_unsupported
        : state.playback_state === 'manual' ? strings.help_manual
        : state.playback_state === 'unknown' ? strings.help_unknown
        : channel?.status === 'unavailable' ? strings.help_unavailable : strings.help_playing;
      return;
    }

    els.title.textContent = strings.title;
    els.eyebrow.textContent = state.mode === 'simulation' ? strings.simulated : strings.direct_mode;
    els.counter.textContent = channels.length ? `${Math.max(0, selected + 1)} / ${channels.length}` : '';
    els.help.textContent = strings.help_menu;
    els.list.replaceChildren();
    channels.forEach((channel, index) => {
      const card = document.createElement('div');
      card.className = 'channel' + (index === selected ? ' selected' : '')
        + (channel.status === 'unavailable' ? ' unavailable' : '');
      card.setAttribute('role', 'option');
      card.setAttribute('aria-selected', String(index === selected));
      const icon = document.createElement('div');
      icon.className = 'channel-icon';
      icon.textContent = initials(channel.name);
      if (channel.icon) {
        const image = document.createElement('img');
        image.src = channel.icon;
        image.alt = '';
        image.onerror = () => { image.remove(); icon.textContent = initials(channel.name); };
        icon.replaceChildren(image);
      }
      const info = document.createElement('div');
      info.className = 'channel-info';
      const name = document.createElement('div');
      name.className = 'channel-name';
      name.textContent = channel.name || '';
      const status = document.createElement('div');
      status.className = 'channel-status';
      const key = String(channel.status || '').toLowerCase();
      status.textContent = channel.status_stale ? strings.stale
        : key === 'available' ? (state.mode === 'simulation' ? strings.available : strings.direct_available)
        : key === 'unavailable' ? strings.unavailable
        : key === 'loading' ? strings.loading : strings.unknown;
      status.classList.add(key === 'available' ? 'available' : key === 'unavailable' ? 'unavailable' : 'unknown');
      info.append(name, status);
      card.append(icon, info);
      if (index === selected) {
        const tag = document.createElement('span');
        tag.className = 'selected-tag';
        tag.textContent = '●';
        tag.setAttribute('aria-hidden', 'true');
        card.append(tag);
      }
      els.list.append(card);
    });
    els.notice.hidden = !state.message;
    els.notice.textContent = state.message || '';
  }

  async function refresh() {
    try {
      const response = await fetch('/api/state', {cache: 'no-store'});
      if (!response.ok) throw new Error('state request failed');
      const next = await response.json();
      if (!pendingCount) state = next;
      render();
    } catch (_) {
      disconnected();
      if (!state) els.title.textContent = defaults.loading;
    }
  }

  function send(action) {
    pendingCount++;
    const columns = Math.max(1, getComputedStyle(els.list).gridTemplateColumns.split(' ').length);
    queue = queue.then(async () => {
      try {
        const response = await fetch('/api/action', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({action, columns}),
        });
        if (!response.ok) throw new Error('action request failed');
        state = await response.json();
        render();
      } catch (_) {
        disconnected();
      } finally {
        pendingCount--;
      }
    });
  }

  const keys = {
    ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right',
    Enter: 'confirm', Escape: 'back', Backspace: 'back', Home: 'home',
    m: 'menu', M: 'menu', PageUp: 'channel_up', PageDown: 'channel_down',
  };
  window.addEventListener('keydown', event => {
    const action = keys[event.key];
    if (!action || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    send(action);
  });
  refresh();
  setInterval(refresh, 2000);
})();
