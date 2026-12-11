/* ==========================================================================
   CityCare Hospital HMS — Client-side UI Interactions
   ========================================================================== */

document.addEventListener('DOMContentLoaded', () => {
  if (window.lucide) {
    lucide.createIcons();
  }

  initSidebar();
  initDropdowns();
  initToasts();
  initPasswordToggles();
  initConfirmForms();
  initReasonModal();
  initModals();
  initSubmitLoaders();
  initPaginatedTables();
});

/* ---------------- Sidebar Collapse & Mobile Drawer ---------------- */
function initSidebar() {
  const collapseBtn = document.getElementById('sidebarCollapseBtn');
  const mobileBtn = document.getElementById('mobileMenuBtn');
  const backdrop = document.getElementById('sidebarBackdrop');

  if (localStorage.getItem('hms_sidebar_collapsed') === '1' && window.innerWidth > 960) {
    document.body.classList.add('sidebar-collapsed');
  }

  if (collapseBtn) {
    collapseBtn.addEventListener('click', () => {
      document.body.classList.toggle('sidebar-collapsed');
      localStorage.setItem(
        'hms_sidebar_collapsed',
        document.body.classList.contains('sidebar-collapsed') ? '1' : '0'
      );
    });
  }

  if (mobileBtn) {
    mobileBtn.addEventListener('click', () => {
      document.body.classList.toggle('mobile-nav-open');
    });
  }

  if (backdrop) {
    backdrop.addEventListener('click', () => {
      document.body.classList.remove('mobile-nav-open');
    });
  }
}

/* ---------------- Topbar Dropdowns ---------------- */
function initDropdowns() {
  const dropdowns = document.querySelectorAll('.dropdown');
  dropdowns.forEach(dd => {
    const trigger = dd.querySelector('[data-dropdown-trigger]');
    if (!trigger) return;
    trigger.addEventListener('click', (e) => {
      e.stopPropagation();
      const wasOpen = dd.classList.contains('open');
      dropdowns.forEach(other => other.classList.remove('open'));
      if (!wasOpen) dd.classList.add('open');
    });
  });

  document.addEventListener('click', (e) => {
    if (!e.target.closest('.dropdown')) {
      dropdowns.forEach(dd => dd.classList.remove('open'));
    }
  });
}

/* ---------------- Toast Notifications ---------------- */
function initToasts() {
  const stack = document.getElementById('toastStack');
  if (!stack) return;
  stack.querySelectorAll('.toast').forEach((toast, idx) => {
    const closeBtn = toast.querySelector('.toast-close');
    if (closeBtn) {
      closeBtn.addEventListener('click', () => dismissToast(toast));
    }
    setTimeout(() => dismissToast(toast), 5200 + idx * 700);
  });
}

function dismissToast(el) {
  if (!el || !el.parentElement) return;
  el.style.transition = 'opacity 0.2s ease, transform 0.2s ease';
  el.style.opacity = '0';
  el.style.transform = 'translateX(16px)';
  setTimeout(() => el.remove(), 220);
}

/* ---------------- Password Visibility Toggles ---------------- */
function initPasswordToggles() {
  document.querySelectorAll('[data-pw-toggle]').forEach(btn => {
    btn.addEventListener('click', () => {
      const wrap = btn.closest('.input-wrap');
      const input = wrap ? wrap.querySelector('input') : null;
      if (!input) return;
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
      btn.innerHTML = show
        ? '<i data-lucide="eye-off"></i>'
        : '<i data-lucide="eye"></i>';
      if (window.lucide) lucide.createIcons({ root: btn });
    });
  });
}

/* ---------------- Demo Fill Helper ---------------- */
window.fillDemoCredentials = function (username, password) {
  const u = document.querySelector('input[name="username"]');
  const p = document.querySelector('input[name="password"]');
  if (u) u.value = username;
  if (p) p.value = password;
  if (u) u.focus();
};

/* ---------------- Confirmation Modal ---------------- */
function initConfirmForms() {
  const modal = document.getElementById('confirmModal');
  if (!modal) return;
  const titleEl = document.getElementById('confirmModalTitle');
  const msgEl = document.getElementById('confirmModalMsg');
  const okBtn = document.getElementById('confirmModalOk');
  const cancelBtn = document.getElementById('confirmModalCancel');
  const closeBtn = document.getElementById('confirmModalClose');

  let pendingForm = null;

  document.addEventListener('submit', (e) => {
    const form = e.target;
    if (!form.dataset || !form.dataset.confirm) return;
    if (form.dataset.confirmed === '1') {
      form.dataset.confirmed = '0';
      return;
    }
    e.preventDefault();
    pendingForm = form;
    titleEl.textContent = form.dataset.confirmTitle || 'Confirm Action';
    msgEl.textContent = form.dataset.confirm;
    okBtn.textContent = form.dataset.confirmBtn || 'Confirm';
    okBtn.className = 'btn ' + (form.dataset.confirmClass || 'btn-danger');
    modal.classList.add('open');
  });

  const close = () => {
    modal.classList.remove('open');
    pendingForm = null;
  };

  okBtn.addEventListener('click', () => {
    if (!pendingForm) return close();
    const f = pendingForm;
    f.dataset.confirmed = '1';
    close();
    f.requestSubmit ? f.requestSubmit() : f.submit();
  });

  cancelBtn.addEventListener('click', close);
  closeBtn.addEventListener('click', close);
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
}

/* ---------------- Reason Modal (Doctor Reject / Withdraw) ---------------- */
function initReasonModal() {
  const modal = document.getElementById('reasonModal');
  if (!modal) return;
  const form = document.getElementById('reasonModalForm');
  const titleEl = document.getElementById('reasonModalTitle');
  const subEl = document.getElementById('reasonModalSub');
  const noteEl = document.getElementById('reasonModalNote');
  const submitBtn = document.getElementById('reasonModalSubmit');
  const cancelBtn = document.getElementById('reasonModalCancel');
  const closeBtn = document.getElementById('reasonModalClose');

  document.querySelectorAll('[data-open-reason]').forEach(btn => {
    btn.addEventListener('click', () => {
      form.action = btn.dataset.action;
      titleEl.textContent = btn.dataset.title || 'Provide Reason';
      subEl.textContent = btn.dataset.sub || 'Please enter a clear note for the patient.';
      submitBtn.textContent = btn.dataset.btnText || 'Submit';
      submitBtn.className = 'btn ' + (btn.dataset.btnClass || 'btn-danger');
      noteEl.value = '';
      modal.classList.add('open');
      setTimeout(() => noteEl.focus(), 80);
    });
  });

  const close = () => modal.classList.remove('open');
  cancelBtn.addEventListener('click', close);
  closeBtn.addEventListener('click', close);
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
}

/* ---------------- Generic Data Modals ---------------- */
function initModals() {
  document.querySelectorAll('[data-modal-open]').forEach(btn => {
    btn.addEventListener('click', () => {
      const target = document.getElementById(btn.dataset.modalOpen);
      if (target) target.classList.add('open');
    });
  });
  document.querySelectorAll('[data-modal-close]').forEach(btn => {
    btn.addEventListener('click', () => {
      const backdrop = btn.closest('.modal-backdrop');
      if (backdrop) backdrop.classList.remove('open');
    });
  });
  document.querySelectorAll('.modal-backdrop').forEach(backdrop => {
    if (backdrop.id === 'confirmModal' || backdrop.id === 'reasonModal') return;
    backdrop.addEventListener('click', (e) => {
      if (e.target === backdrop) backdrop.classList.remove('open');
    });
  });
}

/* ---------------- Submit Loading State ---------------- */
function initSubmitLoaders() {
  document.addEventListener('submit', (e) => {
    const form = e.target;
    if (form.dataset && form.dataset.confirm && form.dataset.confirmed !== '1') return;
    if (form.method && form.method.toLowerCase() === 'get') return;
    const btn = form.querySelector('button[type="submit"], button:not([type])');
    if (btn && !btn.classList.contains('no-loader')) {
      btn.classList.add('is-loading');
    }
  });
}

/* ---------------- Client-side Table Search & Pagination ---------------- */
function initPaginatedTables() {
  document.querySelectorAll('[data-paginate-table]').forEach(container => {
    const tbody = container.querySelector('tbody');
    if (!tbody) return;
    const allRows = Array.from(tbody.querySelectorAll('tr'));
    const perPage = parseInt(container.dataset.perPage || '10', 10);
    const searchInput = container.querySelector('[data-table-search]');
    const infoEl = container.querySelector('[data-page-info]');
    const btnsEl = container.querySelector('[data-page-btns]');

    let currentPage = 1;
    let filtered = allRows;

    function render() {
      const total = filtered.length;
      const totalPages = Math.max(1, Math.ceil(total / perPage));
      if (currentPage > totalPages) currentPage = totalPages;

      allRows.forEach(r => (r.style.display = 'none'));
      const start = (currentPage - 1) * perPage;
      const slice = filtered.slice(start, start + perPage);
      slice.forEach(r => (r.style.display = ''));

      if (infoEl) {
        infoEl.textContent = total === 0
          ? 'Showing 0 records'
          : `Showing ${start + 1}-${Math.min(start + perPage, total)} of ${total} records`;
      }

      if (btnsEl) {
        btnsEl.innerHTML = '';
        if (totalPages > 1) {
          const prev = document.createElement('button');
          prev.type = 'button';
          prev.className = 'page-btn';
          prev.textContent = 'Prev';
          prev.disabled = currentPage === 1;
          prev.onclick = () => { currentPage--; render(); };
          btnsEl.appendChild(prev);

          for (let p = 1; p <= totalPages; p++) {
            if (totalPages > 7 && Math.abs(p - currentPage) > 2 && p !== 1 && p !== totalPages) continue;
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'page-btn' + (p === currentPage ? ' active' : '');
            b.textContent = p;
            b.onclick = () => { currentPage = p; render(); };
            btnsEl.appendChild(b);
          }

          const next = document.createElement('button');
          next.type = 'button';
          next.className = 'page-btn';
          next.textContent = 'Next';
          next.disabled = currentPage === totalPages;
          next.onclick = () => { currentPage++; render(); };
          btnsEl.appendChild(next);
        }
      }
    }

    if (searchInput) {
      searchInput.addEventListener('input', () => {
        const q = searchInput.value.trim().toLowerCase();
        filtered = allRows.filter(r => r.textContent.toLowerCase().includes(q));
        currentPage = 1;
        render();
      });
    }

    render();
  });
}

/* ---------------- Interactive Appointment Calendar ---------------- */
window.renderApptCalendar = function (mountId, events) {
  const mount = document.getElementById(mountId);
  if (!mount) return;

  const now = new Date();
  let viewYear = now.getFullYear();
  let viewMonth = now.getMonth();

  const grouped = {};
  (events || []).forEach(ev => {
    const key = ev.appt_date;
    if (!grouped[key]) grouped[key] = [];
    grouped[key].push(ev);
  });

  function draw() {
    const first = new Date(viewYear, viewMonth, 1);
    const startDow = first.getDay();
    const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
    const prevDays = new Date(viewYear, viewMonth, 0).getDate();
    const monthLabel = first.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
    const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;

    let html = `
      <div class="cal-header">
        <div style="display:flex;align-items:center;gap:10px;">
          <h4 style="margin:0;color:var(--navy);font-size:16px;">${monthLabel}</h4>
        </div>
        <div style="display:flex;gap:6px;">
          <button type="button" class="btn btn-outline btn-sm" id="${mountId}_prev">Previous</button>
          <button type="button" class="btn btn-outline btn-sm" id="${mountId}_today">Today</button>
          <button type="button" class="btn btn-outline btn-sm" id="${mountId}_next">Next</button>
        </div>
      </div>
      <div class="cal-grid">
        ${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map(d => `<div class="cal-dow">${d}</div>`).join('')}
    `;

    const totalCells = Math.ceil((startDow + daysInMonth) / 7) * 7;
    for (let i = 0; i < totalCells; i++) {
      let dayNum, y = viewYear, m = viewMonth, other = false;
      if (i < startDow) {
        dayNum = prevDays - startDow + i + 1;
        m = viewMonth - 1;
        if (m < 0) { m = 11; y--; }
        other = true;
      } else if (i >= startDow + daysInMonth) {
        dayNum = i - startDow - daysInMonth + 1;
        m = viewMonth + 1;
        if (m > 11) { m = 0; y++; }
        other = true;
      } else {
        dayNum = i - startDow + 1;
      }

      const iso = `${y}-${String(m + 1).padStart(2, '0')}-${String(dayNum).padStart(2, '0')}`;
      const dayEvents = grouped[iso] || [];
      const isToday = iso === todayStr;

      html += `<div class="cal-cell ${other ? 'other-month' : ''} ${isToday ? 'today' : ''}">
        <div class="cal-day-num"><span>${dayNum}</span>${dayEvents.length ? `<small style="color:var(--text-muted);font-weight:600;">${dayEvents.length}</small>` : ''}</div>
        ${dayEvents.slice(0, 3).map(ev => `
          <div class="cal-event cal-ev-${ev.status}" title="${ev.appt_time} · ${ev.patient} (${ev.doctor}) [${ev.status}]">
            ${ev.appt_time} ${ev.patient}
          </div>
        `).join('')}
        ${dayEvents.length > 3 ? `<div style="font-size:10.5px;color:var(--blue);font-weight:600;">+${dayEvents.length - 3} more</div>` : ''}
      </div>`;
    }
    html += `</div>`;
    mount.innerHTML = html;

    document.getElementById(`${mountId}_prev`).onclick = () => {
      viewMonth--; if (viewMonth < 0) { viewMonth = 11; viewYear--; } draw();
    };
    document.getElementById(`${mountId}_next`).onclick = () => {
      viewMonth++; if (viewMonth > 11) { viewMonth = 0; viewYear++; } draw();
    };
    document.getElementById(`${mountId}_today`).onclick = () => {
      viewYear = now.getFullYear(); viewMonth = now.getMonth(); draw();
    };
  }

  draw();
};
