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
  const sendGlyph = glyph('M12 16V3M6 9l6-6 6 6M4 15v5h16v-5',19);
  const lock = glyph('M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3m-4 4v3',16);
  const copy = glyph('M9 9h11v12H9zM5 16H3V3h11v2');
  const check = glyph('m4 12 5 5L20 6');
  // Hand-traced from the creator's family insignia. Keep both flowers stationary
  // as the two fish travel around the common center.
  const koi = `
    <path fill="#0a2838" d="M351 126Q383 140 405 166Q427 178 425 193L407 186Q431 224 431 265Q438 275 437 280L426 271Q418 306 411 324Q406 362 343 382Q370 362 389 327Q374 337 342 344Q371 323 390 301Q400 285 399 265L390 278L393 247Q386 221 359 203Q361 219 372 232Q343 225 338 188L326 176Q310 163 316 142Q322 117 351 126Z"/>
    <path d="M323 131Q336 113 355 129M319 158Q329 178 356 182Q380 189 395 218Q409 241 399 265M362 179Q404 201 417 264M392 156Q405 174 407 186M368 171Q392 182 405 201M338 188L359 203M393 247L399 265M390 301Q403 286 409 272"/>
    <circle cx="341" cy="148" r="13.5" fill="#081824"/>
    <path class="detail" d="M328 151Q327 134 341 135M341 192Q345 213 359 221M348 197Q352 212 363 223M403 168L420 185M398 162L414 183M406 196Q424 232 424 265M404 217Q414 237 413 248M400 294Q395 313 373 329M397 300Q389 314 360 334M407 296Q403 341 365 368M410 309Q400 347 377 359M399 308L389 327"/>
  `;
  const flowers = `
    <path fill="#0b2b3c" d="M275 223Q218 219 238 119L258 124Q263 115 275 120Q286 113 293 119Q309 111 315 143Q320 184 290 220Z"/>
    <path d="M258 124Q230 182 253 217M275 120Q232 177 254 217M275 120Q313 160 288 220M293 119Q306 133 307 150M316 156Q325 193 290 220"/>
    <path fill="#93ecf5" fill-opacity=".22" d="M233 218Q258 218 270 225L277 213L282 222L313 216Q309 226 292 230Q278 233 279 271H274Q276 232 262 230Q240 227 233 218Z"/>
    <path class="detail" d="M244 222Q273 222 276 246M301 221Q280 224 276 246M277 222V242"/>
    <path fill="#0c2b40" d="M241 307Q231 303 225 286Q235 286 241 292L239 274Q260 277 274 305Q300 276 330 279L332 294L349 300Q348 313 327 324L330 347Q343 362 339 386L323 381L325 395Q308 395 292 374L268 377Q253 393 236 393L237 376L221 377Q217 358 237 344Z"/>
    <path d="M238 289Q245 301 254 309M331 294Q309 301 300 317M323 381Q318 365 300 354M237 376Q246 367 256 355"/>
    <g fill="#0b283a" stroke-linejoin="round">
      <path d="M281 336Q249 359 223 356L222 345L209 327Q232 293 281 336Z"/>
      <path d="M281 336Q311 301 349 320L341 339L353 352Q316 372 281 336Z"/>
      <path d="M281 336Q317 372 298 407L285 398L276 409Q241 402 281 336Z"/>
      <path d="M281 336Q244 307 267 262L281 273L294 260Q320 294 281 336Z"/>
    </g>
    <path class="detail" d="M229 333Q260 327 281 336Q313 330 331 337M271 285Q271 314 281 336L292 290M268 388L281 336Q292 349 295 385M244 348L281 336L318 351M264 316L298 354M260 356L302 315"/>
    <circle cx="281" cy="336" r="6" fill="currentColor"/>
  `;
  // The back koi disappears behind the opaque petals. The other one passes
  // in front. Keep the paths in the original drawing's coordinate system.
  function swimmer(layer) {
    return `<g class="fish ${layer}">
      <g transform="${layer === 'back' ? 'rotate(180 274 255)' : 'rotate(0)'}">
        <g class="wake" opacity="0" stroke="currentColor" fill="none" transform="rotate(-62 277 263)">
          <g style="filter:blur(8px)">
            <circle cx="277" cy="263" r="132" stroke-width="25" opacity=".49" stroke-dasharray="405 430"/>
            <circle cx="277" cy="263" r="140" stroke-width="11" opacity=".7" stroke-dasharray="240 650"/>
          </g>
          <g style="filter:blur(2.6px)">
            <circle cx="277" cy="263" r="131" stroke-width="10" opacity=".78" stroke-dasharray="295 550"/>
            <circle cx="277" cy="263" r="124" stroke-width="5" opacity=".56" stroke-dasharray="170 615"/>
            <circle cx="277" cy="263" r="147" stroke-width="4" opacity=".76" stroke-dasharray="325 610"/>
          </g>
          <path stroke="#e0ffff" opacity=".66" stroke-width="2.3" d="M410 263A133 133 0 0 1 319 389M409 206A144 144 0 0 1 418 291"/>
        </g>
        <g class="body">${koi}</g>
      </g>
    </g>`;
  }
  const crest = `<g fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round">
    ${swimmer('back')}
    <g class="flowers">${flowers}</g>
    ${swimmer('front')}
  </g>`;
  const emblemStyles = `
    :host{display:inline-grid;place-items:center;aspect-ratio:1;position:relative;pointer-events:none;color:inherit}
    svg{display:block;width:100%;height:100%;overflow:visible;color:inherit;filter:drop-shadow(0 0 5px #36dffc42)}
    .detail{stroke-width:2.1;opacity:.82}
    .flowers{color:#ddfaff}
    .badge{opacity:0;transform-origin:305px 288px}
    :host([small]) .seal g{stroke-width:7.5}
    :host([small]) .detail{display:none}
    :host([phase="sent"]) .badge{opacity:1}
    :host([phase="sent"]) svg,:host([green]) svg{color:#72f5c6}
    :host([phase="sending"]) svg{color:#62c5ff}
    :host([phase="idle"]) .wake,:host([small]) .wake{display:none}
  `;
  const clamp01 = n => Math.min(1,Math.max(0,n));
  function ease(n) { const x=clamp01(n); return x*x*(3-2*x); }
  // The dashboard and ticket receipts share a single swim. Add three turns
  // over a steady orbit, changing colour only while both wakes are at full blur.
  const cruise = 78;
  const rise = .62, hold = .32, fall = .96;
  const duration = rise + hold + fall;
  const peak = 1080 / (rise / 2 + hold + fall / 2);
  // Integral of smoothstep, so position and speed stay continuous at every
  // boundary and when a second tap arrives in the middle of a turn.
  function travel(x) { return x*x*x*(1-.5*x); }
  function spinAt(t, {angle, speed, tint, target}) {
    const up=clamp01(t/rise), down=clamp01((t-rise-hold)/fall);
    return {
      angle:angle + rise*(speed*up+(peak-speed)*travel(up))
        + peak*(hold*clamp01((t-rise)/hold)+fall*(down-travel(down))),
      speed:speed+(peak-speed)*ease(up)-peak*ease(down),
      tint:tint+(target-tint)*ease((t-.52)/.51)
    };
  }
  // The outline is drawn with absolute M/L/Q points. Each cross-section
  // follows the preceding one, with the largest lateral stroke at the fork.
  function rig(path) {
    const rest=path.getAttribute('d');
    const parts=rest.split(/(\d+ \d+)/g);
    const joints=[];
    for(let i=1;i<parts.length;i+=2){
      const [x,y]=parts[i].split(' ').map(Number);
      const dx=x-277,dy=y-263;
      const distance=Math.hypot(dx,dy);
      const u=clamp01((Math.atan2(dy,dx)+.87)/1.95);
      const flex=(2.4+19*u*u)*(y>311 && x<380 ? 1.15 : 1);
      joints.push({x,y,i,wx:dx*flex/distance,wy:dy*flex/distance,lag:u*5.4});
    }
    return (phase,strength)=>{
      if(!strength){path.setAttribute('d',rest);return;}
      for(const {x,y,i,wx,wy,lag} of joints){
        const beat=Math.sin(phase-lag)*strength;
        parts[i]=(x+wx*beat).toFixed(2)+' '+(y+wy*beat).toFixed(2);
      }
      path.setAttribute('d',parts.join(''));
    };
  }
  class Insignia extends HTMLElement {
    static get observedAttributes() {return ['phase','green'];}
    constructor(){
      super();
      const shadow=this.attachShadow({mode:'open'});
      shadow.innerHTML=`<svg aria-hidden="true" viewBox="0 0 344 344" xmlns="http://www.w3.org/2000/svg">
        <g class="seal"><g transform="translate(-105 -91)">${crest}</g></g>
        <g class="badge" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="305" cy="288" r="37" fill="#062631" stroke="currentColor" stroke-width="6"/>
          <path d="m286 289 12 12 25-27" stroke="currentColor" stroke-width="7" fill="none"/>
        </g>
      </svg>`;
      addStyles(shadow,emblemStyles);
      this.svg=shadow.querySelector('svg');
      this.badge=shadow.querySelector('.badge');
      this.reduced=matchMedia('(prefers-reduced-motion: reduce)');
      this.onPreference=()=>{
        if(this.reduced.matches)this.stop();
        else if(this.getAttribute('phase')!=='sent')this.play();
      };
      this.frame=()=>this.paint(performance.now());
    }
    connectedCallback(){
      if(this.hasAttribute('small'))return;
      this.reduced.addEventListener?.('change',this.onPreference);
      this.play();
    }
    disconnectedCallback(){
      this.reduced.removeEventListener?.('change',this.onPreference);
      this.stop();
    }
    attributeChangedCallback(name,oldPhase,phase){
      if(!this.isConnected || oldPhase===phase)return;
      if(name==='green'){
        if(this.running && this.getAttribute('phase')==='swimming') {
          this.startSpin(Number(this.hasAttribute('green')), performance.now());
        }
      } else this.play();
    }
    startSpin(target, now){
      this.spin={...this.motion,target,start:now};
    }
    stop(){
      cancelAnimationFrame(this.raf);
      this.running=false;
      this.spin=null;
      this.svg.style.removeProperty('color');
      this.badge.style.removeProperty('opacity');
      this.badge.style.removeProperty('transform');
      for(const fish of this.fish||[]){
        fish.group.removeAttribute('transform');
        fish.body.removeAttribute('opacity');
        fish.body.style.removeProperty('filter');
        fish.wake.setAttribute('opacity','0');
        fish.flex.forEach(bend=>bend(0,0));
      }
    }
    play(){
      const phase=this.getAttribute('phase');
      if(this.reduced.matches || !['swimming','sending','sent'].includes(phase))return this.stop();
      if(!this.fish)this.fish=Array.from(this.shadowRoot.querySelectorAll('.fish'),group=>({
        group,body:group.querySelector('.body'),wake:group.querySelector('.wake'),
        flex:Array.from(group.querySelectorAll('.body path'),rig)
      }));
      cancelAnimationFrame(this.raf);
      const now=performance.now();
      if(phase!=='sent'||!this.running){
        this.begin=now;
        this.motion={angle:0,speed:0,tint:Number(this.hasAttribute('green'))};
        this.spin=null;
      }
      this.running=true;
      this.sent=phase==='sent'?now:null;
      if(this.sent!==null)this.startSpin(1,now);
      this.paint(now);
    }
    paint(now){
      if(!this.running)return;
      const age=Math.max(0,now-this.begin)/1000;
      const t=this.sent===null?0:Math.max(0,now-this.sent)/1000;
      if(this.spin){
        const elapsed=Math.max(0,(now-this.spin.start)/1000);
        this.motion=spinAt(elapsed,this.spin);
        if(elapsed>=duration){
          this.motion.angle%=360;
          this.motion.speed=0;
          this.spin=null;
        }
      }
      const {angle,speed,tint}=this.motion;
      const blur=ease((speed-145)/630);
      const lift=ease(age/.24);
      const orbit=age*cruise;
      const phase=age*7.4+orbit*Math.PI/180*.67;
      this.svg.style.color='rgb('+Math.round(98+16*tint)+','+Math.round(197+48*tint)+','+Math.round(255-57*tint)+')';
      for(const [index,fish] of this.fish.entries()){
        // A small changing radius carries the fins across the petal edges.
        const stroke=phase+index*2.36;
        const scale=1-lift*(.065+.035*Math.sin(stroke*.5)*(1-blur));
        const turn=-orbit-angle+lift*(1-blur)*Math.sin(stroke)*2.8;
        fish.group.setAttribute('transform',`translate(277 263) rotate(${turn}) scale(${scale}) translate(-277 -263)`);
        fish.wake.setAttribute('opacity',String(blur));
        fish.body.setAttribute('opacity',String((1-blur)*(1-(index?0:.13)*lift)));
        fish.body.style.filter=blur>.03?'blur('+(blur*5).toFixed(1)+'px)':'none';
        if(blur<.999)fish.flex.forEach(bend=>bend(stroke,lift));
      }
      const check=ease((t-duration)/.32);
      this.badge.style.opacity=String(check);
      this.badge.style.transform='scale('+(0.54+.46*check+.14*Math.sin(check*Math.PI))+')';
      this.raf=requestAnimationFrame(this.frame);
    }
  }
  customElements.define('mc-insignia', Insignia);
  const core = '<mc-insignia small aria-hidden="true" class="core"></mc-insignia>';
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
    .core{width:64px;height:64px;flex:none;display:grid;place-items:center;color:var(--cyan);position:relative;background:radial-gradient(#36c9f53d 0%,transparent 65%)}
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
    .email-note{font-size:13px;color:#adc4d6;margin-top:-8px}
    .help svg{color:var(--cyan);margin-top:1px;flex:none}
    .error{color:#ffc1ca;font-size:14px}
    .primary{background:linear-gradient(105deg,#88efff,#62d8fa);color:#042337;min-height:48px;font-size:16px;box-shadow:0 3px 18px #35c7f621}
    .primary:hover{background:#a3eeff}
    button:disabled{opacity:.62;cursor:progress}
    #receipt{position:relative;text-align:center}
    .stage{height:211px;display:flex;justify-content:center;align-items:center;position:relative;background-image:radial-gradient(ellipse at 50% 50%,#0c637955,transparent 70%),linear-gradient(#79e2ff08 1px,transparent 1px),linear-gradient(90deg,#79e2ff08 1px,transparent 1px);overflow:hidden}
    .stage::after{content:'';position:absolute;inset:auto 0 0;height:30px;background:linear-gradient(transparent,#091624)}
    .stage .core{width:170px;height:170px;z-index:1}
    .circuit{position:absolute;right:calc(50% + 81px);width:40%;color:var(--cyan)}
    .circuit:last-child{left:calc(50% + 81px);transform:scaleX(-1)}
    .flow{stroke-dasharray:11 179;animation:mc-packet 1.1s linear infinite}
    .pending .delivered{visibility:hidden;pointer-events:none}
    .complete .flow{animation-direction:reverse;animation-iteration-count:2}
    .complete .circuit,.complete .eyebrow{animation:confirm-color .51s .52s ease-in-out both}
    @keyframes confirm-color{from{color:#77eaff}to{color:#72f5c6}}
    .complete .core,.complete .eyebrow,.complete .circuit{color:#72f5d1}
    .complete .core{background:radial-gradient(#36c9f53d,transparent 65%)}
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
    .message .description{min-height:2.9em}
    .pending .message::after{content:"";position:absolute;bottom:95px;width:112px;height:2px;border-radius:2px;background:linear-gradient(90deg,transparent,var(--cyan),transparent);background-size:60% 100%;background-repeat:no-repeat;animation:waiting 1.6s ease-in-out infinite alternate}
    @keyframes waiting{from{background-position:0 0}to{background-position:100% 0}}
    @keyframes mc-packet{from{stroke-dashoffset:12}to{stroke-dashoffset:-178}}
    @media(max-width:480px){form{padding:17px 17px 18px;gap:13px}header{padding:18px 47px 17px 15px;gap:10px}.pair{gap:9px}
      .core{width:54px;height:54px}.close{right:3px;top:7px}h2{font-size:24px}.project{font-size:10px;letter-spacing:.85px}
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
      <dialog aria-labelledby="heading" aria-describedby="invitation">
        <header>
          ${core}
          <div><div class="project"></div><h2 id="heading" tabindex="-1">Submit a ticket</h2></div>
        </header>
        <button type="button" class="close" aria-label="Close ticket form">${closeGlyph}</button>
        <form>
          <p id="invitation">Know of a missing event, have a suggestion, or need help? Let me know.</p>
          <div class="pair">
            <label><span>Name <small>(optional)</small></span><input name="name" maxlength="100" autocomplete="name" placeholder="Your name"></label>
            <label>Topic<select name="category">
              <option value="feature">Suggestion</option><option value="content">Missing or incorrect event</option>
              <option value="bug">Bug</option><option value="accessibility">Accessibility</option>
              <option value="other">Other feedback or help</option>
            </select></label>
          </div>
          <label><span>Email <small>(required)</small></span><input type="email" name="email" autocomplete="email" maxlength="254" required pattern=".+@.+[.].+" placeholder="you@example.com" aria-describedby="email-note"></label>
          <div id="email-note" class="email-note">For one-way updates about this ticket only.</div>
          <label>Summary<input name="title" maxlength="120" required placeholder="What would you like to share?"></label>
          <label>Details<textarea name="description" rows="3" required placeholder="Describe your idea or the issue. Include an event link if you have one."></textarea></label>
          <mc-screenshots></mc-screenshots>
          <p class="help">${lock}<span>This goes directly to Rupayon. Leave sensitive details out of your message and screenshots.</span></p>
          <div hidden><input name="website" autocomplete="off" tabindex="-1" aria-label="Leave blank"></div>
          <p class="error" role="alert" tabindex="-1" hidden></p>
          <button class="primary" type="submit">${sendGlyph} Send ticket</button>
        </form>
        <div id="receipt" hidden>
          <div class="stage" aria-hidden="true">
            ${circuit}
            <mc-insignia class="core"></mc-insignia>
            ${circuit}
          </div>
          <div class="message">
            <div class="eyebrow"></div>
            <h2 id="delivery" tabindex="-1"></h2>
            <p class="description" id="receipt-description"></p>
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
      receipt.querySelector('mc-insignia').setAttribute('phase', success ? 'sent' : editing ? 'idle' : 'sending');
      copyId.disabled = done.disabled = !success;
      form.hidden = header.hidden = !editing;
      dialog.setAttribute('aria-labelledby', editing ? 'heading' : 'delivery');
      dialog.setAttribute('aria-describedby', editing ? 'invitation' : 'receipt-description');
      if (!editing) {
        label.textContent = success ? 'Ticket delivered' : 'Sending ticket…';
        receipt.querySelector('.eyebrow').textContent = success ? 'Saved to database' : 'Mission Control';
        receipt.querySelector('.description').textContent = success
          ? 'Thanks for your feedback. Your ticket is in the private inbox.'
          : 'Sending your ticket to the private inbox.';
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
      payload.email = payload.email.trim();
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
    count('open');
  }

  // One anonymous count per document, plus one per popup opening. Never send
  // a page URL, ticket, visitor identifier or browser storage to this endpoint.
  function trafficSite() {
    if (location.origin === hub) return /^\/report\/?$/.test(location.pathname) ? 'mission-control' : null;
    if (location.origin === 'https://rupayon123.github.io') {
      const project = location.pathname.split('/')[1];
      return ['project-dex','sakura','weekzer0'].includes(project) ? project : null;
    }
    return new Map([
      ['https://local-gta-event-scraper.pages.dev', 'local-gta-events'],
      ['https://gta-free-stem.pages.dev', 'gta-free-stem'],
      ['https://weekzer0-frosh-live.vercel.app', 'frosh-demo'],
      ['https://lassonde-frosh.vercel.app', 'lassonde'],
      ['https://lassonde-frosh-2026.vercel.app', 'lassonde-2026'],
      ['https://piphacklup.vercel.app', 'piphacklup'],
      ['https://all-in-one-resume-builder-job-assis.vercel.app', 'resume-assistant']
    ]).get(location.origin);
  }
  function count(kind) {
    if (navigator.globalPrivacyControl || navigator.doNotTrack === '1' || window.doNotTrack === '1') return;
    const site = trafficSite();
    if (!site) return;
    void fetch(hub + '/api/traffic/' + site + '/' + kind, {
      method:'POST', mode:'cors', credentials:'omit', referrerPolicy:'no-referrer',
      redirect:'error', keepalive:true
    }).catch(() => {});
  }

  // Ordinary links remain usable without JavaScript, in new tabs and in native wrappers.
  if (!/^https?:$/.test(location.protocol) || window.Capacitor?.isNativePlatform?.()) return;
  if (document.prerendering) document.addEventListener('prerenderingchange', () => count('view'), {once:true});
  else count('view');
  if (location.origin === hub) return;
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
