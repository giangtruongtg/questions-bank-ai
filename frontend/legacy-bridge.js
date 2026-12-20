// Reuse existing workspace tools inside the React dashboard.
(() => {
  const params = new URLSearchParams(location.search);
  const panel = params.get('panel');
  const panels = ['add-panel','search-panel','bank-panel','exam-panel','exam-history-panel'];
  if (!panels.includes(panel)) return;
  if (params.get('embedded') === '1') {
    document.body.classList.add('embedded');
    const style = document.createElement('style');
    style.textContent = `
      body.embedded { margin:0; min-height:0; background:transparent; }
      .embedded .topbar,.embedded .app-sidebar,.embedded .hero,.embedded footer { display:none!important; }
      .embedded .app-shell { display:block; min-height:0; }
      .embedded .app-content,.embedded main.app-main { display:block; width:100%; min-width:0; max-width:none; margin:0; padding:0; }
      .embedded .panel { margin:0; background:rgba(248,251,255,.97); border:1px solid #cbdced; border-radius:16px; }
      .embedded .panel-heading { margin-bottom:18px; }
      @media(max-width:600px) { .embedded .panel { padding:16px; } }
    `;
    document.head.appendChild(style);
  }
  const button = Array.from(document.querySelectorAll('.tab[data-panel]')).find(item => item.dataset.panel === panel);
  if (button) button.click();
})();
