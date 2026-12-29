'use strict';

// Keep each button bound to the selected run, including when revisiting history.
window.renderCsvDownloads = (host, run) => {
  const sidebar = host.querySelector('.co-view > .stack');
  if (!sidebar || !run.tables?.length) return;
  const section = document.createElement('section');
  section.className = 'panel';
  section.id = 'coCsvDownloads';
  section.setAttribute('aria-labelledby', 'coCsvTitle');
  section.innerHTML = '<h2 id="coCsvTitle">Download CSVs</h2>' +
    '<p class="small">Keep coded tables private.</p>';
  for (const table of run.tables) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.csv = table.name;
    button.setAttribute('aria-label', 'Download ' + table.name + ' · ' + table.label);
    button.textContent = table.label;
    const name = document.createElement('small');
    name.textContent = table.name;
    button.append(name);
    button.onclick = () => download(table);
    section.append(button);
  }
  sidebar.firstElementChild.after(section);
};
