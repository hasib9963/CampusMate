(function () {
  const root = document.documentElement;

  function setIcons(theme) {
    document.querySelectorAll('[data-theme-icon]').forEach(i => {
      i.className = 'bi ' + (theme === 'dark' ? 'bi-sun-fill' : 'bi-moon-stars-fill');
    });
  }
  function setTheme(theme) {
    root.setAttribute('data-bs-theme', theme);
    try { localStorage.setItem('sms-theme', theme); } catch (e) {}
    setIcons(theme);
    document.dispatchEvent(new CustomEvent('sms:theme', { detail: theme }));
  }

  document.addEventListener('DOMContentLoaded', () => {
    setIcons(root.getAttribute('data-bs-theme'));
    document.querySelectorAll('[data-theme-toggle]').forEach(b => b.addEventListener('click', () =>
      setTheme(root.getAttribute('data-bs-theme') === 'dark' ? 'light' : 'dark')));

    // Mobile sidebar
    const sb = document.getElementById('sidebar'), bd = document.getElementById('backdrop');
    const toggle = () => { sb.classList.toggle('open'); bd.classList.toggle('show'); };
    if (sb && bd) {
      document.querySelectorAll('[data-sidebar-toggle]').forEach(b => b.addEventListener('click', toggle));
      bd.addEventListener('click', toggle);
    }

    // Flash messages fade out
    document.querySelectorAll('.alert-auto').forEach(a =>
      setTimeout(() => window.bootstrap && bootstrap.Alert.getOrCreateInstance(a).close(), 6000));

    // Live table search
    document.querySelectorAll('[data-table-search]').forEach(input => {
      const table = document.querySelector(input.dataset.tableSearch);
      input.addEventListener('input', () => {
        const q = input.value.toLowerCase();
        table.querySelectorAll('tbody tr').forEach(r => { r.style.display = r.textContent.toLowerCase().includes(q) ? '' : 'none'; });
      });
    });

    // Attendance: bulk toggle + live counter
    const boxes = () => document.querySelectorAll('input[name=present]');
    const counter = document.getElementById('present-count');
    const update = () => { if (counter && boxes().length) counter.textContent = [...boxes()].filter(c => c.checked).length + ' / ' + boxes().length + ' present'; };
    document.querySelectorAll('[data-check-all]').forEach(b => b.addEventListener('click', () => {
      boxes().forEach(c => { c.checked = b.dataset.checkAll === '1'; }); update();
    }));
    boxes().forEach(c => c.addEventListener('change', update));
    update();
  });
})();
