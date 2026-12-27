(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const els = {
    content: $('content'), list: $('channel-list'), title: $('title'),
    counter: $('counter'), help: $('help'), modeLabel: $('mode-label'),
    notice: $('notice'), player: $('player'), playerLabel: $('player-label'),
    playerMark: $('player-mark'), playerArt: $('player-art'), playerName: $('player-name'), simulated: $('simulated'),
    playerA11y: $('player-a11y'),
    playerHelp: $('player-help'), language: $('language'), connection: $('connection'),
  };
  const defaults = {
    title: 'Channels', playing: 'Playing',
    unavailable: 'Temporarily unavailable', loading: 'Loading…', connecting: 'Connecting to',
    simulated: 'Playback is simulated', direct_mode: 'TV mode · direct sources',
    direct_playing: 'Playing', direct_available: 'Available', unsupported: 'This source is not supported yet',
    connected: 'Connected', disconnected: 'Disconnected',
    help_menu: '↑ ↓ Select · Enter Tune in · M Menu',
    help_playing: 'Home Return to channels · Back',
    help_unavailable: 'Returning to channels…',
    help_unsupported: 'Home Return to channels',
    browser_unavailable: 'Temporarily unavailable',
    help_browser: 'Home Return to channels',
  };
  let state = null;
  let pendingCount = 0;
  let queue = Promise.resolve();

  function customArtwork(channel) {
    const artwork = document.createElement('span');
    const themes = ['slate', 'red', 'blue', 'dark'];
    artwork.className = 'custom-art custom-art--' + (themes.includes(channel?.tile_style) ? channel.tile_style : 'slate');
    const label = document.createElement('span');
    label.className = 'custom-art-label';
    label.textContent = channel?.tile_title || channel?.tile_label || channel?.name || '?';
    const text = document.createElement('span');
    text.className = 'custom-art-text';
    text.append(label);
    if (channel?.tile_subtitle) {
      const subtitle = document.createElement('span');
      subtitle.className = 'custom-art-subtitle';
      subtitle.textContent = channel.tile_subtitle;
      text.append(subtitle);
    }
    artwork.append(text);
    return artwork;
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
      const unavailable = channel?.status === 'unavailable' || state.playback_state === 'unavailable';
      const loading = !unavailable && (state.playback_state === 'loading' || channel?.status === 'loading');
      els.playerArt.hidden = !loading;
      els.playerMark.hidden = loading;
      els.playerLabel.hidden = unavailable;
      els.playerName.hidden = loading;
      els.playerHelp.hidden = loading;
      els.playerA11y.textContent = loading ? `${channel?.name || ''} — ${strings.loading}` : '';
      if (loading) {
        const artworkKey = JSON.stringify([channel?.id, channel?.symbol, channel?.thumbnail, channel?.icon, channel?.tile_style, channel?.tile_label, channel?.tile_title, channel?.tile_subtitle]);
        if (els.playerArt.dataset.key !== artworkKey) {
          els.playerArt.dataset.key = artworkKey;
          const candidates = [...new Set([channel?.symbol, channel?.thumbnail, channel?.icon].filter(Boolean))];
          const showArtwork = () => {
            if (els.playerArt.dataset.key !== artworkKey) return;
            const src = candidates.shift();
            if (!src) {
              els.playerArt.replaceChildren(customArtwork(channel));
              return;
            }
            const img = document.createElement('img');
            img.alt = '';
            img.onerror = showArtwork;
            img.src = src;
            els.playerArt.replaceChildren(img);
          };
          showArtwork();
        }
      }
      els.player.classList.toggle('loading', loading);
      els.player.classList.toggle('unavailable', unavailable);
      els.playerMark.textContent = loading ? '' : unavailable ? '!' : '▶';
      els.playerLabel.textContent = unavailable ? strings.unavailable
        : loading ? `${strings.connecting} ${channel?.name || ''}…`
        : state.mode === 'simulation' ? strings.playing : strings.direct_playing;
      els.playerName.textContent = channel?.name || '';
      els.simulated.hidden = loading || state.mode !== 'simulation';
      els.simulated.textContent = strings.simulated;
      els.playerHelp.textContent = unavailable ? strings.help_unavailable : strings.help_playing;
      return;
    }

    els.player.classList.remove('loading', 'unavailable');
    els.playerA11y.textContent = '';
    els.title.textContent = strings.title;
    els.modeLabel.hidden = state.mode !== 'simulation';
    els.modeLabel.textContent = strings.simulated;
    els.counter.textContent = channels.length ? `${Math.max(0, selected + 1)} / ${channels.length}` : '';
    els.help.textContent = strings.help_menu;
    els.list.replaceChildren();
    channels.forEach((channel, index) => {
      const card = document.createElement('div');
      card.className = 'channel' + (index === selected ? ' selected' : '')
        + (channel.status === 'unavailable' ? ' unavailable' : '');
      card.setAttribute('role', 'option');
      card.setAttribute('aria-selected', String(index === selected));
      card.setAttribute('aria-label', (channel.number ? channel.number + ' — ' : '') + (channel.name || '') +
        (channel.status === 'unavailable' ? ' — ' + strings.unavailable : ''));
      const icon = document.createElement('div');
      icon.className = 'channel-icon';
      icon.append(customArtwork(channel));
      const thumbnail = channel.thumbnail || channel.icon;
      icon.classList.toggle('has-thumbnail', Boolean(channel.thumbnail) || !thumbnail);
      if (thumbnail) {
        const image = document.createElement('img');
        image.className = 'channel-thumbnail';
        image.src = thumbnail;
        image.alt = '';
        image.onerror = () => { image.replaceWith(customArtwork(channel)); };
        icon.replaceChildren(image);
      }
      if (channel.symbol) {
        const symbol = document.createElement('img');
        symbol.className = 'channel-symbol';
        symbol.src = channel.symbol;
        symbol.alt = '';
        symbol.onerror = () => symbol.remove();
        icon.append(symbol);
      }
      if (Number.isInteger(channel.number) && channel.number > 0) {
        const number = document.createElement('span');
        number.className = 'channel-number';
        number.textContent = String(channel.number);
        number.setAttribute('aria-hidden', 'true');
        icon.append(number);
      }
      const status = document.createElement('div');
      status.className = 'channel-status';
      const key = String(channel.status || '').toLowerCase();
      if (key === 'unavailable') {
        status.textContent = strings.unavailable;
        status.classList.add('unavailable');
      } else {
        status.hidden = true;
      }
      card.append(icon, status);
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
    } finally {
      setTimeout(refresh, state?.view === 'playing' ? 250 : 1000);
    }
  }

  window.addEventListener('focus', () => {
    if (state?.view !== 'playing') return;
    // The dashboard window can be raised before the provider window is
    // destroyed. Read the local controller state before Firefox paints the
    // stale loading card; this also picks up a channel change made by the
    // global remote-key handler while this page was unfocused.
    try {
      const request = new XMLHttpRequest();
      request.open('GET', '/api/state', false);
      request.send();
      if (request.status === 200) {
        const next = JSON.parse(request.responseText);
        if (!pendingCount) state = next;
        render();
        return;
      }
    } catch (_) {}
    refresh();
  });

  window.tvFormicShowDashboard = () => {
    if (!state) return false;
    state = {
      ...state,
      view: 'menu',
      playback_state: 'stopped',
      playback_error: null,
      channels: state.channels.map(channel => ({
        ...channel,
        status: channel.status === 'loading' ? 'available' : channel.status,
      })),
    };
    render();
    return true;
  };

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
    const action = /^[0-9]$/.test(event.key) ? 'digit_' + event.key : keys[event.key];
    if (!action || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    send(action);
  });
  refresh();
})();
