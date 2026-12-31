const select = (s, r = document) => r.querySelector(s);
const selectAll = (s, r = document) => [...r.querySelectorAll(s)];

let focusSeconds = 1500;
let focusDuration = 1500;
let focusInterval = null;

function formatTime(value) {
  return `${String(Math.floor(value / 60)).padStart(2, '0')}:${String(value % 60).padStart(2, '0')}`;
}

function notifyToast(msg) {
  window.dispatchEvent(new CustomEvent('studyflow:toast', { detail: msg }));
}

function renderFocus() {
  const running = Boolean(focusInterval);
  const label = formatTime(focusSeconds);
  const progress = Math.max(0, Math.min(1, 1 - focusSeconds / focusDuration));
  const header = select('#timerBtn');
  if (header) header.textContent = `◷ Focus ${label}`;
  selectAll('[data-focus-time]').forEach(n => { n.textContent = label; });
  selectAll('[data-focus-state]').forEach(n => {
    n.textContent = running
      ? 'Focus in progress · stay with it'
      : focusSeconds === focusDuration
        ? 'Ready when you are'
        : 'Paused · pick up your flow';
  });
  selectAll('[data-focus-action]').forEach(n => { n.textContent = running ? 'Pause session' : 'Start session'; });
  selectAll('.timer-ring').forEach(n => { n.style.setProperty('--timer-progress', progress); });
}

function toggleFocus() {
  if (focusInterval) {
    clearInterval(focusInterval);
    focusInterval = null;
    notifyToast('Focus paused');
    renderFocus();
    return;
  }
  focusInterval = setInterval(() => {
    focusSeconds--;
    if (focusSeconds <= 0) {
      clearInterval(focusInterval);
      focusInterval = null;
      focusSeconds = focusDuration;
      notifyToast('Focus session complete! Take a break.');
    }
    renderFocus();
  }, 1000);
  notifyToast('Focus timer started. Tap to pause.');
  renderFocus();
}

function setFocus(minutes) {
  if (focusInterval) {
    clearInterval(focusInterval);
    focusInterval = null;
  }
  focusDuration = minutes * 60;
  focusSeconds = focusDuration;
  renderFocus();
}

function addWelcomeScene() {
  const signal = select('#welcome .signal');
  if (!signal || select('.study-showcase')) return;
  signal.insertAdjacentHTML(
    'afterend',
    '<div class="study-showcase" aria-label="Animated learning workspace preview"><div class="showcase-top"><span class="live-pill"><i></i> LIVE FOCUS</span><span>AI STUDY LOOP</span></div><div class="showcase-body"><div class="showcase-copy"><small>PREDICT · CLUSTER · RECOMMEND</small><strong>Focused revision</strong><span>Targeted weak-topic sprint</span><div class="tiny-progress"><i></i></div></div><div class="orbit-scene"><span class="orbit orbit-a"></span><span class="orbit orbit-b"></span><span class="spark spark-a">✦</span><span class="spark spark-b">✦</span><div class="scene-clock"><b>25:00</b><small>FOCUS</small></div></div></div><div class="showcase-footer"><span><b>7-day</b> adaptive plan</span><span class="streak">↗ Explainable AI</span></div></div>',
  );
}

function addFocusStudio() {
  const content = select('#content');
  const hero = content && select('.hero', content);
  if (!hero || select('#focusStudio')) return;
  hero.insertAdjacentHTML(
    'afterend',
    '<section id="focusStudio" class="card focus-studio" aria-label="Focus timer"><div class="focus-intro"><div class="eyebrow">FOCUS STUDIO</div><h3>Make the next block count.</h3><p class="muted" data-focus-state>Ready when you are</p><div class="session-presets"><button data-focus-preset="25" class="active">25 min</button><button data-focus-preset="45">45 min</button><button data-focus-preset="5">5 min break</button></div></div><div class="timer-stage"><div class="timer-glow"></div><div class="timer-ring"><div class="timer-ring-inner"><small>TIME TO FOCUS</small><b data-focus-time>25:00</b><span>Pomodoro</span></div></div></div><div class="focus-actions"><button class="primary" id="focusStart"><span data-focus-action>Start session</span><span aria-hidden="true">→</span></button><button id="focusReset">Reset</button><small>Small sessions build lasting momentum.</small></div></section>',
  );
  select('#focusStart').addEventListener('click', toggleFocus);
  select('#focusReset').addEventListener('click', () => setFocus(focusDuration / 60));
  selectAll('[data-focus-preset]').forEach(button => {
    button.addEventListener('click', () => {
      setFocus(Number(button.dataset.focusPreset));
      selectAll('[data-focus-preset]').forEach(item => item.classList.toggle('active', item === button));
    });
  });
  renderFocus();
}

function initialise() {
  addWelcomeScene();
  const header = select('#timerBtn');
  if (header) header.addEventListener('click', toggleFocus);
  const content = select('#content');
  if (content) new MutationObserver(addFocusStudio).observe(content, { childList: true });
  renderFocus();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initialise);
} else {
  initialise();
}
