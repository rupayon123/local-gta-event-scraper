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

  const css = `
    :host{all:initial;color-scheme:dark}
    *,*::before,*::after{box-sizing:border-box}
    dialog{position:fixed;inset:0;margin:auto;width:min(500px,calc(100vw - 24px));height:fit-content;
      max-height:calc(100vh - 24px);max-height:calc(100dvh - 24px);padding:0;background:#0e1b2c;color:#edf6ff;
      border:1px solid #34536d;border-radius:16px;overflow:auto;overscroll-behavior:contain;
      font:400 16px/1.45 system-ui,sans-serif;box-shadow:0 28px 100px #02091180;text-align:left}
    dialog::backdrop{background:rgba(3,10,20,.68);backdrop-filter:blur(4px)}
    header{padding:21px 24px 17px;display:flex;align-items:flex-start;justify-content:space-between;gap:10px;border-bottom:1px solid #273d53}
    h2{font-size:25px;font-weight:650;line-height:1.2;letter-spacing:-.8px;margin:5px 0 0}
    .project{color:#84ddfa;font-size:13px;font-weight:600;display:flex;align-items:center;gap:7px;overflow-wrap:anywhere}
    .project::before{content:'';width:8px;height:8px;border-radius:50%;background:#70ddfc;box-shadow:0 0 10px #46ceff80}
    button,input,select,textarea{font:inherit}
    button{cursor:pointer;font-size:15px;line-height:1.25;border:0;border-radius:8px;min-height:44px;font-weight:650;padding:11px 18px}
    .close{width:44px;height:44px;margin:-5px -8px 0 0;padding:0;background:none;color:#ccdeee;font-size:27px;font-weight:400}
    .close:hover{background:#1c3248}
    form,#receipt{padding:18px 24px 22px;display:grid;gap:14px}
    [hidden]{display:none!important}
    .pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}
    label{display:grid;gap:6px;font-size:14px;font-weight:600;min-width:0}
    input,select,textarea{padding:10px 11px;width:100%;min-width:0;min-height:44px;font-size:16px;font-weight:400;border:1px solid #405b74;background:#091524;color:#edf6ff;border-radius:8px}
    textarea{min-height:100px;resize:vertical}
    input::placeholder,textarea::placeholder{color:#93a8bc;opacity:1}
    :focus-visible{outline:2px solid #7be2ff;outline-offset:3px}
    p{margin:0;overflow-wrap:anywhere}
    .help{color:#b6c9da;font-size:13px}
    .error{color:#ffc1ca;font-size:14px}
    .primary{background:#83e1ff;color:#062438;min-height:46px}
    .primary:hover{background:#b0efff}
    button:disabled{opacity:.7;cursor:progress}
    #receipt strong{font:600 17px/1.5 ui-monospace,monospace;color:#88ebc7}
    #receipt{padding-block:26px}
    nav{display:flex;align-items:center;justify-content:space-between;gap:8px}
    nav a{color:#9ae2fa;font-size:14px}
    @media(max-width:480px){form,#receipt{padding:16px;gap:12px}header{padding:17px 16px}.pair{grid-template-columns:1fr;gap:10px}}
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
          <div><div class="project"></div><h2 id="heading" tabindex="-1">Report an issue</h2></div>
          <button type="button" class="close" aria-label="Close ticket form">×</button>
        </header>
        <form>
          <div class="pair">
            <label>Name (optional)<input name="name" maxlength="100" autocomplete="name" placeholder="Your name"></label>
            <label>Issue type<select name="category">
              <option value="bug">Bug</option><option value="content">Incorrect information</option>
              <option value="accessibility">Accessibility</option><option value="feature">Suggestion</option>
              <option value="other">Other</option>
            </select></label>
          </div>
          <label>Summary<input name="title" maxlength="120" required placeholder="A short title for the issue"></label>
          <label>Details<textarea name="description" rows="4" required placeholder="What happened? What did you expect?"></textarea></label>
          <mc-screenshots></mc-screenshots>
          <p class="help">This goes directly to Rupayon’s private inbox. Keep sensitive details out of your report and screenshots.</p>
          <div hidden><input name="website" autocomplete="off" tabindex="-1" aria-label="Leave blank"></div>
          <p class="error" role="alert" hidden></p>
          <button class="primary" type="submit">Submit ticket</button>
        </form>
        <div id="receipt" hidden role="status">
          <p>Your ticket is in Rupayon’s inbox. Keep this reference for follow-up.</p>
          <strong></strong>
          <button class="primary" type="button">Done</button>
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
    shadow.querySelector('.project').textContent = products[project];
    close.onclick = () => dialog.close();
    receipt.querySelector('button').onclick = () => dialog.close();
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
      submit.textContent = 'Submitting…';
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
          error.textContent = result.error || 'Could not confirm delivery. Please retry.';
          error.hidden = false;
          return;
        }
        form.hidden = true;
        heading.textContent = 'Ticket submitted';
        receipt.querySelector('strong').textContent = result.id;
        receipt.hidden = false;
        heading.focus();
      } catch {
        error.textContent = 'Could not confirm delivery. Check your connection and submit again.';
        error.hidden = false;
      } finally {
        clearTimeout(timer);
        submit.disabled = close.disabled = false;
        submit.textContent = 'Submit ticket';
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
