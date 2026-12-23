// Mission Control public ticket dialog. No account, cookies or email client required.
(() => {
  'use strict';
  if (customElements.get('mc-screenshots')) return;

  const hub = 'https://rupayon-mission-control.rupayon123.chatgpt.site';
  const products = {
    'local-gta-events': 'Local GTA Events',
    'gta-free-stem': 'GTA Free STEM',
    'project-dex': 'Project Dex',
    'meal-mirror': 'MealMirror',
    weekzer0: 'WeekZer0',
    rallyribbon: 'RallyRibbon',
    sakura: 'Sakura',
    'arduino-blocks-lab': 'Arduino Blocks Lab',
    piphacklup: 'PipHackLup',
    'resume-assistant': 'Resume & Job Assistant'
  };

  function addStyles(root, css) {
    if ('adoptedStyleSheets' in root && 'replaceSync' in CSSStyleSheet.prototype) {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(css);
      root.adoptedStyleSheets = [sheet];
    } else {
      const style = document.createElement('style');
      style.textContent = css;
      root.append(style);
    }
  }

  async function prepareImage(file) {
    if (!['image/jpeg','image/png','image/webp'].includes(file.type)) {
      throw new Error('Choose a PNG, JPEG or WebP screenshot.');
    }
    if (file.size > 12 * 1024 * 1024) throw new Error('Choose an image smaller than 12 MB.');
    let bitmap;
    try {
      bitmap = await createImageBitmap(file);
    } catch {
      throw new Error('This image could not be read. Try a different screenshot.');
    }
    try {
      // Re-encoding strips metadata and keeps high-resolution phone captures small.
      const canvas = document.createElement('canvas');
      const ctx = canvas.getContext('2d', { alpha:false });
      for (const edge of [1920, 1440, 1080, 800]) {
        const scale = Math.min(1, edge / Math.max(bitmap.width, bitmap.height));
        canvas.width = Math.max(1, Math.round(bitmap.width * scale));
        canvas.height = Math.max(1, Math.round(bitmap.height * scale));
        ctx.fillStyle = '#fff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        const data = canvas.toDataURL('image/jpeg', .84);
        if (data.startsWith('data:image/jpeg;base64,') && data.length - 23 <= 450 * 1024 * 4 / 3) {
          return {data, preview:canvas};
        }
      }
      throw new Error('Try a smaller screenshot or crop it to the issue.');
    } finally {
      bitmap.close();
    }
  }

  class Screenshots extends HTMLElement {
    constructor() {
      super();
      this.items = [];
      this.busy = false;
      const root = this.attachShadow({mode:'open'});
      root.innerHTML = `
        <div class="drop">
          <input type="file" multiple accept="image/png,image/jpeg,image/webp" id="files" aria-label="Attach screenshots" aria-describedby="hint">
          <label for="files">
            <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="m21 11-9 9a6 6 0 0 1-8.5-8.5l9-9a4 4 0 0 1 5.7 5.7L9 17.4a2 2 0 0 1-2.8-2.8l8.3-8.3"/>
            </svg>
            Attach screenshots
          </label>
          <span id="hint">Optional · Up to 3</span>
        </div>
        <div id="previews"></div><span id="progress" role="status"></span><span id="warning" role="alert"></span>`;
      addStyles(root, `
        :host {display:block;color:#dff4ff;font:500 14px/1.4 system-ui,sans-serif}
        *{box-sizing:border-box}
        .drop{display:flex;gap:6px 12px;align-items:center;justify-content:space-between;flex-wrap:wrap;padding:5px 12px;
          border-radius:9px;border:1px dashed #54778e;background:#0b1b2b;position:relative;min-height:52px}
        .drop:hover,.drop:focus-within{border-color:#72defb;background:#122b40}
        .drop:focus-within{outline:2px solid #72defb;outline-offset:2px}
        input{position:absolute;opacity:0;inset:0;width:100%;height:100%;cursor:pointer}
        input::file-selector-button{cursor:pointer}
        label{display:inline-flex;align-items:center;gap:8px;color:#8de7ff;cursor:pointer}
        #hint,#progress{color:#afc4d6;font-size:13px}
        #warning{color:#ffb5c6}
        #progress:not(:empty),#warning:not(:empty){display:block;margin-top:6px}
        #previews{display:flex;gap:9px;flex-wrap:wrap}
        .card{position:relative;margin-top:8px}
        canvas{display:block;width:86px;height:66px;object-fit:contain;background:#091422;border:1px solid #3f6179;border-radius:7px}
        button{position:absolute;top:0;right:0;width:32px;height:32px;cursor:pointer;background:#0a1727;color:#fff;border:1px solid #7399b3;border-radius:7px;font-size:19px}
        button:focus-visible{outline:2px solid #83e8ff}
      `);
      this.input = root.querySelector('input');
      this.input.addEventListener('change', () => {
        const files = [...this.input.files];
        this.input.value = '';
        this.add(files);
      });
    }

    get screenshots() { return this.items.map(({data}) => ({data})); }

    async add(files) {
      if (this.busy || !files.length) return;
      const warning = this.shadowRoot.querySelector('#warning');
      const progress = this.shadowRoot.querySelector('#progress');
      warning.textContent = '';
      if (files.length + this.items.length > 3) {
        warning.textContent = 'You can attach up to 3 screenshots. Remove one to add another.';
        return;
      }
      this.busy = true;
      this.input.disabled = true;
      progress.textContent = 'Preparing screenshots…';
      try {
        for (const file of files) this.items.push(await prepareImage(file));
      } catch (error) {
        warning.textContent = error.message;
      } finally {
        this.busy = false;
        this.input.disabled = false;
        progress.textContent = '';
        this.render();
      }
    }

    render() {
      const gallery = this.shadowRoot.querySelector('#previews');
      gallery.replaceChildren();
      this.items.forEach(({preview}, index) => {
        const card = document.createElement('div');
        card.className = 'card';
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.setAttribute('aria-label', 'Remove screenshot ' + (index+1));
        remove.textContent = '×';
        remove.onclick = () => {
          this.items.splice(index,1);
          this.shadowRoot.querySelector('#warning').textContent = '';
          this.render();
          this.input.focus();
        };
        card.append(preview,remove);
        gallery.append(card);
      });
    }
  }
  customElements.define('mc-screenshots', Screenshots);

  const glyph = (path, size=18) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${path}"/></svg>`;
  const closeGlyph = glyph('M6 6l12 12M18 6 6 18',20);
  const sendGlyph = glyph('m3 10 18-7-7 18-3-8-8-3Zm8 3L21 3',19);
  const lock = glyph('M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3m-4 4v3',16);
  const copy = glyph('M9 9h11v12H9zM5 16H3V3h11v2');
  const check = glyph('m4 12 5 5L20 6');
  const ring = `<svg class="orb" aria-hidden="true" viewBox="-80 -80 160 160" fill="none" stroke="currentColor">
    <circle r="75" stroke-dasharray="1 4.89" opacity=".58" stroke-width="4"/>
    <circle r="69" opacity=".45"/>
    <g class="spin"><circle r="68" stroke-width="3" stroke-dasharray="55 5 12 34.815"/>
      <path d="m-5-67 5 5 5-5M-5 67l5-5 5 5" fill="currentColor" stroke="none"/>
      <circle cx="68" cy="0" r="2.5" fill="#fff"/></g>
    <circle r="58" opacity=".6" stroke-dasharray="2 4.07" stroke-width="2"/>
    <circle class="reverse" r="51" stroke-width="6" stroke-linecap="butt" stroke-dasharray="20 6.704" opacity=".86"/>
    <circle r="43" stroke-width="1.5"/><circle r="39" opacity=".28"/>
  </svg>`;
  const core = `<div class="core" aria-hidden="true">${ring}<svg class="center" viewBox="0 0 32 32"><path d="M16 27 3 5h26Z" stroke="currentColor" fill="#62e6ff22" stroke-width="1.7" stroke-linejoin="round"/><path d="M16 22 8 8h16Z" fill="#b2f7ff"/></svg></div>`;
  const circuit = `<svg aria-hidden="true" viewBox="0 0 155 94" fill="none" stroke="currentColor" class="circuit">
    <path opacity=".5" d="M0 16h47l25 24h83M3 60h28l14-14h110M32 80h29l26-26h68M58 9h16l25 24h33"/>
    <g fill="currentColor"><circle cx="32" cy="80" r="2"/><circle cx="58" cy="9" r="2"/><circle cx="31" cy="60" r="2"/></g>
    <path class="flow" stroke-width="2.2" stroke-linecap="round" d="M0 16h47l25 24h83M32 80h29l26-26h68"/>
  </svg>`;
  const css = `
    :host{all:initial;color-scheme:dark}
    *,*::before,*::after{box-sizing:border-box}
    dialog{--cyan:#77eaff;--line:#28485d;--mono:ui-monospace,'SFMono-Regular',Menlo,Consolas,monospace;
      position:fixed;inset:0;margin:auto;width:min(500px,calc(100vw - 24px));height:fit-content;
      max-height:calc(100vh - 24px);max-height:calc(100dvh - 24px);padding:0;background:#091624;color:#edf7ff;
      border:1px solid #376078;border-radius:17px;overflow:auto;overscroll-behavior:contain;
      font:400 16px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',system-ui,sans-serif;
      box-shadow:0 32px 100px #000a,0 0 50px #0bb9e21a,inset 0 0 0 2px #77eaff08;text-align:left;scrollbar-width:thin}
    dialog::backdrop{background:rgba(3,11,23,.63);backdrop-filter:blur(3px)}
    [hidden]{display:none!important}
    header,.stage{background:radial-gradient(ellipse at 14% 40%,#14597450,transparent 62%),linear-gradient(#79e2ff08 1px,transparent 1px),linear-gradient(90deg,#79e2ff08 1px,transparent 1px),#0b1d2d;background-size:auto,22px 22px,22px 22px,auto}
    header{padding:20px 56px 20px 21px;display:flex;align-items:center;gap:15px;border-bottom:1px solid var(--line);position:relative}
    header::after{content:'';position:absolute;bottom:-1px;left:24px;height:2px;width:48px;background:var(--cyan);box-shadow:0 0 12px #70eaff99}
    h2{font-size:27px;font-weight:650;line-height:1.22;letter-spacing:-.85px;margin:4px 0 0}
    h2:focus{outline:none}
    .project,.eyebrow{font:600 11px/1.45 var(--mono);letter-spacing:1.3px;text-transform:uppercase;color:var(--cyan);overflow-wrap:anywhere}
    .core{width:59px;height:59px;flex:none;display:grid;place-items:center;color:var(--cyan);position:relative;background:radial-gradient(#36c9f53d 0%,transparent 65%)}
    .core>*{grid-area:1/1;width:100%}
    .orb{overflow:visible;filter:drop-shadow(0 0 5px #26defb72)}
    .core .center{width:39%;filter:drop-shadow(0 0 4px #7eeaff)}
    .spin,.reverse{transform-origin:center;transform-box:fill-box;animation:mc-rotate 18s linear infinite}
    .reverse{animation-duration:28s;animation-direction:reverse}
    button,input,select,textarea{font:inherit}
    button{cursor:pointer;font-size:15px;line-height:1.25;border:0;border-radius:9px;min-height:44px;font-weight:650;padding:11px 18px;display:inline-flex;align-items:center;justify-content:center;gap:9px}
    .close{width:44px;height:44px;position:absolute;right:10px;top:11px;padding:0;background:none;color:#b7cede;z-index:3}
    .close:hover,.copy:hover{color:white;background:#21374c}
    form{padding:21px 24px 22px;display:grid;gap:15px}
    .pair{display:grid;grid-template-columns:1.1fr 1fr;gap:12px}
    label{display:grid;gap:6px;font-size:14px;font-weight:550;min-width:0;color:#deeffb}
    label small{font-size:13px;font-weight:400;color:#a1b9cc}
    input,select,textarea{padding:10px 12px;width:100%;min-width:0;min-height:44px;font-size:16px;font-weight:400;border:1px solid #38556d;background:#07111d;color:#f0faff;border-radius:8px}
    select{cursor:pointer;text-overflow:ellipsis}
    textarea{min-height:98px;resize:vertical}
    input::placeholder,textarea::placeholder{color:#8fa6ba;opacity:1}
    :focus-visible{outline:2px solid var(--cyan);outline-offset:3px}
    p{margin:0;overflow-wrap:anywhere}
    .help{display:flex;align-items:flex-start;gap:8px;color:#acc0d2;font-size:13px;line-height:1.5}
    .help svg{color:var(--cyan);margin-top:1px;flex:none}
    .error{color:#ffc1ca;font-size:14px}
    .primary{background:linear-gradient(105deg,#88efff,#62d8fa);color:#042337;min-height:48px;font-size:16px;box-shadow:0 3px 18px #35c7f621}
    .primary:hover{background:#a3eeff}
    button:disabled{opacity:.62;cursor:progress}
    #receipt{position:relative;text-align:center}
    .stage{height:211px;display:flex;justify-content:center;align-items:center;position:relative;background-image:radial-gradient(ellipse at 50% 50%,#0c637955,transparent 70%),linear-gradient(#79e2ff08 1px,transparent 1px),linear-gradient(90deg,#79e2ff08 1px,transparent 1px);overflow:hidden}
    .stage::after{content:'';position:absolute;inset:auto 0 0;height:30px;background:linear-gradient(transparent,#091624)}
    .stage .core{width:158px;height:158px;z-index:1}
    .stage .center{width:30%}
    .stage .core::before,.stage .core::after{content:'';position:absolute;inset:2%;border:1px solid currentColor;border-radius:50%;opacity:.15}
    .stage .spin{animation-duration:4s}
    .stage .reverse{animation-duration:8s}
    .circuit{position:absolute;right:calc(50% + 73px);width:40%;color:var(--cyan)}
    .circuit:last-child{left:calc(50% + 73px);transform:scaleX(-1)}
    .flow{stroke-dasharray:11 179;animation:mc-packet 1.1s linear infinite}
    .pending .delivered,.complete .sending{display:none!important}
    .pending .center{animation:mc-breathe 1.2s ease-in-out infinite}
    .complete .core::before,.complete .core::after{animation:mc-pulse 1.15s ease-out both}
    .complete .core::after{animation-delay:.26s}
    .complete .orb{animation:mc-lock 1s ease-out both}
    .complete .flow{animation-direction:reverse;animation-iteration-count:1}
    .complete .spin{animation-duration:20s}
    .complete .reverse{animation-duration:25s}
    .complete .tick{stroke-dasharray:1;stroke-dashoffset:0;animation:mc-check .5s ease-out both}
    .complete .core,.complete .eyebrow,.complete .circuit{color:#72f5d1}
    .complete .core{background:radial-gradient(#15d6ab3d,transparent 68%)}
    .message{padding:0 26px 26px;display:grid;justify-items:center;gap:12px}
    .message h2{margin:0;font-size:29px}
    .message p{font-size:15px;color:#c1d6e5;max-width:340px;text-wrap:balance}
    .message .eyebrow{display:flex;align-items:center;gap:9px}
    .eyebrow::before,.eyebrow::after{content:'';width:22px;height:1px;background:currentColor;opacity:.55}
    .delivered.details{display:grid;width:100%;gap:18px;margin-top:9px}
    .reference{display:flex;align-items:center;justify-content:space-between;text-align:left;border:1px solid #2a4a60;background:#07121f;border-radius:10px;padding:11px 11px 11px 15px;gap:6px}
    .reference small{display:block;color:#b2c8d8;font-size:13px;margin-bottom:4px}
    .reference strong{color:#dcf6ff;font:600 16px/1.4 var(--mono);letter-spacing:.25px;overflow-wrap:anywhere;user-select:all}
    .copy{background:#122e41;color:var(--cyan);padding:0;width:44px;flex:none}
    .pending .message{padding-bottom:48px}
    @keyframes mc-rotate{to{transform:rotate(360deg)}}
    @keyframes mc-packet{from{stroke-dashoffset:12}to{stroke-dashoffset:-178}}
    @keyframes mc-pulse{from{opacity:.85;transform:scale(.62)}to{opacity:0;transform:scale(1.75)}}
    @keyframes mc-breathe{50%{transform:translate(2px,-2px);opacity:.6}}
    @keyframes mc-lock{from{transform:rotate(-68deg) scale(.8)}to{transform:rotate(0) scale(1)}}
    @keyframes mc-check{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
    @media(max-width:480px){form{padding:17px 17px 18px;gap:13px}header{padding:18px 47px 17px 15px;gap:10px}.pair{gap:9px}
      .core{width:48px;height:48px}.close{right:3px;top:7px}h2{font-size:24px}.project{font-size:10px;letter-spacing:.85px}
      textarea{min-height:93px}.message{padding:0 17px 18px}.message h2{font-size:26px}.reference strong{font-size:15px}
      .help{font-size:12px}.stage{height:200px}label small{font-size:12px}input,select,textarea{padding:10px}}
    @media(max-width:354px){.pair{grid-template-columns:1fr}h2{font-size:21px}.core{width:41px;height:41px}.reference strong{font-size:13px}}
    @media(max-height:600px){.stage{height:134px}.stage .core{width:112px;height:112px}.message{gap:8px}.delivered.details{gap:12px}}
    @media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
  `;
  function openReport(url, trigger) {
    const project = url.searchParams.get('project');
    const source = url.searchParams.get('source') || 'web';
    const context = (url.searchParams.get('context') || '').trim().slice(0,300);
    const host = document.createElement('div');
    const shadow = host.attachShadow({mode:'open'});
    shadow.innerHTML = `
      <dialog aria-labelledby="heading">
        <header>
          ${core}
          <div><div class="project"></div><h2 id="heading" tabindex="-1">Submit a ticket</h2></div>
        </header>
        <button type="button" class="close" aria-label="Close ticket form">${closeGlyph}</button>
        <form>
          <div class="pair">
            <label><span>Name <small>(optional)</small></span><input name="name" maxlength="100" autocomplete="name" placeholder="Your name"></label>
            <label>Issue type<select name="category">
              <option value="bug">Bug</option><option value="content">Incorrect information</option>
              <option value="accessibility">Accessibility</option><option value="feature">Suggestion</option>
              <option value="other">Other</option>
            </select></label>
          </div>
          <label>Summary<input name="title" maxlength="120" required placeholder="What went wrong?"></label>
          <label>Details<textarea name="description" rows="3" required placeholder="What happened? What did you expect?"></textarea></label>
          <mc-screenshots></mc-screenshots>
          <p class="help">${lock}<span>This goes to Rupayon’s private inbox. Keep sensitive details out of your report and screenshots.</span></p>
          <div hidden><input name="website" autocomplete="off" tabindex="-1" aria-label="Leave blank"></div>
          <p class="error" role="alert" tabindex="-1" hidden></p>
          <button class="primary" type="submit">${sendGlyph} Send ticket</button>
        </form>
        <div id="receipt" hidden>
          <div class="stage" aria-hidden="true">
            ${circuit}
            <div class="core">
              ${ring}
              <svg class="center sending" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="m3 10 18-7-7 18-3-8-8-3Zm8 3L21 3"/></svg>
              <svg class="center delivered" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path class="tick" pathLength="1" d="m5 17 7 7 15-16"/></svg>
            </div>
            ${circuit}
          </div>
          <div class="message">
            <div class="eyebrow"></div>
            <h2 id="delivery" tabindex="-1"></h2>
            <p class="description"></p>
            <div class="delivered details">
              <div class="reference"><div><small id="reference-status" role="status">Ticket number</small><strong></strong></div>
                <button class="copy" type="button" aria-label="Copy ticket number" title="Copy ticket number">${copy}</button>
              </div>
              <button class="primary" type="button">Done</button>
            </div>
          </div>
        </div>
      </dialog>`;
    addStyles(shadow, css);
    const dialog = shadow.querySelector('dialog');
    const form = shadow.querySelector('form');
    const images = shadow.querySelector('mc-screenshots');
    const submit = form.querySelector('[type=submit]');
    const error = form.querySelector('.error');
    const close = shadow.querySelector('.close');
    const heading = shadow.querySelector('#heading');
    const receipt = shadow.querySelector('#receipt');
    const header = shadow.querySelector('header');
    const label = shadow.querySelector('#delivery');
    const ticketId = receipt.querySelector('strong');
    const copyId = receipt.querySelector('.copy');
    const copyStatus = receipt.querySelector('#reference-status');
    const done = receipt.querySelector('.primary');
    function showState(state) {
      const editing = state === 'editing';
      const success = state === 'complete';
      receipt.className = state;
      receipt.hidden = editing;
      copyId.disabled = done.disabled = !success;
      form.hidden = header.hidden = !editing;
      dialog.setAttribute('aria-labelledby', editing ? 'heading' : 'delivery');
      if (!editing) {
        label.textContent = success ? 'Ticket delivered' : 'Sending ticket…';
        receipt.querySelector('.eyebrow').textContent = success ? 'Saved to database' : 'Mission Control';
        receipt.querySelector('.description').textContent = success
          ? 'Your ticket is in Rupayon’s private project inbox.'
          : 'Connecting to Rupayon’s private project inbox.';
        dialog.scrollTop = 0;
        label.focus({preventScroll:true});
      } else {
        error.focus();
      }
    }
    copyId.onclick = async () => {
      try {
        await navigator.clipboard.writeText(ticketId.textContent);
        copyId.innerHTML = check;
        copyStatus.textContent = 'Ticket number copied';
      } catch {
        const range = document.createRange();
        range.selectNodeContents(ticketId);
        const selection = document.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        copyStatus.textContent = 'Select and copy this number';
      }
    };
    function failed(message) {
      error.textContent = message;
      error.hidden = false;
      showState('editing');
    }
    shadow.querySelector('.project').textContent = products[project];
    close.onclick = () => dialog.close();
    done.onclick = () => dialog.close();
    dialog.addEventListener('close', () => {
      host.remove();
      if (trigger.isConnected) trigger.focus({preventScroll:true});
    });
    dialog.addEventListener('keydown', event => event.stopPropagation());
    dialog.addEventListener('cancel', event => { if (submit.disabled) event.preventDefault(); });
    form.addEventListener('paste', event => {
      const files = [...(event.clipboardData?.files || [])];
      if (files.length) {
        event.preventDefault();
        images.add(files);
      }
    });
    let previous = '';
    let requestId;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (submit.disabled) return;
      error.hidden = true;
      if (images.busy) {
        error.textContent = 'Please wait for the screenshots to finish preparing.';
        error.hidden = false;
        return;
      }
      const payload = {...Object.fromEntries(new FormData(form)),project,source,context,screenshots:images.screenshots};
      const signature = JSON.stringify(payload);
      if (signature !== previous) requestId = crypto.randomUUID();
      previous = signature;
      submit.disabled = close.disabled = true;
      showState('pending');
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 30000);
      try {
        const response = await fetch(hub + '/api/tickets', {
          method:'POST', credentials:'omit', referrerPolicy:'no-referrer',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify({...payload,requestId}), signal:controller.signal
        });
        const result = await response.json();
        if (response.status !== 201 || !result.id) {
          failed(result.error || 'Could not confirm delivery. Please retry.');
          return;
        }
        ticketId.textContent = result.id;
        showState('complete');
      } catch {
        failed('Could not confirm delivery. Check your connection and try again.');
      } finally {
        clearTimeout(timer);
        submit.disabled = close.disabled = false;
      }
    });
    document.body.append(host);
    dialog.showModal();
    heading.focus();
  }

  // Ordinary links remain usable without JavaScript, in new tabs and in native wrappers.
  if (location.origin === hub || !/^https?:$/.test(location.protocol) || window.Capacitor?.isNativePlatform?.()) return;
  document.addEventListener('click', event => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const anchor = event.composedPath().find(node => node instanceof HTMLAnchorElement);
    if (!anchor || !anchor.href || !HTMLDialogElement.prototype.showModal) return;
    const url = new URL(anchor.href);
    if (url.origin !== hub || url.pathname !== '/report' || !Object.hasOwn(products, url.searchParams.get('project'))) return;
    if (url.searchParams.has('source') && url.searchParams.get('source') !== 'web') return;
    event.preventDefault();
    event.stopImmediatePropagation();
    openReport(url, anchor);
  }, true);
})();
