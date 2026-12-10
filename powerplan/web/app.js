/* powerplan web: mount the editor on this page with the server's token. */
(function () {
  'use strict';
  const token = document.querySelector('meta[name="powerplan-token"]').content;
  const root = document.getElementById('pp');
  const params = new URLSearchParams(location.search);
  if (params.get('theme') === 'dark' || params.get('theme') === 'light') root.dataset.theme = params.get('theme');
  window.powerplan = window.PowerPlanEditor.mount(root, { transport: window.PowerPlanEditor.httpTransport(token), mode: 'standalone' });
  const sync = () => {
    const d = window.powerplan.state.doc;
    document.title = d ? (d.model.title || d.name) + ' · PowerPlan' : 'PowerPlan';
  };
  setInterval(sync, 1000);
})();
